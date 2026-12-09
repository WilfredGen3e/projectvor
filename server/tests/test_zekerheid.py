from datetime import date

import pytest

from vor_mcp.config import STANDAARD
from vor_mcp import zekerheid as z


def test_bevestigen_volgt_spec_voorbeeld():
    # Spec: 0,50 -> 0,65 -> 0,76 -> 0,83
    waarde = z.startwaarde("gebruiker_terloops", STANDAARD)
    reeks = []
    for _ in range(3):
        waarde = z.bevestig(waarde, STANDAARD)
        reeks.append(round(waarde, 2))
    assert reeks == [0.65, 0.76, 0.83]


def test_expliciet_minimaal_095():
    assert z.bevestig_expliciet(0.4, STANDAARD) == 0.95
    assert z.bevestig_expliciet(0.98, STANDAARD) == 0.98


def test_onbekende_herkomst():
    with pytest.raises(ValueError):
        z.startwaarde("gok", STANDAARD)


def test_verval_halveert_na_halveringstijd():
    waarde = z.effectief(0.8, date(2025, 1, 1), "kennis", STANDAARD, vandaag=date(2026, 1, 1))
    assert waarde == pytest.approx(0.4, abs=0.001)


def test_beslissing_vervalt_niet():
    assert z.effectief(0.8, date(2020, 1, 1), "beslissing", STANDAARD, vandaag=date(2026, 1, 1)) == 0.8


def test_archief_alleen_bij_zwak_en_lang_ongebruikt():
    assert z.moet_naar_archief(0.1, date(2026, 1, 1), STANDAARD, vandaag=date(2026, 12, 1))
    assert not z.moet_naar_archief(0.1, date(2026, 11, 1), STANDAARD, vandaag=date(2026, 12, 1))
    assert not z.moet_naar_archief(0.5, date(2026, 1, 1), STANDAARD, vandaag=date(2026, 12, 1))
