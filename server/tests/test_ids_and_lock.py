from datetime import date

import pytest

from vor_mcp.ids import Counter, journal_id
from vor_mcp.slot import write_lock


def test_ids_lopen_on_en_worden_not_hergebruikt(tmp_path):
    counter = Counter(tmp_path / ".vor" / "counter.json")
    assert counter.new("knowledge") == "K-000001"
    assert counter.new("knowledge") == "K-000002"
    assert counter.new("person") == "P-000001"
    # Nieuwe instantie leest de stand van schijf.
    assert Counter(tmp_path / ".vor" / "counter.json").new("knowledge") == "K-000003"


def test_journal_id_follows_date():
    assert journal_id(date(2026, 12, 9)) == "D-2026-12-09"


def test_unknown_type(tmp_path):
    with pytest.raises(ValueError):
        Counter(tmp_path / "t.json").new("nonsense")


def test_write_lock(tmp_path):
    with write_lock(tmp_path / ".vor"):
        assert (tmp_path / ".vor" / "write.lock").exists()
