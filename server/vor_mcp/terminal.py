"""The look of Vör in the terminal: a welcome screen for `vor chat` and a status line for Claude Code.

Plain code, no tokens. Everything is best effort: a missing file or an old measurement leaves a part out, it never
breaks the chat. Colours are ANSI; without a terminal (or with NO_COLOR) there are none.
"""

from __future__ import annotations

import json
import math
import os
import random
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import limit

BRAIN_WIDTH, BRAIN_HEIGHT = 30, 11
FINAL_ANGLE = 0.6
SPINNER_VERBS = ["Remembering", "Weighing certainty", "Making connections", "Searching the brain", "Sleeping on it",
                 "Reading between the notes", "Consulting the archive", "Doubting carefully"]

_BLUE, _LIGHT, _DIM, _RESET, _BOLD = "\033[38;5;33m", "\033[38;5;117m", "\033[2m", "\033[0m", "\033[1m"
_DEPTH = [17, 18, 19, 25, 26, 32, 33, 39, 45, 51, 87]   # dark blue (far) to bright cyan (near)
_GREEN, _AMBER, _RED = "\033[38;5;78m", "\033[38;5;214m", "\033[38;5;203m"


def use_colour(stream=None) -> bool:
    stream = stream or os.sys.stdout
    return stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def paint(text: str, colour: str, on: bool) -> str:
    return f"{colour}{text}{_RESET}" if on else text


def _brain_points() -> list[tuple[float, float, float, str]]:
    """A brain made of digits: two hemispheres with a fissure and folds, the same on every run."""
    rng = random.Random(7)
    points = []
    while len(points) < 1500:
        theta, phi = rng.uniform(0, 2 * math.pi), math.acos(rng.uniform(-1, 1))
        fold = 1 + 0.09 * math.sin(7 * theta + 2 * phi) * math.sin(5 * phi) + 0.04 * math.sin(13 * theta)
        x, y, z = math.sin(phi) * math.cos(theta), math.cos(phi), math.sin(phi) * math.sin(theta)
        if abs(x) < 0.07 and y > -0.2:        # the fissure between the hemispheres
            continue
        sag = 1 - 0.18 * max(0.0, -y)          # flatter underneath
        points.append((1.05 * x * fold, 0.78 * y * fold * sag, 0.85 * z * fold, rng.choice("0123456789ABCDEF")))
    return points


_POINTS = _brain_points()


def brain_frame(angle: float, colour: bool = True) -> list[str]:
    """The brain turned by `angle` (radians) around its vertical axis, BRAIN_HEIGHT lines of BRAIN_WIDTH characters."""
    w, h = BRAIN_WIDTH, BRAIN_HEIGHT
    ca, sa, tilt = math.cos(angle), math.sin(angle), 0.18
    cells: dict[tuple[int, int], tuple[float, str]] = {}
    for x, y, z, ch in _POINTS:
        rx, rz = x * ca + z * sa, -x * sa + z * ca
        ry, rz = y * math.cos(tilt) - rz * math.sin(tilt), y * math.sin(tilt) + rz * math.cos(tilt)
        col, row = int(w / 2 + rx * (w / 2 - 1)), int(h / 2 + 0.3 - ry * (h / 2 - 0.4) * 1.12)
        if 0 <= col < w and 0 <= row < h and ((col, row) not in cells or cells[(col, row)][0] > rz):
            cells[(col, row)] = (rz, ch)
    lines = []
    for row in range(h):
        out = []
        for col in range(w):
            if (col, row) not in cells:
                out.append(" ")
                continue
            depth, ch = cells[(col, row)]
            shade = _DEPTH[max(0, min(len(_DEPTH) - 1, int((0.9 - depth) / 1.8 * len(_DEPTH))))]
            out.append(f"\033[38;5;{shade}m{ch}" if colour else ch)
        lines.append("".join(out) + (_RESET if colour else ""))
    return lines


def intro(stream=None, frames: int = 34, delay: float = 0.06, sleep=time.sleep) -> None:
    """A short turn of the brain at the top of the screen; it ends on the angle that the welcome screen keeps."""
    stream = stream or sys.stdout
    if not use_colour(stream) or os.environ.get("VOR_NO_INTRO"):
        return
    try:
        stream.write("\033[?25l\n")
        for i in range(frames):
            angle = FINAL_ANGLE + 2 * math.pi * (1 - i / (frames - 1)) ** 2   # slows down and settles
            if i:
                stream.write(f"\033[{BRAIN_HEIGHT}A")
            stream.write("\n".join(f"  {line}" for line in brain_frame(angle)) + "\n")
            stream.flush()
            sleep(delay)
        stream.write(f"\033[{BRAIN_HEIGHT}A\033[J")   # the welcome screen draws the brain again, in its place
    finally:
        stream.write("\033[?25h")
        stream.flush()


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
    art = brain_frame(FINAL_ANGLE, colour)
    right = ["", "", paint(title, _BOLD + _LIGHT, colour), paint("a second brain that gets to know you", _DIM, colour), "", *rows]
    height = max(len(art), len(right))
    art += [" " * BRAIN_WIDTH] * (height - len(art))
    right += [""] * (height - len(right))
    return "\n".join(f"  {a}   {r}" for a, r in zip(art, right, strict=True)) + "\n"
