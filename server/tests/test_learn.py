"""De leerlus: poorten, toetsvergelijking en automatisch terugdraaien, met nepdelen (geen model)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import learn, skills, evals, watch

NOW = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
TEXT = "Als er naar een vaste afspraak wordt gevraagd: zoek eerst op de naam, daarna op de dag. Noem de zekerheid."


@pytest.fixture
def inst(tmp_path):
    (tmp_path / "state").mkdir()
    return {"autonomy": "trial", "paths": {"state": str(tmp_path / "state"), "runtime": str(tmp_path / "runtime")},
            "budget": {"learning_per_week": 5, "notify_from": 80, "background_stops_at": {"seven_day": 70, "five_hour": 80}}}


def rows(*verdicts):
    return [{"nr": i, "query": f"v{i}", "expected": "x", "answer": "a", "error": None, "verdict": o}
            for i, o in enumerate(verdicts, 1)]


class Nep:
    """Nep voor toets, oordelaar en leraar: telt de aanroepen."""

    def __init__(self, inst, before_, after, makes=True):
        self.inst, self.runs, self.makes, self.toetsen = inst, [before_, after], makes, 0

    def run_eval(self):
        self.toetsen += 1
        return self.runs.pop(0)

    def judge(self, prompt):
        return "YES"

    def teacher(self):
        if self.makes:
            skills.create(self.inst, "agreements", "Gebruik bij vragen over vaste afspraken", TEXT,
                        ["L-000001"], ["mcp__vor__search"], now=NOW)

    def loop(self, **kw):
        return learn.learn_loop(self.inst, run_eval=self.run_eval, judge=self.judge, teacher=self.teacher,
                            now=NOW, out=type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})(), **kw)


def judged(verdicts):
    """Zet de 'toets' zo dat de oordelaar het oordeel uit het antwoord haalt."""
    return verdicts


def test_goede_skill_remains_en_becomes_reported(inst, monkeypatch):
    nep = Nep(inst, None, None)
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep.runs = [rows(True, True, True, True), rows(True, True, True, True)]
    out = nep.loop()
    assert "actief op proef" in out and nep.toetsen == 2
    assert [s["name"] for s in skills.items(inst)] == ["agreements"]
    assert any("Nieuwe skill op proef" in t for t in learn.waiting(inst["paths"]["state"]).values())


def test_slechtere_eval_runs_de_skill_automatic_back(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep = Nep(inst, None, None)
    nep.runs = [rows(True, True, True, True), rows(True, False, True, True)]
    out = nep.loop()
    assert "teruggedraaid (4/4 → 3/4)" in out
    assert skills.items(inst) == []
    with pytest.raises(skills.SkillError, match="eerder afgewezen"):   # de volgende nacht niet opnieuw
        nep.teacher()
    assert any("reverted" in t for t in learn.waiting(inst["paths"]["state"]).values())


def test_gelijke_score_remains_en_nothing_geleerd_kost_no_tweede_eval(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep = Nep(inst, None, None, makes=False)
    nep.runs = [rows(True, True)]
    assert "niets nieuws" in nep.loop() and nep.toetsen == 1


def test_poorten_autonomy_out_budget_en_learn_budget(inst, tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    nep = Nep(inst, None, None)
    inst["autonomy"] = "out"
    assert "autonomie staat uit" in nep.loop() and nep.toetsen == 0
    inst["autonomy"] = "trial"
    (tmp_path / "state" / "limit.json").write_text(json.dumps({
        "updated": (NOW - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "windows": [{"kind": "seven_day", "percent": 75, "reset": "2026-12-14T19:00:00Z"}]}))
    assert "leren overgeslagen: zevendaagse limiet" in nep.loop() and nep.toetsen == 0
    (tmp_path / "state" / "limit.json").unlink()
    (tmp_path / "state" / "learn-budget.jsonl").write_text(
        json.dumps({"time": NOW.isoformat(), "task": "x", "kind": "learning", "points": 6}) + "\n")
    assert "leerbudget op" in nep.loop() and nep.toetsen == 0


def test_alleen_draft_becomes_not_getoetst_maar_reported(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    inst["autonomy"] = "proposal"
    nep = Nep(inst, None, None)
    nep.runs = [rows(True, True)]
    assert "concept afspraken" in nep.loop() and nep.toetsen == 1


def test_recente_beoordeelde_run_is_de_baseline_en_scheelt_een_eval(inst, monkeypatch):
    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    evals.store(inst, "run", rows(True, True, True), "x", now=NOW.astimezone() - timedelta(days=1))
    nep = Nep(inst, None, None)
    nep.runs = [rows(True, True, True)]
    nep.loop()
    assert nep.toetsen == 1   # alleen de run na de wijziging
    evals.store(inst, "run", rows(True, None, None), "x", now=NOW.astimezone())  # te weinig beoordeeld: geen basislijn
    assert learn.baseline(inst, NOW) is not None  # de vorige (volledige) blijft de basislijn


def test_automatic_verdict_yes_no_en_onduidelijk():
    r = rows(None, None, None)
    answers = iter(["JA, klopt", "no.", "misschien"])
    learn.automatic_verdict(r, lambda p: next(answers))
    assert [x["verdict"] for x in r] == [True, False, None] and learn.good({"questions": r}) == (1, 2)


def test_notifications_gaan_pas_drop_if_ze_real_are_sent(inst):
    state = inst["paths"]["state"]
    learn.announce(state, "Nieuwe skill op proef: x", NOW)
    out = type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})()
    watch.watch(inst, now=NOW, send=lambda t, s: False, active=lambda u, exists=False: None, out=out)
    assert len(learn.waiting(state)) == 1          # stilte of daglimiet: blijft staan
    sent = []
    watch.watch(inst, now=NOW, send=lambda t, s: sent.append(t) or True, active=lambda u, exists=False: None, out=out)
    assert sent == ["Nieuwe skill op proef: x"] and learn.waiting(state) == {}


def test_overview_for_de_admin_page(inst):
    skills.create(inst, "agreements", "Gebruik bij vragen over vaste afspraken", TEXT, ["L-000001"], ["mcp__vor__search"], now=NOW)
    o = learn.overview(inst)
    assert [s["name"] for s in o["skills"]["active"]] == ["agreements"]
    assert o["evals"] == "nog niet gedraaid" and o["autonomy"] == "trial" and "learn_budget" in o["learn_budget"]


def test_curator_verbetert_een_vaak_gebruikte_skill_en_runs_back_update_een_slechtere_eval(inst, monkeypatch):
    import json as j

    monkeypatch.setattr(learn, "automatic_verdict", lambda r, o: None)
    skills.create(inst, "agreements", "Gebruik bij vragen over vaste afspraken", TEXT, ["L-000001"], ["mcp__vor__search"], now=NOW - timedelta(days=9))
    meta = skills.skill_store(inst) / "active" / "agreements" / "vor.json"
    d = j.loads(meta.read_text()); d["used"] = 5; meta.write_text(j.dumps(d))
    assert learn.candidates_improve(inst, NOW) == ["agreements"]
    nep = Nep(inst, None, None, makes=False)
    nep.runs = [rows(True, True, True, True), rows(True, False, True, True)]
    new = "Vraag je naar een afspraak: zoek op de naam en de dag, en noem altijd de zekerheid erbij als die laag is."
    out = learn.learn_loop(inst, run_eval=nep.run_eval, judge=nep.judge, teacher=nep.teacher, now=NOW,
                       curator=lambda: skills.improve(inst, "agreements", new, "dag vaak fout", ["conversation"], now=NOW),
                       out=type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})())
    assert "afspraken teruggedraaid (4/4 → 3/4)" in out
    assert TEXT in (skills.skill_store(inst) / "active" / "agreements" / "SKILL.md").read_text()
