"""De leerlus: poorten, toetsvergelijking en automatisch terugdraaien, met nepdelen (geen model)."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import leer, skills, toets, waak

NU = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
TEKST = "Als er naar een vaste afspraak wordt gevraagd: zoek eerst op de naam, daarna op de dag. Noem de zekerheid."


@pytest.fixture
def inst(tmp_path):
    (tmp_path / "staat").mkdir()
    return {"autonomie": "proef", "paden": {"staat": str(tmp_path / "staat"), "runtime": str(tmp_path / "runtime")},
            "budget": {"leren_per_week": 5, "melden_vanaf": 80, "achtergrond_stopt_bij": {"zevendaags": 70, "vijfuurs": 80}}}


def rijen(*oordelen):
    return [{"nr": i, "vraag": f"v{i}", "verwacht": "x", "antwoord": "a", "fout": None, "oordeel": o}
            for i, o in enumerate(oordelen, 1)]


class Nep:
    """Nep voor toets, oordelaar en leraar: telt de aanroepen."""

    def __init__(self, inst, voor, na, maakt=True):
        self.inst, self.runs, self.maakt, self.toetsen = inst, [voor, na], maakt, 0

    def draai_toets(self):
        self.toetsen += 1
        return self.runs.pop(0)

    def oordelaar(self, prompt):
        return "JA"

    def leraar(self):
        if self.maakt:
            skills.maak(self.inst, "afspraken", "Gebruik bij vragen over vaste afspraken", TEKST,
                        ["L-000001"], ["mcp__vor__search"], nu=NU)

    def loop(self, **kw):
        return leer.leerlus(self.inst, draai_toets=self.draai_toets, oordelaar=self.oordelaar, leraar=self.leraar,
                            nu=NU, uit=type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})(), **kw)


def beoordeeld(oordelen):
    """Zet de 'toets' zo dat de oordelaar het oordeel uit het antwoord haalt."""
    return oordelen


def test_goede_skill_blijft_en_wordt_gemeld(inst, monkeypatch):
    nep = Nep(inst, None, None)
    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    nep.runs = [rijen(True, True, True, True), rijen(True, True, True, True)]
    uit = nep.loop()
    assert "actief op proef" in uit and nep.toetsen == 2
    assert [s["naam"] for s in skills.lijst(inst)] == ["afspraken"]
    assert any("Nieuwe skill op proef" in t for t in leer.wachtend(inst["paden"]["staat"]).values())


def test_slechtere_toets_draait_de_skill_automatisch_terug(inst, monkeypatch):
    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    nep = Nep(inst, None, None)
    nep.runs = [rijen(True, True, True, True), rijen(True, False, True, True)]
    uit = nep.loop()
    assert "teruggedraaid (4/4 → 3/4)" in uit
    assert skills.lijst(inst) == []
    with pytest.raises(skills.SkillFout, match="eerder afgewezen"):   # de volgende nacht niet opnieuw
        nep.leraar()
    assert any("teruggedraaid" in t for t in leer.wachtend(inst["paden"]["staat"]).values())


def test_gelijke_score_blijft_en_niets_geleerd_kost_geen_tweede_toets(inst, monkeypatch):
    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    nep = Nep(inst, None, None, maakt=False)
    nep.runs = [rijen(True, True)]
    assert "niets nieuws" in nep.loop() and nep.toetsen == 1


def test_poorten_autonomie_uit_budget_en_leerbudget(inst, tmp_path, monkeypatch):
    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    nep = Nep(inst, None, None)
    inst["autonomie"] = "uit"
    assert "autonomie staat uit" in nep.loop() and nep.toetsen == 0
    inst["autonomie"] = "proef"
    (tmp_path / "staat" / "limiet.json").write_text(json.dumps({
        "bijgewerkt": (NU - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "vensters": [{"soort": "seven_day", "procent": 75, "reset": "2026-12-14T19:00:00Z"}]}))
    assert "leren overgeslagen: zevendaagse limiet" in nep.loop() and nep.toetsen == 0
    (tmp_path / "staat" / "limiet.json").unlink()
    (tmp_path / "staat" / "leerbudget.jsonl").write_text(
        json.dumps({"tijd": NU.isoformat(), "taak": "x", "soort": "leren", "punten": 6}) + "\n")
    assert "leerbudget op" in nep.loop() and nep.toetsen == 0


def test_alleen_concept_wordt_niet_getoetst_maar_gemeld(inst, monkeypatch):
    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    inst["autonomie"] = "voorstel"
    nep = Nep(inst, None, None)
    nep.runs = [rijen(True, True)]
    assert "concept afspraken" in nep.loop() and nep.toetsen == 1


def test_recente_beoordeelde_run_is_de_basislijn_en_scheelt_een_toets(inst, monkeypatch):
    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    toets.bewaar(inst, "draai", rijen(True, True, True), "x", nu=NU.astimezone() - timedelta(days=1))
    nep = Nep(inst, None, None)
    nep.runs = [rijen(True, True, True)]
    nep.loop()
    assert nep.toetsen == 1   # alleen de run na de wijziging
    toets.bewaar(inst, "draai", rijen(True, None, None), "x", nu=NU.astimezone())  # te weinig beoordeeld: geen basislijn
    assert leer.basislijn(inst, NU) is not None  # de vorige (volledige) blijft de basislijn


def test_automatisch_oordeel_ja_nee_en_onduidelijk():
    r = rijen(None, None, None)
    antwoorden = iter(["JA, klopt", "nee.", "misschien"])
    leer.automatisch_oordeel(r, lambda p: next(antwoorden))
    assert [x["oordeel"] for x in r] == [True, False, None] and leer.goed({"vragen": r}) == (1, 2)


def test_meldingen_gaan_pas_weg_als_ze_echt_zijn_verstuurd(inst):
    staat = inst["paden"]["staat"]
    leer.meld(staat, "Nieuwe skill op proef: x", NU)
    uit = type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})()
    waak.waak(inst, nu=NU, stuur=lambda t, s: False, actief=lambda u, bestaat=False: None, uit=uit)
    assert len(leer.wachtend(staat)) == 1          # stilte of daglimiet: blijft staan
    verstuurd = []
    waak.waak(inst, nu=NU, stuur=lambda t, s: verstuurd.append(t) or True, actief=lambda u, bestaat=False: None, uit=uit)
    assert verstuurd == ["Nieuwe skill op proef: x"] and leer.wachtend(staat) == {}


def test_overzicht_voor_de_beheerpagina(inst):
    skills.maak(inst, "afspraken", "Gebruik bij vragen over vaste afspraken", TEKST, ["L-000001"], ["mcp__vor__search"], nu=NU)
    o = leer.overzicht(inst)
    assert [s["naam"] for s in o["skills"]["actief"]] == ["afspraken"]
    assert o["toets"] == "nog niet gedraaid" and o["autonomie"] == "proef" and "leerbudget" in o["leerbudget"]


def test_curator_verbetert_een_vaak_gebruikte_skill_en_draait_terug_bij_een_slechtere_toets(inst, monkeypatch):
    import json as j

    monkeypatch.setattr(leer, "automatisch_oordeel", lambda r, o: None)
    skills.maak(inst, "afspraken", "Gebruik bij vragen over vaste afspraken", TEKST, ["L-000001"], ["mcp__vor__search"], nu=NU - timedelta(days=9))
    meta = skills.winkel(inst) / "actief" / "afspraken" / "vor.json"
    d = j.loads(meta.read_text()); d["gebruikt"] = 5; meta.write_text(j.dumps(d))
    assert leer.kandidaten_verbeteren(inst, NU) == ["afspraken"]
    nep = Nep(inst, None, None, maakt=False)
    nep.runs = [rijen(True, True, True, True), rijen(True, False, True, True)]
    nieuw = "Vraag je naar een afspraak: zoek op de naam en de dag, en noem altijd de zekerheid erbij als die laag is."
    uit = leer.leerlus(inst, draai_toets=nep.draai_toets, oordelaar=nep.oordelaar, leraar=nep.leraar, nu=NU,
                       curator=lambda: skills.verbeter(inst, "afspraken", nieuw, "dag vaak fout", ["gesprek"], nu=NU),
                       uit=type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})())
    assert "afspraken teruggedraaid (4/4 → 3/4)" in uit
    assert TEKST in (skills.winkel(inst) / "actief" / "afspraken" / "SKILL.md").read_text()
