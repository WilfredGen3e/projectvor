"""Own scheduled reminders (`schedule_task`, PRD §7): recorded by Vör, delivered by plain code.

- A task is a reminder: a short text that arrives in Telegram at a time. Delivering costs no tokens; no model runs
  and nothing is executed.
- Time: `YYYY-MM-DD HH:MM` (once), `daily HH:MM` or `weekly <mon..sun> HH:MM`, in the timezone from `vor.yaml`.
- The watchdog delivers (every few minutes). A reminder goes through quiet hours and the daily limit: the owner asked for this
  time. If sending fails, the next round tries again.
- Limits: at most 20 active tasks, text up to 300 characters, no secrets, no more than a year ahead.
"""

from __future__ import annotations

import fcntl
import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .memory import looks_secret

MAX_ACTIVE = 20
MAX_TEXT = 300
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_ONCE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})$")
_DAILY = re.compile(r"^daily (\d{2}:\d{2})$")
_WEEKLY = re.compile(r"^weekly (mon|tue|wed|thu|fri|sat|sun) (\d{2}:\d{2})$")


class TaskError(ValueError):
    pass


def _tz(inst: dict) -> ZoneInfo:
    return ZoneInfo(inst.get("timezone", "Europe/Amsterdam"))


def _path(inst: dict) -> Path:
    return Path(inst["paths"]["state"]) / "jobs.json"


@contextmanager
def _slot(inst: dict):
    """The MCP server and the watchdog both write; one at a time."""
    _path(inst).parent.mkdir(parents=True, exist_ok=True)
    with open(_path(inst).with_suffix(".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _read(inst: dict) -> list[dict]:
    try:
        data = json.loads(_path(inst).read_text(encoding="utf-8"))
        return [t for t in data if isinstance(t, dict) and "id" in t]
    except (OSError, ValueError):
        return []


def _write(inst: dict, tasks: list[dict]) -> None:
    tmp = _path(inst).with_suffix(".tmp")
    tmp.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_path(inst))


def _on(date, time: str, tz: ZoneInfo) -> datetime:
    u, m = (int(x) for x in time.split(":"))
    if not (0 <= u < 24 and 0 <= m < 60):
        raise TaskError("time: use HH:MM")
    return datetime(date.year, date.month, date.day, u, m, tzinfo=tz)


def next_run(when: str, after: datetime, tz: ZoneInfo) -> datetime | None:
    """The next moment of `when` after `after`; None if a one-time moment has passed. Errors are TaskError."""
    when = when.strip().lower()
    local = after.astimezone(tz)
    if m := _ONCE.match(when.upper().replace("T", " ") if "T" in when.upper() else when):
        try:
            date = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError as e:
            raise TaskError("that date does not exist") from e
        moment = _on(date, m.group(2), tz)
        return moment if moment > after else None
    if m := _DAILY.match(when):
        moment = _on(local.date(), m.group(1), tz)
        return moment if moment > after else _on(local.date() + timedelta(days=1), m.group(1), tz)
    if m := _WEEKLY.match(when):
        ahead = (DAYS.index(m.group(1)) - local.weekday()) % 7
        moment = _on(local.date() + timedelta(days=ahead), m.group(2), tz)
        return moment if moment > after else _on(local.date() + timedelta(days=ahead + 7), m.group(2), tz)
    raise TaskError("when: 'YYYY-MM-DD HH:MM', 'daily HH:MM' or 'weekly mon HH:MM'")


def create(inst: dict, instruction: str, when: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    instruction = (instruction or "").strip()
    if not 3 <= len(instruction) <= MAX_TEXT:
        raise TaskError(f"instruction: the text of the reminder, 3 to {MAX_TEXT} characters")
    if looks_secret(instruction):
        raise TaskError("the text seems to contain a secret")
    moment = next_run(when or "", now, _tz(inst))
    if moment is None:
        raise TaskError("that time has already passed")
    if moment - now > timedelta(days=366):
        raise TaskError("no more than a year ahead")
    with _slot(inst):
        tasks = _read(inst)
        if len(tasks) >= MAX_ACTIVE:
            raise TaskError(f"already {MAX_ACTIVE} scheduled tasks; stop one first")
        number = max([t["id"] for t in tasks], default=0) + 1
        task = {"id": number, "text": instruction, "when": when.strip().lower(), "next_run": moment.isoformat()}
        _write(inst, [*tasks, task])
    return task


def show(inst: dict) -> list[dict]:
    return sorted(_read(inst), key=lambda t: t["next_run"])


def stop(inst: dict, number: int) -> dict:
    with _slot(inst):
        tasks = _read(inst)
        drop = [t for t in tasks if t["id"] == number]
        if not drop:
            raise TaskError(f"there is no task {number}")
        _write(inst, [t for t in tasks if t["id"] != number])
    return drop[0]


def deliver(inst: dict, send, now: datetime | None = None) -> list[str]:
    """Send what is due. `send(text)` returns True if it was really sent. Returns the texts."""
    now = now or datetime.now(timezone.utc)
    sent = []
    with _slot(inst):
        tasks, remains = _read(inst), []
        for t in tasks:
            if datetime.fromisoformat(t["next_run"]) > now or not send(f"Reminder: {t['text']}"):
                remains.append(t)
                continue
            sent.append(t["text"])
            if _ONCE.match(t["when"].replace("t", " ")):
                continue
            remains.append({**t, "next_run": next_run(t["when"], now, _tz(inst)).isoformat()})
        if sent:
            _write(inst, remains)
    return sent
