from datetime import date

import pytest

from vor_mcp.ids import Teller, dagboek_id
from vor_mcp.slot import schrijfslot


def test_ids_lopen_op_en_worden_niet_hergebruikt(tmp_path):
    teller = Teller(tmp_path / ".vor" / "teller.json")
    assert teller.nieuw("kennis") == "K-000001"
    assert teller.nieuw("kennis") == "K-000002"
    assert teller.nieuw("persoon") == "P-000001"
    # Nieuwe instantie leest de stand van schijf.
    assert Teller(tmp_path / ".vor" / "teller.json").nieuw("kennis") == "K-000003"


def test_dagboek_id_volgt_datum():
    assert dagboek_id(date(2026, 12, 9)) == "D-2026-12-09"


def test_onbekend_type(tmp_path):
    with pytest.raises(ValueError):
        Teller(tmp_path / "t.json").nieuw("onzin")


def test_schrijfslot(tmp_path):
    with schrijfslot(tmp_path / ".vor"):
        assert (tmp_path / ".vor" / "schrijf.lock").exists()
