"""Reminders: times, limits, delivery once (or repeated) and nothing lost when sending fails."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from vor_mcp import tasks
from vor_mcp.tasks import TaskError

TZ = ZoneInfo("Europe/Amsterdam")
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)          # Thursday


@pytest.fixture
def inst(tmp_path):
    return {"timezone": "Europe/Amsterdam", "paths": {"state": str(tmp_path)}}


@pytest.mark.parametrize("when, expected", [
    ("2026-12-11 09:00", datetime(2026, 12, 11, 9, 0, tzinfo=TZ)),
    ("2026-12-11T09:00", datetime(2026, 12, 11, 9, 0, tzinfo=TZ)),
    ("daily 13:00", datetime(2026, 12, 10, 13, 0, tzinfo=TZ)),
    ("daily 08:00", datetime(2026, 12, 11, 8, 0, tzinfo=TZ)),
    ("weekly thu 13:00", datetime(2026, 12, 10, 13, 0, tzinfo=TZ)),
    ("weekly thu 08:00", datetime(2026, 12, 17, 8, 0, tzinfo=TZ)),
    ("weekly mon 08:00", datetime(2026, 12, 14, 8, 0, tzinfo=TZ)),
])
def test_next_moment(when, expected):
    assert tasks.next_run(when, NOW, TZ) == expected


@pytest.mark.parametrize("when, text, word", [
    ("2026-12-09 09:00", "call the dentist", "passed"), ("tomorrow", "call", "when"),
    ("2026-02-30 09:00", "call the dentist", "date"), ("daily 25:00", "call the dentist", "HH:MM"),
    ("2028-01-01 09:00", "call the dentist", "year"), ("daily 09:00", "x", "text"),
    ("daily 09:00", "password: hunter2hunter2", "secret"),
])
def test_what_not_can(inst, when, text, word):
    with pytest.raises(TaskError, match=word):
        tasks.create(inst, text, when, NOW)
    assert tasks.show(inst) == []


def test_once_becomes_a_time_delivered_and_repeating_moves_on(inst):
    tasks.create(inst, "call the dentist", "2026-12-10 12:30", NOW)
    tasks.create(inst, "garbage out", "weekly thu 12:30", NOW)
    received = []
    send = lambda t: received.append(t) or True
    assert tasks.deliver(inst, send, NOW) == []
    assert len(tasks.deliver(inst, send, NOW + timedelta(minutes=31))) == 2
    assert received[0] == "Reminder: call the dentist"
    rest = tasks.show(inst)
    assert [t["text"] for t in rest] == ["garbage out"] and rest[0]["next_run"].startswith("2026-12-17T12:30")
    assert tasks.deliver(inst, send, NOW + timedelta(minutes=33)) == []


def test_not_sent_remains_stand(inst):
    tasks.create(inst, "call the dentist", "2026-12-10 12:30", NOW)
    assert tasks.deliver(inst, lambda t: False, NOW + timedelta(hours=1)) == []
    assert len(tasks.show(inst)) == 1
    assert tasks.deliver(inst, lambda t: True, NOW + timedelta(hours=2)) == ["call the dentist"]


def test_stop_and_maximum(inst):
    for i in range(tasks.MAX_ACTIVE):
        tasks.create(inst, f"taak {i}", "daily 09:00", NOW)
    with pytest.raises(TaskError, match="already 20"):
        tasks.create(inst, "yet another", "daily 09:00", NOW)
    assert tasks.stop(inst, 1)["text"] == "taak 0"
    with pytest.raises(TaskError, match="no task"):
        tasks.stop(inst, 999)
