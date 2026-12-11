"""Rules for parallel subagents, in code (PRD F-48): at most three at once, never above the background budget.

Claude Code starts a subagent with the `Agent` tool. Two hooks watch that tool: `vor subagent gate` (before) allows or
refuses, `vor subagent done` (after) frees the place and books the run. A refusal is a message to the model: it
then does the work itself, smaller. The state is a small file with a lock; entries older than 20 minutes are stale
(a crashed session) and ignored.
"""

from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_PARALLEL = 3
STALE_AFTER = timedelta(minutes=20)


def _file(inst: dict) -> Path:
    return Path(inst["paths"]["state"]) / "subagents.json"


@contextmanager
def _slot(inst: dict):
    _file(inst).parent.mkdir(parents=True, exist_ok=True)
    with open(_file(inst).with_suffix(".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _read(inst: dict, now: datetime) -> dict:
    try:
        data = json.loads(_file(inst).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items()
            if isinstance(v, dict) and now - datetime.fromisoformat(v["started"]) < STALE_AFTER}


def _write(inst: dict, running: dict) -> None:
    tmp = _file(inst).with_suffix(".tmp")
    tmp.write_text(json.dumps(running), encoding="utf-8")
    tmp.replace(_file(inst))


def _key(event: dict) -> str:
    tool_input = event.get("tool_input") or {}
    return str(event.get("tool_use_id") or f"{event.get('session_id', '')}:{hash(json.dumps(tool_input, sort_keys=True))}")


def gate(inst: dict, event: dict, may_background, now: datetime | None = None) -> tuple[bool, str]:
    """(allowed, message). `may_background()` returns (bool, reason)."""
    now = now or datetime.now(timezone.utc)
    ok, reason = may_background()
    if not ok:
        return False, (f"No subagents now: the subscription budget is used up ({reason}). "
                       "Do the work yourself in this conversation, in a smaller form.")
    with _slot(inst):
        running = _read(inst, now)
        if len(running) >= MAX_PARALLEL:
            return False, (f"There are already {MAX_PARALLEL} subagents running. Wait for one to finish, "
                           "or do this part yourself.")
        running[_key(event)] = {"started": now.isoformat(), "type": str((event.get("tool_input") or {}).get("subagent_type") or "general")}
        _write(inst, running)
    return True, ""


def done(inst: dict, event: dict, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    with _slot(inst):
        running = _read(inst, now)
        entry = running.pop(_key(event), None)
        _write(inst, running)
    if entry:
        seconds = round((now - datetime.fromisoformat(entry["started"])).total_seconds())
        try:
            with open(Path(inst["paths"]["state"]) / "subagent-runs.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": now.isoformat(), "type": entry["type"], "seconds": seconds}) + "\n")
        except OSError:
            pass
