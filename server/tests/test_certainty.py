from datetime import date

import pytest

from vor_mcp.config import DEFAULT
from vor_mcp import certainty as z


def test_bevestigen_follows_spec_example():
    # Spec: 0,50 -> 0,65 -> 0,76 -> 0,83
    value = z.start_value("user_casual", DEFAULT)
    reeks = []
    for _ in range(3):
        value = z.confirm(value, DEFAULT)
        reeks.append(round(value, 2))
    assert reeks == [0.65, 0.76, 0.83]


def test_explicit_minimaal_095():
    assert z.confirm_explicit(0.4, DEFAULT) == 0.95
    assert z.confirm_explicit(0.98, DEFAULT) == 0.98


def test_onbekende_origin():
    with pytest.raises(ValueError):
        z.start_value("guess", DEFAULT)


def test_decay_halveert_after_half_life():
    value = z.effective(0.8, date(2025, 1, 1), "knowledge", DEFAULT, today=date(2026, 1, 1))
    assert value == pytest.approx(0.4, abs=0.001)


def test_decision_expires_not():
    assert z.effective(0.8, date(2020, 1, 1), "decision", DEFAULT, today=date(2026, 1, 1)) == 0.8


def test_archive_alleen_update_zwak_en_lang_ongebruikt():
    assert z.must_to_archive(0.1, date(2026, 1, 1), DEFAULT, today=date(2026, 12, 1))
    assert not z.must_to_archive(0.1, date(2026, 11, 1), DEFAULT, today=date(2026, 12, 1))
    assert not z.must_to_archive(0.5, date(2026, 1, 1), DEFAULT, today=date(2026, 12, 1))
