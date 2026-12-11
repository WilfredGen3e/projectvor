"""Carrying out a scheduled run: one read-only Claude session, booked in `task-runs.jsonl`."""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from . import limit

TIMEOUT_SECONDS = 600
ALLOWED = ["mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts", "mcp__vor__search_conversations",
           "mcp__vor__search_skills", "WebSearch", "WebFetch"]
PROMPT = ("This is a task the owner scheduled earlier. Carry it out now, read-only: search the memory and the web "
          "if needed, but do not store anything and do not change anything. Answer in the owner's language, short "
          "enough for a Telegram message.\n\nTask: ")


def book(state: str | Path, line: dict) -> None:
    try:
        with open(Path(state) / "task-runs.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


def execute(inst: dict, text: str, *, claude: str | None = None, run=subprocess.run) -> tuple[bool, str]:
    """Returns (ok, answer or error)."""
    if not claude:
        from .check import claude_path

        claude = claude_path()
    if not claude:
        return False, "Claude Code not found"
    runtime = inst["paths"]["runtime"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("TELEGRAM_")}
    env.update(limit.plugin_env(runtime))
    start = time.monotonic()
    try:
        r = run([claude, "-p", "--model", "sonnet", "--output-format", "json", "--allowedTools", *ALLOWED, "--",
                 PROMPT + text], cwd=runtime, env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
                stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        ok, answer, cost = False, "timeout", None
    except OSError as e:
        ok, answer, cost = False, str(e), None
    else:
        try:
            data = json.loads(r.stdout[r.stdout.index("{"):])
            ok = not data.get("is_error") and r.returncode == 0
            answer, cost = str(data.get("result") or ""), data.get("total_cost_usd")
        except ValueError:
            ok, answer, cost = False, (r.stderr or r.stdout or f"exit {r.returncode}").strip()[-300:], None
    book(inst["paths"]["state"], {"time": datetime.now(timezone.utc).isoformat(), "ok": ok, "cost": cost,
                                  "seconds": round(time.monotonic() - start)})
    return ok, answer
