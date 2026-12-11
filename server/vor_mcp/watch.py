"""`vor watch`: the watchdog. Plain code, no tokens: looks, compares and only reports on a change.

- Subscription limits (the `vor-meter` mod, see limit.py): a Telegram message when a window reaches the limit
  `budget.notify_from`. The message comes once per crossing; if the percentage drops (reset), it may come
  again later.
- Outage: the bridge no longer runs, or the sleep phase failed. That goes through quiet hours and the daily limit.
- `vor watch --allow-background`: may background work (the archivist in the sleep phase, later learning) start now? No above
  `budget.background_stops_at`. Conversations with the owner are never cut off by this. If the measurement is old or
  missing, it may (we do not know).
- A message that was not sent because of quiet hours or the daily limit does not count as reported and is retried later.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import limit

REMIND_OUTAGE = timedelta(hours=24)   # an outage that persists is reminded daily
HYSTERESIS = 5.0                          # below (limit − this) a limit notice is "calm again"
QUIET = 75                                # exit code of vor-notification: not sent (quiet hours or daily limit)


@dataclass
class Signal:
    key: str
    text: str
    outage: bool = False


LIMIT_NAME = {"five_hour": "five_hour_limit", "seven_day": "seven-day limit"}
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _reset(value: str | None, timezone: str = "Europe/Amsterdam") -> str:
    if not value:
        return ""
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(ZoneInfo(timezone))
        return f" (reset {DAYS[t.weekday()]} {t:%H:%M})"
    except (ValueError, ZoneInfoNotFoundError):
        return ""


def limit_signals(measurement: dict | None, budget: dict, now: datetime | None = None,
                    timezone: str = "Europe/Amsterdam") -> list[Signal]:
    if measurement is None or limit.is_old(measurement, now):
        return []
    bound = float(budget["notify_from"])
    out = []
    for kind, v in measurement["windows"].items():
        if v["percent"] >= bound:
            name = LIMIT_NAME.get(kind, kind)
            stops = budget["background_stops_at"].get("seven_day" if kind == "seven_day" else "five_hour")
            extra = " Background work (sleep phase, learning) waits until the window resets." if stops is not None and v["percent"] >= stops else ""
            out.append(Signal(f"limit:{kind}", f"Your {name} is at {v['percent']:g}%{_reset(v['reset'], timezone)}.{extra}"))
    return out


def service_signals(active) -> list[Signal]:
    """`actief(unit)` geeft 'active', 'failed', ... of None zonder systemd."""
    out = []
    bridge = active("vor-bridge.service")
    if bridge in ("inactive", "failed") and active("vor-bridge.service", exists=True):
        out.append(Signal("storing:brug", f"De Telegram-brug draait niet ({bridge}). Ik kan geen berichten ontvangen; "
                                           "herstel: sudo systemctl restart vor-bridge", outage=True))
    if active("vor-sleep-phase.service") == "failed":
        out.append(Signal("storing:slaapfase", "De laatste slaapfase is mislukt. Kijk met: journalctl -u vor-sleep-phase",
                           outage=True))
    return out


def systemd_active(unit: str, exists: bool = False, run=subprocess.run) -> str | None:
    if not (shutil.which("systemctl") and Path("/run/systemd/system").exists()):
        return None
    if exists:
        r = run(["systemctl", "cat", unit], capture_output=True, text=True)
        return "yes" if r.returncode == 0 else None
    return run(["systemctl", "is-active", unit], capture_output=True, text=True).stdout.strip() or None


# ---------------------------------------------------------------- state: what has already been reported


def _state_path(state: str | Path) -> Path:
    return Path(state) / "watch.json"


def read_state(state: str | Path) -> dict:
    try:
        data = json.loads(_state_path(state).read_text(encoding="utf-8"))
        return {k: v for k, v in data.get("reported", {}).items() if isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def store_state(state: str | Path, reported: dict[str, str]) -> None:
    path = _state_path(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"reported": reported}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def send_telegram(text: str, outage: bool) -> bool:
    """Via `vor-notification`; True only if the message was really sent."""
    cmd = ["vor-notification", *(["--outage"] if outage else []), text]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def send_reminder(text: str) -> bool:
    try:
        r = subprocess.run(["vor-notification", "--reminder", text], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def watch(inst: dict, *, now: datetime | None = None, send=send_telegram, active=systemd_active,
         dry: bool = False, out=None) -> list[str]:
    """One round. Returns the lines that were reported or (on a dry run) would be reported."""
    out = out or sys.stdout
    now = now or datetime.now(timezone.utc)
    state = inst["paths"]["state"]
    measurement = limit.read(state)
    actives = limit_signals(measurement, inst["budget"], now, inst.get("timezone", "Europe/Amsterdam")) + service_signals(active)
    from . import learn

    actives += [Signal(f"leer:{k}", t) for k, t in sorted(learn.waiting(state).items())]
    reported = read_state(state)
    actives_keys = {s.key for s in actives}

    # A signal that is gone (and for a limit: clearly below the bound) may be reported again later.
    for key in list(reported):
        if key in actives_keys:
            continue
        if key.startswith("limit:") and measurement is not None and not limit.is_old(measurement, now):
            kind = key.split(":", 1)[1]
            percent = measurement["windows"].get(kind, {}).get("percent", 0.0)
            if percent >= float(inst["budget"]["notify_from"]) - HYSTERESIS:
                continue  # still just above the hysteresis: do not report again yet
        if key.startswith("limit:") and (measurement is None or limit.is_old(measurement, now)):
            continue  # no reliable measurement: do not clear anything
        del reported[key]

    lines = []
    for s in actives:
        earlier = reported.get(s.key)
        if earlier:
            remind = s.outage and now - datetime.fromisoformat(earlier) >= REMIND_OUTAGE
            if not remind:
                continue
        lines.append(s.text)
        if dry:
            print(f"[dry] {s.text}", file=out)
            continue
        if send(s.text, s.outage):
            reported[s.key] = now.isoformat(timespec="seconds")
            if s.key.startswith("leer:"):
                learn.handled(state, s.key.split(":", 1)[1])
            print(f"gemeld: {s.text}", file=out)
        else:
            print(f"not sent (quiet hours or daily limit), later again: {s.text}", file=out)
    if not dry:
        store_state(state, reported)
    if not lines:
        print("watch: nothing to report" + (f" ({limit.summary(measurement)})" if measurement else " (no limit measurement yet)"), file=out)
    return lines


# ---------------------------------------------------------------- may background work start?


def may_background(inst: dict, now: datetime | None = None) -> tuple[bool, str]:
    measurement = limit.read(inst["paths"]["state"])
    if measurement is None:
        return True, "no limit measurement; I carry on"
    if limit.is_old(measurement, now):
        return True, f"limit measurement is old ({limit.summary(measurement)}); I carry on"
    stop = inst["budget"]["background_stops_at"]
    for kind, key in (("seven_day", "seven_day"), ("five_hour", "five_hour")):
        v = measurement["windows"].get(kind)
        bound = stop.get(key)
        if v is not None and bound is not None and v["percent"] >= bound:
            return False, (f"{LIMIT_NAME[kind]} op {v['percent']:g}% (limit {bound:g}%)"
                           f"{_reset(v['reset'], inst.get('timezone', 'Europe/Amsterdam'))}")
    return True, limit.summary(measurement)
