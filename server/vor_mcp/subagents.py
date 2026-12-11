"""Rules for parallel subagents, in code (PRD F-48): at most three at once, never above the background budget.

Claude Code starts a subagent with the `Agent` tool, and the subagent usually keeps running in the background after
that call has returned. So three hooks follow it: `gate` (before the `Agent` call) allows or refuses and reserves a place,
`start` (SubagentStart) turns that reservation into a running subagent, `done` (SubagentStop) frees the place and books the
run. A refusal is a message to the model: it then does the work itself, smaller. The state is a small file with a
lock; a reservation older than two minutes and a run older than 20 minutes are stale (a crash) and ignored.
"""

from __future__ import annotations

import fcntl
import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_PARALLEL = 3
STALE_AFTER = timedelta(minutes=20)
PENDING_AFTER = timedelta(minutes=2)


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
    out = {}
    for k, v in data.items():
        if not isinstance(v, dict):
            continue
        limit = PENDING_AFTER if k.startswith("p:") else STALE_AFTER
        if now - datetime.fromisoformat(v["started"]) < limit:
            out[k] = v
    return out


def _write(inst: dict, running: dict) -> None:
    tmp = _file(inst).with_suffix(".tmp")
    tmp.write_text(json.dumps(running), encoding="utf-8")
    tmp.replace(_file(inst))


def _pending_key(event: dict) -> str:
    tool_input = event.get("tool_input") or {}
    return "p:" + str(event.get("tool_use_id") or f"{event.get('session_id', '')}:{hash(json.dumps(tool_input, sort_keys=True))}")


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
        running[_pending_key(event)] = {"started": now.isoformat(), "type": str((event.get("tool_input") or {}).get("subagent_type") or "general")}
        _write(inst, running)
    return True, ""


def start(inst: dict, event: dict, now: datetime | None = None) -> None:
    """A subagent really started: its reservation (the oldest one) becomes a running entry."""
    now = now or datetime.now(timezone.utc)
    with _slot(inst):
        running = _read(inst, now)
        pending = sorted((k for k in running if k.startswith("p:")), key=lambda k: running[k]["started"])
        if pending:
            running.pop(pending[0])
        running[f"a:{event.get('agent_id', '')}"] = {"started": now.isoformat(), "type": str(event.get("agent_type") or "general")}
        _write(inst, running)


def done(inst: dict, event: dict, now: datetime | None = None) -> None:
    """A subagent has finished: free its place and book the run."""
    now = now or datetime.now(timezone.utc)
    with _slot(inst):
        running = _read(inst, now)
        entry = running.pop(f"a:{event.get('agent_id', '')}", None)
        _write(inst, running)
    if entry:
        seconds = round((now - datetime.fromisoformat(entry["started"])).total_seconds())
        try:
            with open(Path(inst["paths"]["state"]) / "subagent-runs.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": now.isoformat(), "type": entry["type"], "seconds": seconds}) + "\n")
        except OSError:
            pass
