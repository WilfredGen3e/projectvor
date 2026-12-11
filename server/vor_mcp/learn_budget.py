"""The learning budget (F-46): how many percentage points of the seven-day limit learning may cost this week.

Plain code, no tokens. Before and after a background task `start`/`stop` reads the meter (limit.py); the difference goes into the
ledger `<state>/learn_budget.jsonl`. The meter is account-wide: if the owner uses Claude themselves during the task, that counts
too. That is deliberately too careful, not too generous.

- kind `learning`: counts against the budget (`budget.learning_per_week`, default 5 points per rolling 7 days).
- kind `maintenance` (the archivist): is in the ledger for insight, does not count against the learning budget.
- An unknown measurement (no or old meter) books `points: null`; it counts as 0, so a broken meter does not block learning
  forever. The watchdog already reports a broken meter.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import limit

WINDOW = timedelta(days=7)
KINDS = ("learning", "maintenance")


def _ledger(state) -> Path:
    return Path(state) / "learn-budget.jsonl"


def _running(state) -> Path:
    return Path(state) / "learn-budget-running.json"


def _seven_days(measurement: dict | None, now: datetime) -> dict | None:
    if measurement is None or limit.is_old(measurement, now):
        return None
    return measurement["windows"].get("seven_day")


def start(state, task: str, kind: str = "learning", now: datetime | None = None) -> None:
    """Remember the meter's state for a task."""
    if kind not in KINDS:
        raise ValueError(f"kind must be {KINDS}")
    now = now or datetime.now(timezone.utc)
    v = _seven_days(limit.read(state), now)
    Path(state).mkdir(parents=True, exist_ok=True)
    _running(state).write_text(json.dumps({
        "task": task, "kind": kind, "start": now.isoformat(timespec="seconds"),
        "percent": None if v is None else v["percent"], "reset": None if v is None else v["reset"]}), encoding="utf-8")


def stop(state, now: datetime | None = None) -> dict | None:
    """Book the difference since `start`. Returns the booking, or None if nothing was running."""
    now = now or datetime.now(timezone.utc)
    try:
        begin = json.loads(_running(state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    after = _seven_days(limit.read(state), now)
    points: float | None
    if begin["percent"] is None or after is None:
        points = None
    elif after["reset"] != begin["reset"]:
        points = after["percent"]               # the window was reset in between: everything since the reset
    else:
        points = max(0.0, round(after["percent"] - begin["percent"], 2))
    line = {"time": now.isoformat(timespec="seconds"), "task": begin["task"], "kind": begin["kind"], "points": points}
    with _ledger(state).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    _running(state).unlink(missing_ok=True)
    return line


def lines(state, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    out = []
    try:
        text = _ledger(state).read_text(encoding="utf-8")
    except OSError:
        return []
    for ln in text.splitlines():
        try:
            r = json.loads(ln)
            if now - datetime.fromisoformat(r["time"]) <= WINDOW:
                out.append(r)
        except (ValueError, KeyError, TypeError):
            continue
    return out


def consumed(state, now: datetime | None = None, kind: str = "learning") -> float:
    return round(sum(r["points"] or 0.0 for r in lines(state, now) if r.get("kind") == kind), 2)


def may_learning(inst: dict, now: datetime | None = None) -> tuple[bool, str]:
    """Is there learning budget left this week? (The general budget of N-12 is checked by `watch.may_background`.)"""
    state = inst["paths"]["state"]
    cap = float(inst["budget"]["learning_per_week"])
    now = now or datetime.now(timezone.utc)
    used = consumed(state, now)
    if used >= cap:
        return False, f"learning budget used up: {used:g} of {cap:g} points in the last 7 days"
    return True, f"learning budget: {used:g} of {cap:g} points used"


def overview(inst: dict, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    state = inst["paths"]["state"]
    _, line = may_learning(inst, now)
    rest = [f"  {r['time'][:16]}  {r['kind']:<9} {r['task']:<22} " + ("unknown" if r["points"] is None else f"{r['points']:g} points")
            for r in lines(state, now)]
    maintenance = consumed(state, now, "maintenance")
    return "\n".join([line, f"maintenance (archivist): {maintenance:g} points in the last 7 days", *rest])
