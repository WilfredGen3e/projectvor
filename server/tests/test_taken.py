"""Herinneringen: tijdstippen, grenzen, aflevering één keer (of herhaald) en niets kwijt als versturen mislukt."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from vor_mcp import taken
from vor_mcp.taken import TaakFout

TZ = ZoneInfo("Europe/Amsterdam")
NU = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)          # donderdag


@pytest.fixture
def inst(tmp_path):
    return {"tijdzone": "Europe/Amsterdam", "paden": {"staat": str(tmp_path)}}


@pytest.mark.parametrize("wanneer, verwacht", [
    ("2026-12-11 09:00", datetime(2026, 12, 11, 9, 0, tzinfo=TZ)),
    ("2026-12-11T09:00", datetime(2026, 12, 11, 9, 0, tzinfo=TZ)),
    ("dagelijks 13:00", datetime(2026, 12, 10, 13, 0, tzinfo=TZ)),
    ("dagelijks 08:00", datetime(2026, 12, 11, 8, 0, tzinfo=TZ)),
    ("wekelijks do 13:00", datetime(2026, 12, 10, 13, 0, tzinfo=TZ)),
    ("wekelijks do 08:00", datetime(2026, 12, 17, 8, 0, tzinfo=TZ)),
    ("wekelijks ma 08:00", datetime(2026, 12, 14, 8, 0, tzinfo=TZ)),
])
def test_volgende_moment(wanneer, verwacht):
    assert taken.volgende(wanneer, NU, TZ) == verwacht


@pytest.mark.parametrize("wanneer, tekst, woord", [
    ("2026-12-09 09:00", "bel de tandarts", "voorbij"), ("morgen", "bel", "wanneer"),
    ("2026-02-30 09:00", "bel de tandarts", "datum"), ("dagelijks 25:00", "bel de tandarts", "UU:MM"),
    ("2028-01-01 09:00", "bel de tandarts", "jaar"), ("dagelijks 09:00", "x", "tekst"),
    ("dagelijks 09:00", "wachtwoord: hunter2hunter2", "geheim"),
])
def test_wat_niet_kan(inst, wanneer, tekst, woord):
    with pytest.raises(TaakFout, match=woord):
        taken.maak(inst, tekst, wanneer, NU)
    assert taken.toon(inst) == []


def test_eenmalig_wordt_een_keer_afgeleverd_en_herhalend_schuift_op(inst):
    taken.maak(inst, "bel de tandarts", "2026-12-10 12:30", NU)
    taken.maak(inst, "vuilnis buiten", "wekelijks do 12:30", NU)
    gekregen = []
    stuur = lambda t: gekregen.append(t) or True
    assert taken.lever_af(inst, stuur, NU) == []
    assert len(taken.lever_af(inst, stuur, NU + timedelta(minutes=31))) == 2
    assert gekregen[0] == "Herinnering: bel de tandarts"
    over = taken.toon(inst)
    assert [t["tekst"] for t in over] == ["vuilnis buiten"] and over[0]["volgende"].startswith("2026-12-17T12:30")
    assert taken.lever_af(inst, stuur, NU + timedelta(minutes=33)) == []


def test_niet_verstuurd_blijft_staan(inst):
    taken.maak(inst, "bel de tandarts", "2026-12-10 12:30", NU)
    assert taken.lever_af(inst, lambda t: False, NU + timedelta(hours=1)) == []
    assert len(taken.toon(inst)) == 1
    assert taken.lever_af(inst, lambda t: True, NU + timedelta(hours=2)) == ["bel de tandarts"]


def test_stoppen_en_maximum(inst):
    for i in range(taken.MAX_ACTIEF):
        taken.maak(inst, f"taak {i}", "dagelijks 09:00", NU)
    with pytest.raises(TaakFout, match="al 20"):
        taken.maak(inst, "nog een", "dagelijks 09:00", NU)
    assert taken.stop(inst, 1)["tekst"] == "taak 0"
    with pytest.raises(TaakFout, match="geen taak"):
        taken.stop(inst, 999)
