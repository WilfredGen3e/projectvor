"""Tests voor vor toets: vragenbestand, zoekmeting, alleen leestools, bewaren en vergelijken."""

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
FACT = "De VM-disks van het cluster staan op een NFS-share van een oude pc."


@pytest.fixture
def inst(tmp_path):
    runtime = tmp_path / "runtime"
    (runtime / ".claude").mkdir(parents=True)
    (runtime / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": [
        "mcp__vor__search", "mcp__vor__read", "mcp__vor__remember", "mcp__vor__journal", "mcp__vor__confirm",
        "Bash(vor search:*)", "Bash(vor read:*)", "Bash(vor inbox:*)", "Edit(./workspace/**)", "WebSearch"]}}))
    return {"paths": {"state": str(tmp_path / "state"), "runtime": str(runtime), "brain": str(tmp_path / "brain")}}


def write_questions(inst, text):
    path = evals.eval_map(inst) / "questions.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_example_becomes_made_en_overschrijft_nothing(inst):
    path = evals.create_example(inst)
    assert path.stat().st_mode & 0o777 == 0o600
    assert evals.read_questions(inst)[0].nr == 1
    with pytest.raises(evals.EvalError, match="bestaat al"):
        evals.create_example(inst)


def test_questions_file_becomes_checked(inst):
    with pytest.raises(evals.EvalError, match="bestaat niet"):
        evals.read_questions(inst)
    write_questions(inst, "- vraag: 'zonder antwoord'\n")
    with pytest.raises(evals.EvalError, match="vraag 1 mist"):
        evals.read_questions(inst)
    write_questions(inst, "- vraag: a\n  verwacht: b\n- vraag: c\n  verwacht: d\n")
    assert [v.nr for v in evals.select(evals.read_questions(inst), [2])] == [2]
    with pytest.raises(evals.EvalError, match="onbekend vraagnummer"):
        evals.select(evals.read_questions(inst), [9])


def test_model_gets_alleen_read_tools_en_een_schone_environment(inst):
    cwd, env, allowed = evals.environment(inst, {"HOME": "/h", "TELEGRAM_BOT_TOKEN": "x", "VOR_SCOPES": "family"})
    assert sorted(allowed) == ["Bash(vor read:*)", "Bash(vor search:*)", "mcp__vor__read", "mcp__vor__search"]
    assert "TELEGRAM_BOT_TOKEN" not in env and "VOR_SCOPES" not in env
    assert env["VOR_BRAIN"] == inst["paths"]["brain"] and env["HOME"] == "/h"


def test_questions_stellen_in_verse_session_without_expected_answer(inst):
    calls = []

    class Nep:
        def execute(self, **kw):
            calls.append(kw)
            return Result(text="Met melk.", session="s1")

    write_questions(inst, "- vraag: Hoe drink ik koffie?\n  verwacht: geheim-antwoord\n")
    rows = evals.set_questions(inst, evals.read_questions(inst), Nep(), basis_env={})
    assert calls[0]["session"] is None
    assert "secret-answer" not in calls[0]["prompt"] and "Hoe drink ik koffie?" in calls[0]["prompt"]
    assert rows[0]["answer"] == "Met melk." and rows[0]["verdict"] is None


def test_verdicts_bewaren_en_score(inst):
    rows = [{"nr": 1, "query": "a", "expected": "b", "answer": "c", "error": None, "duration": 1, "verdict": None},
             {"nr": 2, "query": "d", "expected": "e", "answer": "f", "error": None, "duration": 1, "verdict": None},
             {"nr": 3, "query": "g", "expected": "h", "answer": "i", "error": None, "duration": 1, "verdict": None}]
    answers = iter(["x", "j", "n", "s"])
    evals.verdict_questions(rows, entry=lambda _: next(answers), out=open("/dev/null", "w"))
    assert [r["verdict"] for r in rows] == [True, False, None]
    assert evals.score({"mode": "run", "questions": rows}) == "goed: 1/2 (1 niet beoordeeld)"
    path = evals.store(inst, "run", rows, "abc1234", now=datetime(2026, 12, 9, 22, 0, tzinfo=timezone.utc))
    assert path.name == "20261209-220000-draai.json" and path.stat().st_mode & 0o777 == 0o600
    assert evals.runs(inst)[0]["version"] == "abc1234"


def test_search_measurement_in_code(inst, tmp_path):
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    subprocess.run(["git", "-C", str(brain), "init", "-q"], check=True)
    g = Memory(brain)
    try:
        id_ = g.remember(FACT, scope="homelab")["id"]
        write_questions(inst, f"- vraag: Waar staan de VM-disks?\n  verwacht: NFS\n  notitie: {id_}\n"
                             "- vraag: Iets zonder notitie\n  verwacht: x\n"
                             "- vraag: Welke kleur heeft de zon?\n  verwacht: geel\n  notitie: K-9999\n")
        rows = evals.measure_searching(g, evals.read_questions(inst))
    finally:
        g.close()
    assert rows[0]["rank"] == 1 and rows[1]["skipped"] and rows[2]["rank"] is None
    assert evals.score({"mode": "search", "questions": rows}) == "beste 1: 1/2, beste 5: 1/2"


def test_difference_tussen_twee_runs(inst):
    def run(*verdicts):
        return {"mode": "run", "questions": [{"nr": i, "query": f"v{i}", "verdict": o} for i, o in enumerate(verdicts, 1)]}

    lines = evals.difference(run(False, True, None, True), run(True, False, True, True))
    assert lines == ["  vraag 1: fout → goed  (v1)", "  vraag 2: goed → fout  (v2)"]


def test_consumption_becomes_vastgelegd_en_gemiddeld(inst):
    from vor_mcp.bridge import consumption

    data = {"num_turns": 3, "total_cost_usd": 0.02, "usage": {"input_tokens": 5, "output_tokens": 40,
                                                              "cache_read_input_tokens": 9000}}
    assert consumption(data) == {"turns": 3, "entry": 5, "cache_read": 9000, "cache_made": None,
                              "output": 40, "cost": 0.02}
    assert consumption({}) == {k: None for k in ("turns", "entry", "cache_read", "cache_made", "output", "cost")}

    class Nep:
        def execute(self, **kw):
            return Result(text="x", meta=consumption(data))

    write_questions(inst, "- vraag: a\n  verwacht: b\n- vraag: c\n  verwacht: d\n")
    rows = evals.set_questions(inst, evals.read_questions(inst), Nep(), basis_env={})
    evals.store(inst, "run", rows, "abc", label="hook uit")
    run = evals.runs(inst)[0]
    assert run["label"] == "hook uit" and evals.consumption_total(run)["turns"] == 3
    assert "beurten 3.0" in evals.consumption_text(run) and "$0.0200" in evals.consumption_text(run)
