"""The learning loop: gates, eval comparison and automatic reverting, with fake parts (no model)."""

import io
import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import learn, skills, evals, watch

NOW = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
TEXT = "When asked about a fixed appointment: first search by name, then by day. Mention the certainty."


@pytest.fixture
def inst(tmp_path):
    (tmp_path / "state").mkdir()
    return {"autonomy": "trial", "paths": {"state": str(tmp_path / "state"), "runtime": str(tmp_path / "runtime")},
            "budget": {"learning_per_week": 5, "notify_from": 80, "background_stops_at": {"seven_day": 70, "five_hour": 80}}}


def rows(*verdicts):
    return [{"nr": i, "query": f"v{i}", "expected": "x", "answer": "a", "error": None, "verdict": o}
            for i, o in enumerate(verdicts, 1)]


class Nep:
    """Fake for eval, judge and teacher: counts the calls."""

    def __init__(self, inst, before, after, makes=True):
        self.inst, self.runs, self.makes, self.toetsen = inst, [before, after], makes, 0

    def run_eval(self):
        self.toetsen += 1
        return self.runs.pop(0)

    def judge(self, prompt):
        return "YES"

    def teacher(self):
        if self.makes:
            skills.create(self.inst, "agreements", "Use for questions about fixed appointments", TEXT,
                        ["L-000001"], ["mcp__vor__search"], now=NOW)

    def loop(self, **kw):
        return learn.learn_loop(self.inst, run_eval=self.run_eval, judge=self.judge, teacher=self.teacher,
                            now=NOW, out=type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})(), **kw)


def judged(verdicts):
    """Set up the 'eval' so that the judge takes the verdict from the answer."""
    return verdicts


def test_good_skill_remains_and_becomes_reported(inst, monkeypatch):
    nep = Nep(inst, None, None)
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep.runs = [rows(True, True, True, True), rows(True, True, True, True)]
    out = nep.loop()
    assert "active on trial" in out and nep.toetsen == 2
    assert [s["name"] for s in skills.items(inst)] == ["agreements"]
    assert any("New skill on trial" in t for t in learn.waiting(inst["paths"]["state"]).values())


