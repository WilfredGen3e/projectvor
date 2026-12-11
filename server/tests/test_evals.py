"""Tests for vor eval: questions file, search measurement, read-only tools, saving and comparing."""

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from vor_mcp import evals
from vor_mcp.bridge import Result
from vor_mcp.memory import Memory

REPO = Path(__file__).resolve().parents[2]
FACT = "The VM disks of the cluster are on an NFS share on an old PC."


@pytest.fixture
def inst(tmp_path):
    runtime = tmp_path / "runtime"
    (runtime / ".claude").mkdir(parents=True)
    (runtime / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": [
        "mcp__vor__search", "mcp__vor__read", "mcp__vor__remember", "mcp__vor__journal", "mcp__vor__confirm",
        "Bash(vor search:*)", "Bash(vor read:*)", "Bash(vor inbox:*)", "Edit(./workspace/**)", "WebSearch"]}}))
    return {"paths": {"state": str(tmp_path / "state"), "runtime": str(runtime), "brain": str(tmp_path / "brain")}}


def write_questions(inst, text):
    path = evals.eval_dir(inst) / "questions.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_example_becomes_made_and_overwrites_nothing(inst):
    path = evals.create_example(inst)
    assert path.stat().st_mode & 0o777 == 0o600
    assert evals.read_questions(inst)[0].nr == 1
    with pytest.raises(evals.EvalError, match="already exists"):
        evals.create_example(inst)


def test_questions_file_becomes_checked(inst):
    with pytest.raises(evals.EvalError, match="does not exist"):
        evals.read_questions(inst)
    write_questions(inst, "- query: 'without expected'\n")
    with pytest.raises(evals.EvalError, match="question 1 lacks"):
        evals.read_questions(inst)
    write_questions(inst, "- query: a\n  expected: b\n- query: c\n  expected: d\n")
    assert [v.nr for v in evals.select(evals.read_questions(inst), [2])] == [2]
    with pytest.raises(evals.EvalError, match="unknown question number"):
        evals.select(evals.read_questions(inst), [9])


def test_model_gets_only_read_tools_and_a_schone_environment(inst):
    cwd, env, allowed = evals.environment(inst, {"HOME": "/h", "TELEGRAM_BOT_TOKEN": "x", "VOR_SCOPES": "family"})
    assert sorted(allowed) == ["Bash(vor read:*)", "Bash(vor search:*)", "mcp__vor__read", "mcp__vor__search"]
    assert "TELEGRAM_BOT_TOKEN" not in env and "VOR_SCOPES" not in env
    assert env["VOR_BRAIN"] == inst["paths"]["brain"] and env["HOME"] == "/h"


def test_questions_ask_in_verse_session_without_expected_answer(inst):
    calls = []

    class Nep:
        def execute(self, **kw):
            calls.append(kw)
            return Result(text="With milk.", session="s1")

    write_questions(inst, "- query: How do I drink coffee?\n  expected: secret-answer\n")
    rows = evals.set_questions(inst, evals.read_questions(inst), Nep(), base_env={})
    assert calls[0]["session"] is None
    assert "secret-answer" not in calls[0]["prompt"] and "How do I drink coffee?" in calls[0]["prompt"]
    assert rows[0]["answer"] == "With milk." and rows[0]["verdict"] is None


def test_verdicts_keep_and_score(inst):
    rows = [{"nr": 1, "query": "a", "expected": "b", "answer": "c", "error": None, "duration": 1, "verdict": None},
             {"nr": 2, "query": "d", "expected": "e", "answer": "f", "error": None, "duration": 1, "verdict": None},
             {"nr": 3, "query": "g", "expected": "h", "answer": "i", "error": None, "duration": 1, "verdict": None}]
    answers = iter(["x", "j", "n", "s"])
    evals.verdict_questions(rows, entry=lambda _: next(answers), out=open("/dev/null", "w"))
    assert [r["verdict"] for r in rows] == [True, False, None]
    assert evals.score({"mode": "run", "questions": rows}) == "right: 1/2 (1 not judged)"
    path = evals.store(inst, "run", rows, "abc1234", now=datetime(2026, 12, 9, 22, 0, tzinfo=timezone.utc))
    assert path.name == "20261209-220000-run.json" and path.stat().st_mode & 0o777 == 0o600
    assert evals.runs(inst)[0]["version"] == "abc1234"


def test_search_measurement_in_code(inst, tmp_path):
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    subprocess.run(["git", "-C", str(brain), "init", "-q"], check=True)
    g = Memory(brain)
    try:
        id_ = g.remember(FACT, scope="homelab")["id"]
        write_questions(inst, f"- query: Where are the VM disks?\n  expected: NFS\n  note: {id_}\n"
                             "- query: Something without note\n  expected: x\n"
                             "- query: What colour is the sun?\n  expected: yellow\n  note: K-9999\n")
        rows = evals.measure_searching(g, evals.read_questions(inst))
    finally:
        g.close()
    assert rows[0]["rank"] == 1 and rows[1]["skipped"] and rows[2]["rank"] is None
    assert evals.score({"mode": "search", "questions": rows}) == "best 1: 1/2, best 5: 1/2"


def test_difference_between_twee_runs(inst):
    def run(*verdicts):
        return {"mode": "run", "questions": [{"nr": i, "query": f"v{i}", "verdict": o} for i, o in enumerate(verdicts, 1)]}

    lines = evals.difference(run(False, True, None, True), run(True, False, True, True))
    assert lines == ["  question 1: wrong → right  (v1)", "  question 2: right → wrong  (v2)"]


def test_consumption_becomes_recorded_and_average(inst):
    from vor_mcp.bridge import consumption

    data = {"num_turns": 3, "total_cost_usd": 0.02, "usage": {"input_tokens": 5, "output_tokens": 40,
                                                              "cache_read_input_tokens": 9000}}
    assert consumption(data) == {"turns": 3, "input": 5, "cache_read": 9000, "cache_made": None,
                              "output": 40, "cost": 0.02}
    assert consumption({}) == {k: None for k in ("turns", "input", "cache_read", "cache_made", "output", "cost")}

    class Nep:
        def execute(self, **kw):
            return Result(text="x", meta=consumption(data))

    write_questions(inst, "- query: a\n  expected: b\n- query: c\n  expected: d\n")
    rows = evals.set_questions(inst, evals.read_questions(inst), Nep(), base_env={})
    evals.store(inst, "run", rows, "abc", label="hook uit")
    run = evals.runs(inst)[0]
    assert run["label"] == "hook uit" and evals.consumption_total(run)["turns"] == 3
    assert "turns 3.0" in evals.consumption_text(run) and "$0.0200" in evals.consumption_text(run)
