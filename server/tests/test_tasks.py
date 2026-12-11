"""Herinneringen: tijdstippen, grenzen, aflevering één keer (of herhaald) en niets kwijt als versturen mislukt."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from vor_mcp import tasks
from vor_mcp.tasks import TaskError

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)          # donderdag


@pytest.fixture
def inst(tmp_path):
    return {"timezone": "Europe/Amsterdam", "paths": {"state": str(tmp_path)}}


@pytest.mark.parametrize("when, expected", [
    ("2026-12-11 09:00", datetime(2026, 12, 11, 9, 0, tzinfo=TZ)),
    ("2026-12-11T09:00", datetime(2026, 12, 11, 9, 0, tzinfo=TZ)),
    ("dagelijks 13:00", datetime(2026, 12, 10, 13, 0, tzinfo=TZ)),
    ("dagelijks 08:00", datetime(2026, 12, 11, 8, 0, tzinfo=TZ)),
    ("wekelijks do 13:00", datetime(2026, 12, 10, 13, 0, tzinfo=TZ)),
    ("wekelijks do 08:00", datetime(2026, 12, 17, 8, 0, tzinfo=TZ)),
    ("wekelijks ma 08:00", datetime(2026, 12, 14, 8, 0, tzinfo=TZ)),
])
def test_next_moment(when, expected):
    assert tasks.next_run(when, NOW, TZ) == expected


@pytest.mark.parametrize("when, text, word", [
    ("2026-12-09 09:00", "bel de tandarts", "voorbij"), ("morgen", "bel", "when"),
    ("2026-02-30 09:00", "bel de tandarts", "date"), ("dagelijks 25:00", "bel de tandarts", "UU:MM"),
    ("2028-01-01 09:00", "bel de tandarts", "year"), ("dagelijks 09:00", "x", "text"),
    ("dagelijks 09:00", "wachtwoord: hunter2hunter2", "secret"),
])
def test_what_not_can(inst, when, text, word):
    with pytest.raises(TaskError, match=word):
        tasks.create(inst, text, when, NOW)
    assert tasks.show(inst) == []


def test_once_becomes_een_keer_afgeleverd_en_repeating_schuift_on(inst):
    tasks.create(inst, "bel de tandarts", "2026-12-10 12:30", NOW)
    tasks.create(inst, "vuilnis buiten", "wekelijks do 12:30", NOW)
    gekregen = []
    send = lambda t: gekregen.append(t) or True
    assert tasks.deliver(inst, send, NOW) == []
    assert len(tasks.deliver(inst, send, NOW + timedelta(minutes=31))) == 2
    assert gekregen[0] == "Herinnering: bel de tandarts"
    rest = tasks.show(inst)
    assert [t["text"] for t in rest] == ["vuilnis buiten"] and rest[0]["next_run"].startswith("2026-12-17T12:30")
    assert tasks.deliver(inst, send, NOW + timedelta(minutes=33)) == []


def test_not_sent_remains_staan(inst):
    tasks.create(inst, "bel de tandarts", "2026-12-10 12:30", NOW)
    assert tasks.deliver(inst, lambda t: False, NOW + timedelta(hours=1)) == []
    assert len(tasks.show(inst)) == 1
    assert tasks.deliver(inst, lambda t: True, NOW + timedelta(hours=2)) == ["bel de tandarts"]


def test_stoppen_en_maximum(inst):
    for i in range(tasks.MAX_ACTIVE):
        tasks.create(inst, f"taak {i}", "dagelijks 09:00", NOW)
    with pytest.raises(TaskError, match="al 20"):
        tasks.create(inst, "nog een", "dagelijks 09:00", NOW)
    assert tasks.stop(inst, 1)["text"] == "taak 0"
    with pytest.raises(TaskError, match="geen taak"):
        tasks.stop(inst, 999)
