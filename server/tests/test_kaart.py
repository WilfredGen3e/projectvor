"""De profielkaart: harde grens, geen geheimen, en alleen bijwerken bij genoeg nieuwe kennis."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from vor_mcp import kaart, leer
from vor_mcp.geheugen import Geheugen, nieuwe_brain_voor_test

REPO = Path(__file__).resolve().parents[2]
NU = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
TEKST = "Stef woont met zijn gezin, werkt aan een persoonlijke assistent en houdt van hardlopen op dinsdag."


@pytest.fixture
def g(tmp_path):
    nieuwe_brain_voor_test(tmp_path / "brain", REPO)
    geheugen = Geheugen(tmp_path / "brain", kaders=None)
    yield geheugen
    geheugen.sluit()


def test_harde_grenzen(g):
    with pytest.raises(kaart.KaartFout, match="te kort"):
        kaart.schrijf(g.brain, "kort")
    with pytest.raises(kaart.KaartFout, match="maximum is 1200"):
        kaart.schrijf(g.brain, "woord " * 300)
    with pytest.raises(kaart.KaartFout, match="geheim"):
        kaart.schrijf(g.brain, TEKST + " wachtwoord: hunter2hunter2")
    assert kaart.lees(g.brain) == ("", None)


def test_schrijven_lezen_en_wissen(g):
    kaart.schrijf(g.brain, TEKST, nu=NU)
    tekst, tijd = kaart.lees(g.brain)
    assert tekst == TEKST and tijd == NU
    assert kaart.wis(g.brain) is True and kaart.lees(g.brain)[0] == "" and kaart.wis(g.brain) is False


def test_nodig_pas_bij_genoeg_nieuwe_kennis(g):
    ja, _ = kaart.nodig(g, NU)
    n = len([r for r in g.index.alle()])
    assert ja is (n >= kaart.MIN_EERSTE)
    kaart.schrijf(g.brain, TEKST, nu=datetime.now(timezone.utc))
    assert kaart.nodig(g)[0] is False                      # niets nieuws sinds nu


def test_kaartronde_slaat_over_zonder_nieuws_en_boekt_het_leerbudget(g, tmp_path, monkeypatch):
    inst = {"autonomie": "proef", "paden": {"staat": str(tmp_path / "staat"), "runtime": str(tmp_path / "rt")},
            "budget": {"leren_per_week": 5, "melden_vanaf": 80, "achtergrond_stopt_bij": {"zevendaags": 70, "vijfuurs": 80}}}
    (tmp_path / "staat").mkdir()
    monkeypatch.setattr(kaart, "nodig", lambda geh, nu=None: (False, "niets nieuws"))
    uit = type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})()
    assert leer.kaartronde(inst, g, kaartmaker=lambda: pytest.fail("mag niet draaien"), nu=NU, uit=uit) == "niet nodig"
    monkeypatch.setattr(kaart, "nodig", lambda geh, nu=None: (True, "genoeg"))
    assert leer.kaartronde(inst, g, kaartmaker=lambda: kaart.schrijf(g.brain, TEKST), nu=NU, uit=uit) == "bijgewerkt"
    assert any("profielkaart" in t for t in leer.wachtend(inst["paden"]["staat"]).values())
    assert (tmp_path / "staat" / "leerbudget.jsonl").exists()
    inst["autonomie"] = "uit"
    assert "autonomie staat uit" in leer.kaartronde(inst, g, kaartmaker=lambda: pytest.fail("nee"), nu=NU, uit=uit)
