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


# ---------------------------------------------------------------- runs


class Outbox:
    def __init__(self, works=True):
        self.works, self.messages = works, []

    def __call__(self, text):
        if self.works:
            self.messages.append(text)
        return self.works


def ok_run(text):
    return True, f"answer to: {text}"


ALLOWED = lambda: (True, "ok")          # noqa: E731
BUSY = lambda: (False, "seven-day limit at 75%")   # noqa: E731


def test_a_run_has_a_kind_and_a_reminder_does_not_run_it(inst):
    t = tasks.create(inst, "look up the newest Proxmox version", "daily 13:00", NOW, kind="run")
    assert t["kind"] == "run"
    out = Outbox()
    assert tasks.deliver(inst, out, now=NOW + timedelta(hours=2)) == []     # the reminder delivery leaves runs alone
    assert out.messages == [] and len(tasks.show(inst)) == 1


def test_a_due_run_is_executed_and_the_answer_is_sent_and_it_repeats(inst):
    tasks.create(inst, "look up the newest Proxmox version", "weekly thu 13:00", NOW, kind="run")
    out = Outbox()
    lines = tasks.run_due(inst, ok_run, out, ALLOWED, now=NOW + timedelta(hours=1, minutes=1))
    assert lines == ["1: done"] and "answer to: look up the newest Proxmox version" in out.messages[0]
    assert tasks.show(inst)[0]["next_run"].startswith("2026-12-17T13:00")


def test_a_one_time_run_disappears_afterwards(inst):
    tasks.create(inst, "check the weather", "2026-12-11 09:00", NOW, kind="run")
    tasks.run_due(inst, ok_run, Outbox(), ALLOWED, now=datetime(2026, 12, 11, 9, 1, tzinfo=TZ))
    assert tasks.show(inst) == []


def test_nothing_runs_before_its_time(inst):
    tasks.create(inst, "check", "daily 13:00", NOW, kind="run")
    calls = []
    tasks.run_due(inst, lambda t: calls.append(t) or (True, "x"), Outbox(), ALLOWED, now=NOW)
    assert calls == []


def test_a_run_waits_when_the_budget_is_used_up_and_says_so_once(inst):
    tasks.create(inst, "check", "daily 13:00", NOW, kind="run")
    out, calls = Outbox(), []
    later = NOW + timedelta(hours=1, minutes=1)
    for minutes in (0, 2, 4):
        tasks.run_due(inst, lambda t: calls.append(t) or (True, "x"), out, BUSY, now=later + timedelta(minutes=minutes))
    assert calls == [] and len(out.messages) == 1 and "waits" in out.messages[0]
    # the room is back: now it runs
    assert tasks.run_due(inst, ok_run, out, ALLOWED, now=later + timedelta(minutes=6)) == ["1: done"]


def test_a_run_that_waits_too_long_is_skipped_and_reported(inst):
    tasks.create(inst, "check", "daily 13:00", NOW, kind="run")
    out = Outbox()
    lines = tasks.run_due(inst, ok_run, out, BUSY, now=NOW + timedelta(hours=14))
    assert lines == ["1: skipped"] and "skipped" in out.messages[0]
    assert tasks.show(inst)[0]["next_run"].startswith("2026-12-11T13:00")


def test_a_failed_run_is_reported_and_not_lost(inst):
    tasks.create(inst, "check", "daily 13:00", NOW, kind="run")
    out = Outbox()
    lines = tasks.run_due(inst, lambda t: (False, "timeout"), out, ALLOWED, now=NOW + timedelta(hours=1, minutes=1))
    assert lines == ["1: failed"] and "failed" in out.messages[0] and "timeout" in out.messages[0]


def test_if_sending_fails_the_run_stays_due(inst):
    tasks.create(inst, "check", "daily 13:00", NOW, kind="run")
    later = NOW + timedelta(hours=1, minutes=1)
    assert tasks.run_due(inst, ok_run, Outbox(works=False), ALLOWED, now=later) == ["1: could not send; tries again"]
    assert tasks.run_due(inst, ok_run, Outbox(), ALLOWED, now=later + timedelta(minutes=2)) == ["1: done"]


def test_at_most_ten_runs_and_an_unknown_kind_is_refused(inst):
    for i in range(tasks.MAX_RUNS):
        tasks.create(inst, f"check {i}", "daily 13:00", NOW, kind="run")
    with pytest.raises(TaskError, match="runs"):
        tasks.create(inst, "one too many", "daily 13:00", NOW, kind="run")
    with pytest.raises(TaskError, match="kind"):
        tasks.create(inst, "check", "daily 13:00", NOW, kind="shell")


def test_executing_uses_only_read_tools_and_books_the_cost(tmp_path):
    from types import SimpleNamespace

    from vor_mcp import task_run

    inst = {"paths": {"runtime": str(tmp_path), "state": str(tmp_path)}}
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw["env"]
        return SimpleNamespace(returncode=0, stderr="", stdout='{"result": "Proxmox 9.1", "total_cost_usd": 0.02}')

    ok, answer = task_run.execute(inst, "newest Proxmox?", claude="/bin/claude", run=fake)
    assert (ok, answer) == (True, "Proxmox 9.1")
    allowed = seen["cmd"][seen["cmd"].index("--allowedTools") + 1:seen["cmd"].index("--")]
    assert "mcp__vor__remember" not in allowed and not any(a.startswith("Bash") for a in allowed)
    assert not any(k.startswith("TELEGRAM_") for k in seen["env"])
    assert '"cost": 0.02' in (tmp_path / "task-runs.jsonl").read_text()
