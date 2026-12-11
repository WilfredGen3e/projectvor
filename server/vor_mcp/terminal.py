"""The look of Vör in the terminal: a welcome screen for `vor chat` and a status line for Claude Code.

Plain code, no tokens. Everything is best effort: a missing file or an old measurement leaves a part out, it never
breaks the chat. Colours are ANSI; without a terminal (or with NO_COLOR) there are none.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import limit

EYE = [
    "      ▄▄▄▄▄▄▄▄      ",
    "   ▄▀▀        ▀▀▄   ",
    "  █    ▄▄██▄▄    █  ",
    " ▐    ██████████  ▌ ",
    "  █    ▀▀██▀▀    █  ",
    "   ▀▄▄        ▄▄▀   ",
    "      ▀▀▀▀▀▀▀▀      ",
]
SPINNER_VERBS = ["Remembering", "Weighing certainty", "Making connections", "Searching the brain", "Sleeping on it",
                 "Reading between the notes", "Consulting the archive", "Doubting carefully"]

_BLUE, _LIGHT, _DIM, _RESET, _BOLD = "\033[38;5;63m", "\033[38;5;147m", "\033[2m", "\033[0m", "\033[1m"
_GREEN, _AMBER, _RED = "\033[38;5;78m", "\033[38;5;214m", "\033[38;5;203m"


def use_colour(stream=None) -> bool:
    stream = stream or os.sys.stdout
    return stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def paint(text: str, colour: str, on: bool) -> str:
    return f"{colour}{text}{_RESET}" if on else text


def _brain_numbers(brain: str | Path) -> dict:
    db = Path(brain) / ".vor" / "index.db"
    out = {"notes": None, "conflicts": 0, "counter_evidence": 0}
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
        try:
            rows = con.execute("SELECT status, COUNT(*) FROM notes WHERE type NOT IN ('source', 'journal') GROUP BY status").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return out
    by = dict(rows)
    out["notes"] = by.get("active", 0) + by.get("conflict", 0) + by.get("counter_evidence", 0)
    out["conflicts"] = by.get("conflict", 0)
    out["counter_evidence"] = by.get("counter_evidence", 0)
    return out


def _last_sleep(brain: str | Path) -> datetime | None:
    logs = sorted((Path(brain) / ".vor" / "log").glob("*.jsonl"))
    for log in reversed(logs[-2:]):
        try:
            lines = log.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in reversed(lines[-400:]):
            if '"sleep_phase"' in line:
                try:
                    return datetime.fromisoformat(json.loads(line)["t"])
                except (ValueError, KeyError):
                    continue
    return None


def collect(inst: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    brain, state = inst["paths"]["brain"], inst["paths"]["state"]
    data = {"name": inst.get("name") or "", **_brain_numbers(brain), "sleep": _last_sleep(brain),
            "limits": {}, "skills": None, "tasks": 0, "next_task": None}
    try:
        m = limit.read(state)
        if m and not limit.is_old(m, now):
            data["limits"] = {k: v["percent"] for k, v in m["windows"].items()}
    except Exception:  # noqa: BLE001 - best effort
        pass
    try:
        from . import skills

        data["skills"] = len([s for s in skills.items(inst) if s.get("name")])
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import tasks

        shown = tasks.show(inst)
        data["tasks"] = len(shown)
        if shown:
            data["next_task"] = shown[0]
    except Exception:  # noqa: BLE001
        pass
    return data


def _percent_colour(p: float, stop: float) -> str:
    return _RED if p >= stop else _AMBER if p >= stop - 15 else _GREEN


def _ago(moment: datetime | None, now: datetime) -> str:
    if moment is None:
        return "never"
    seconds = (now - moment).total_seconds()
    if seconds < 3600:
        return f"{max(1, int(seconds // 60))} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} d ago"


def status_line(inst: dict, now: datetime | None = None, colour: bool = False) -> str:
    now = now or datetime.now(timezone.utc)
    d = collect(inst, now)
    stop = inst.get("budget", {}).get("background_stops_at", {})
    parts = []
    if d["notes"] is not None:
        parts.append(paint(f"🧠 {d['notes']}", _LIGHT, colour))
    if d["conflicts"]:
        parts.append(paint(f"⚠️ {d['conflicts']}", _AMBER, colour))
    for kind, label, key in (("seven_day", "week", "seven_day"), ("five_hour", "5h", "five_hour")):
        if kind in d["limits"]:
            p = d["limits"][kind]
            parts.append(paint(f"⚡ {label} {p:g}%", _percent_colour(p, stop.get(key, 80)), colour))
    if d["skills"]:
        parts.append(paint(f"🎓 {d['skills']}", _LIGHT, colour))
    if d["tasks"]:
        parts.append(paint(f"🔔 {d['tasks']}", _LIGHT, colour))
    if d["sleep"]:
        parts.append(paint(f"🌙 {_ago(d['sleep'], now)}", _DIM, colour))
    return "  ".join(parts) or paint("🧠 Vör", _LIGHT, colour)


def banner(inst: dict, now: datetime | None = None, colour: bool = True) -> str:
    now = now or datetime.now(timezone.utc)
    d = collect(inst, now)
    stop = inst.get("budget", {}).get("background_stops_at", {})
    rows = []
    if d["notes"] is not None:
        extra = f"  ({d['counter_evidence']} with counter-evidence)" if d["counter_evidence"] else ""
        rows.append(f"🧠 {d['notes']} notes{extra}")
    rows.append(f"⚠️  {d['conflicts']} open conflict{'s' if d['conflicts'] != 1 else ''}" if d["conflicts"] else "✅ no open conflicts")
    for kind, label, key in (("seven_day", "week", "seven_day"), ("five_hour", "5 hours", "five_hour")):
        if kind in d["limits"]:
            p = d["limits"][kind]
            rows.append(paint(f"⚡ {label}: {p:g}% of your subscription", _percent_colour(p, stop.get(key, 80)), colour))
    if d["skills"] is not None:
        rows.append(f"🎓 {d['skills']} skill{'s' if d['skills'] != 1 else ''} learned")
    if d["next_task"]:
        t = d["next_task"]
        rows.append(f"🔔 next: {t['text'][:40]} ({t['next_run'][:16].replace('T', ' ')})")
    rows.append(f"🌙 last night round: {_ago(d['sleep'], now)}")
    title = "V Ö R" + (f"  ·  {d['name']}" if d["name"] else "")
    art = [paint(line, _BLUE, colour) for line in EYE]
    right = [paint(title, _BOLD + _LIGHT, colour), paint("a second brain that gets to know you", _DIM, colour), "", *rows]
    height = max(len(art), len(right))
    art += [" " * len(EYE[0])] * (height - len(art))
    right += [""] * (height - len(right))
    return "\n" + "\n".join(f" {a}   {r}" for a, r in zip(art, right)) + "\n"
