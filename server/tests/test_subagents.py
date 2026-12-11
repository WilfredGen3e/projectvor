"""Parallel subagents: at most three at once, never above the background budget, every run booked."""

import io
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from vor_mcp import cli, subagents

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
ALLOWED = lambda: (True, "ok")                       # noqa: E731
BUSY = lambda: (False, "seven-day limit at 75%")     # noqa: E731
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def inst(tmp_path):
    return {"paths": {"state": str(tmp_path)}}


def event(n, kind="scout"):
    return {"tool_use_id": f"call-{n}", "tool_input": {"subagent_type": kind, "prompt": f"question {n}"}}


def test_three_subagents_may_run_and_the_fourth_is_refused_with_a_reason(inst):
    for n in (1, 2, 3):
        assert subagents.gate(inst, event(n), ALLOWED, NOW) == (True, "")
    allowed, message = subagents.gate(inst, event(4), ALLOWED, NOW)
    assert allowed is False and "3 subagents" in message and "yourself" in message


def start(n, kind="scout"):
    return {"agent_id": f"agent-{n}", "agent_type": kind}


def test_a_reservation_becomes_a_running_subagent_and_a_finished_one_frees_its_place(inst, tmp_path):
    for n in (1, 2, 3):
        subagents.gate(inst, event(n), ALLOWED, NOW)
        subagents.start(inst, start(n), NOW + timedelta(seconds=1))
    assert subagents.gate(inst, event(4), ALLOWED, NOW + timedelta(seconds=2))[0] is False    # three are really running
    subagents.done(inst, start(2), NOW + timedelta(seconds=43))
    assert subagents.gate(inst, event(4), ALLOWED, NOW + timedelta(seconds=44))[0] is True
    booked = json.loads((tmp_path / "subagent-runs.jsonl").read_text())
    assert booked["type"] == "scout" and booked["seconds"] == 42


def test_a_reservation_that_never_started_expires(inst):
    for n in (1, 2, 3):
        subagents.gate(inst, event(n), ALLOWED, NOW)
    assert subagents.gate(inst, event(4), ALLOWED, NOW + subagents.PENDING_AFTER + timedelta(seconds=1))[0] is True


def test_nothing_starts_above_the_budget(inst):
    allowed, message = subagents.gate(inst, event(1), BUSY, NOW)
    assert allowed is False and "budget" in message and "75%" in message
    assert subagents.gate(inst, event(1), ALLOWED, NOW)[0] is True       # nothing was registered by the refusal


def test_a_crashed_session_does_not_block_for_ever(inst):
    for n in (1, 2, 3):
        subagents.gate(inst, event(n), ALLOWED, NOW)
    for n in (1, 2, 3):
        subagents.start(inst, start(n), NOW)
    later = NOW + subagents.STALE_AFTER + timedelta(minutes=1)
    assert subagents.gate(inst, event(9), ALLOWED, later)[0] is True


def test_done_without_a_gate_changes_nothing(inst, tmp_path):
    subagents.done(inst, start(7), NOW)
    assert not (tmp_path / "subagent-runs.jsonl").exists()


def run_cli(monkeypatch, tmp_path, action, ev, may=True):
    from vor_mcp import settings, watch

    inst = {"paths": {"state": str(tmp_path)}}
    monkeypatch.setattr(settings, "load", lambda path: inst)
    monkeypatch.setattr(watch, "may_background", lambda i: (may, "x"))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(ev)))
    return cli.main(["subagent", action])


def test_the_hook_exits_2_to_refuse_and_0_otherwise(monkeypatch, tmp_path, capsys):
    assert run_cli(monkeypatch, tmp_path, "gate", event(1)) == 0
    assert run_cli(monkeypatch, tmp_path / "other", "gate", event(1), may=False) == 2
    assert "budget" in capsys.readouterr().err


def test_a_broken_hook_input_never_blocks(monkeypatch, tmp_path):
    from vor_mcp import settings

    monkeypatch.setattr(settings, "load", lambda path: {"paths": {"state": str(tmp_path)}})
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert cli.main(["subagent", "gate"]) == 0


def test_the_scout_is_a_cheap_read_only_subagent_and_the_hooks_are_installed():
    from vor_mcp import apply as apply_mod

    scout = apply_mod.personas(REPO / "agent" / "agents")["scout.md"]
    assert "model: haiku" in scout and "mcp__vor__remember" not in scout and "WebSearch" in scout
    settings = json.loads((REPO / "agent" / "settings.json").read_text())
    assert settings["hooks"]["PreToolUse"][0]["matcher"] == "Agent"
    for event_name, script in (("PreToolUse", "subagent_gate.sh"), ("SubagentStart", "subagent_start.sh"),
                               ("SubagentStop", "subagent_done.sh")):
        assert script in settings["hooks"][event_name][0]["hooks"][0]["command"]
        assert (REPO / "agent" / "hooks" / script).stat().st_mode & 0o111
    assert subprocess.run(["bash", "-n", str(REPO / "agent" / "hooks" / "subagent_gate.sh")]).returncode == 0