def test_worse_eval_runs_the_skill_automatic_back(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep = Nep(inst, None, None)
    nep.runs = [rows(True, True, True, True), rows(True, False, True, True)]
    out = nep.loop()
    assert "reverted (4/4 → 3/4)" in out
    assert skills.items(inst) == []
    with pytest.raises(skills.SkillError, match="refused earlier"):   # not again the next night
        nep.teacher()
    assert any("reverted" in t for t in learn.waiting(inst["paths"]["state"]).values())


def test_equal_score_remains_and_nothing_learned_costs_no_second_eval(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep = Nep(inst, None, None, makes=False)
    nep.runs = [rows(True, True)]
    assert "nothing new" in nep.loop() and nep.toetsen == 1


def test_ports_autonomy_out_budget_and_learn_budget(inst, tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep = Nep(inst, None, None)
    inst["autonomy"] = "off"
    assert "autonomy is off" in nep.loop() and nep.toetsen == 0
    inst["autonomy"] = "trial"
    (tmp_path / "state" / "limit.json").write_text(json.dumps({
        "updated": (NOW - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "windows": [{"kind": "seven_day", "percent": 75, "reset": "2026-12-14T19:00:00Z"}]}))
    assert "learning skipped: seven-day limit" in nep.loop() and nep.toetsen == 0
    (tmp_path / "state" / "limit.json").unlink()
    (tmp_path / "state" / "learn-budget.jsonl").write_text(
        json.dumps({"time": NOW.isoformat(), "task": "x", "kind": "learning", "points": 6}) + "\n")
    assert "learning budget used up" in nep.loop() and nep.toetsen == 0


def test_only_draft_becomes_not_evaluated_but_reported(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    inst["autonomy"] = "proposal"
    nep = Nep(inst, None, None)
    nep.runs = [rows(True, True)]
    assert "draft agreements" in nep.loop() and nep.toetsen == 1


def test_recent_judged_run_is_the_baseline_and_differs_a_eval(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    evals.store(inst, "run", rows(True, True, True), "x", now=NOW.astimezone() - timedelta(days=1))
    nep = Nep(inst, None, None)
    nep.runs = [rows(True, True, True)]
    nep.loop()
    assert nep.toetsen == 1   # only the run after the change
    evals.store(inst, "run", rows(True, None, None), "x", now=NOW.astimezone())  # too few judged: no baseline
    assert learn.baseline(inst, NOW) is not None  # the previous (full) one stays the baseline


def test_automatic_verdict_yes_no_and_unclear():
    r = rows(None, None, None)
    answers = iter(["YES, correct", "no.", "maybe"])
    learn.automatic_verdict(r, lambda p: next(answers))
    assert [x["verdict"] for x in r] == [True, False, None] and learn.good({"questions": r}) == (1, 2)


def test_notifications_go_pas_drop_if_ze_real_are_sent(inst):
    state = inst["paths"]["state"]
    learn.announce(state, "New skill on trial: x", NOW)
    out = type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})()
    watch.watch(inst, now=NOW, send=lambda t, s: False, active=lambda u, exists=False: None, out=out)
    assert len(learn.waiting(state)) == 1          # quiet hours or daily limit: stays
    sent = []
    watch.watch(inst, now=NOW, send=lambda t, s: sent.append(t) or True, active=lambda u, exists=False: None, out=out)
    assert sent == ["New skill on trial: x"] and learn.waiting(state) == {}


def test_overview_for_the_admin_page(inst):
    skills.create(inst, "agreements", "Use for questions about fixed appointments", TEXT, ["L-000001"], ["mcp__vor__search"], now=NOW)
    o = learn.overview(inst)
    assert [s["name"] for s in o["skills"]["active"]] == ["agreements"]
    assert o["evals"] == "not run yet" and o["autonomy"] == "trial" and "learning budget" in o["learn_budget"]


def test_curator_improves_a_often_used_skill_and_runs_back_update_a_worse_eval(inst, monkeypatch):
    import json as j

    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    skills.create(inst, "agreements", "Use for questions about fixed appointments", TEXT, ["L-000001"], ["mcp__vor__search"], now=NOW - timedelta(days=9))
    meta = skills.skill_store(inst) / "active" / "agreements" / "vor.json"
    d = j.loads(meta.read_text()); d["used"] = 5; meta.write_text(j.dumps(d))
    assert learn.candidates_improve(inst, NOW) == ["agreements"]
    nep = Nep(inst, None, None, makes=False)
    nep.runs = [rows(True, True, True, True), rows(True, False, True, True)]
    new = "When asked about an appointment: search by name and day, and always mention the certainty if it is low."
    out = learn.learn_loop(inst, run_eval=nep.run_eval, judge=nep.judge, teacher=nep.teacher, now=NOW,
                       curator=lambda: skills.improve(inst, "agreements", new, "day often wrong", ["conversation"], now=NOW),
                       out=type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})())
    assert "agreements reverted (4/4 → 3/4)" in out
    assert TEXT in (skills.skill_store(inst) / "active" / "agreements" / "SKILL.md").read_text()


def _fake_vor(tmp_path, monkeypatch):
    exe = tmp_path / "bin" / "vor"
    exe.parent.mkdir()
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(exe.parent))


def test_the_answer_of_an_agent_ends_up_in_the_log(tmp_path, monkeypatch):
    _fake_vor(tmp_path, monkeypatch)
    out = io.StringIO()

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, "I could not\nrun the command.", "")

    learn.run_agent("teacher", [], "go", claude="claude", runtime=tmp_path, run=run, out=out)
    assert out.getvalue() == "teacher: I could not run the command.\n"


def test_an_agent_without_vor_on_the_path_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(learn.LearnError, match="not on the PATH"):
        learn.run_agent("cardmaker", [], "go", claude="claude", runtime=tmp_path, run=None)


def test_a_failed_agent_is_an_error(tmp_path, monkeypatch):
    _fake_vor(tmp_path, monkeypatch)

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "boom")

    with pytest.raises(learn.LearnError, match="exit 1"):
        learn.run_agent("curator", [], "go", claude="claude", runtime=tmp_path, run=run, out=io.StringIO())
