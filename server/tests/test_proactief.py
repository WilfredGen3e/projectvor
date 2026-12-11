"""Briefing en avondvraag: alleen melden als er iets is, en het antwoord op de avondvraag krijgt context."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import proactief, skills

NU = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)


class Geheugen:
    def __init__(self, conflicten=0):
        self.n = conflicten

    def conflicten(self, alle=False):
        return {"aantal": self.n}


@pytest.fixture
def inst(tmp_path):
    (tmp_path / "staat").mkdir()
    return {"autonomie": "proef", "paden": {"staat": str(tmp_path / "staat"), "runtime": str(tmp_path / "runtime")},
            "budget": {"leren_per_week": 5}}


def test_briefing_zonder_nieuws_stuurt_niets(inst, monkeypatch):
    monkeypatch.setattr("vor_mcp.onderhoud.inbox_lijst", lambda g: [])
    verstuurd = []
    ok = proactief.briefing(inst, Geheugen(), stuur=lambda t, s: verstuurd.append(t) or True, nu=NU, uit=lambda m: None)
    assert ok is False and verstuurd == []


def test_briefing_noemt_conflicten_inbox_en_skills(inst, monkeypatch):
    monkeypatch.setattr("vor_mcp.onderhoud.inbox_lijst", lambda g: [1, 2])
    skills.maak(inst, "afspraken", "Gebruik bij vragen over vaste afspraken",
                "Als er naar een vaste afspraak wordt gevraagd: zoek eerst op de naam, daarna op de dag. Noem de zekerheid.",
                ["L-000001"], ["mcp__vor__search"], nu=NU)
    verstuurd = []
    proactief.briefing(inst, Geheugen(1), stuur=lambda t, s: verstuurd.append(t) or True, nu=NU, uit=lambda m: None)
    tekst = verstuurd[0]
    assert tekst.startswith("Goedemorgen.") and "1 conflict wacht" in tekst and "2 berichten in de inbox" in tekst
    assert "Skills op proef: afspraken" in tekst


def test_avondvraag_wordt_onthouden_en_geeft_eenmalig_context(inst):
    staat = inst["paden"]["staat"]
    assert proactief.avondvraag(inst, stuur=lambda t, s: True, nu=NU, uit=lambda m: None) is True
    regel = proactief.context_voor_antwoord(staat, NU + timedelta(minutes=30))
    assert "avondvraag" in regel and "journal" in regel
    assert proactief.context_voor_antwoord(staat, NU + timedelta(minutes=31)) == ""   # eenmalig


def test_te_laat_antwoord_krijgt_geen_context_en_niet_verstuurd_laat_geen_spoor(inst):
    staat = inst["paden"]["staat"]
    proactief.avondvraag(inst, stuur=lambda t, s: True, nu=NU, uit=lambda m: None)
    assert proactief.context_voor_antwoord(staat, NU + timedelta(hours=5)) == ""
    assert proactief.avondvraag(inst, stuur=lambda t, s: False, nu=NU, uit=lambda m: None) is False
    assert proactief.context_voor_antwoord(staat, NU) == ""
