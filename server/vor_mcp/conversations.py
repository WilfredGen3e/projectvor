"""Search earlier Claude Code sessions (PRD §7, `search_conversations`).

Claude Code stores every session as JSONL under `~/.claude/projects/<workdir>/`. We only read the plain
text of user and assistant (no tool output, no hooks, no thinking blocks) and search it by
words. They are small files; an index is not needed.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

MAX_FILES = 400
FRAGMENT = 240


def session_dir() -> Path | None:
    """Directory with sessions: $VOR_SESSIONS, otherwise that of the workdir (from $VOR_RUNTIME or the current directory)."""
    if os.environ.get("VOR_SESSIONS"):
        return Path(os.environ["VOR_SESSIONS"])
    work = Path(os.environ.get("VOR_RUNTIME") or os.getcwd()).resolve()
    candidate = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(work))
    return candidate if candidate.is_dir() else None


def _text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def messages(path: Path):
    """(role, time, text) per plain message in one session file."""
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") not in ("user", "assistant") or not isinstance(d.get("message"), dict):
                    continue
                text = _text(d["message"]).strip()
                if text:
                    yield d["type"], d.get("timestamp", ""), text
    except OSError:
        return


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", text.lower()) if len(w) > 2]


def search(query: str, *, dir_: Path | None = None, max_: int = 5) -> dict:
    dir_ = dir_ or session_dir()
    terms = set(_words(query))
    if not terms:
        return {"status": "error", "error": "query is empty"}
    if dir_ is None or not dir_.is_dir():
        return {"status": "ok", "results": [], "explanation": "no sessions found"}
    hits = []
    files = sorted(dir_.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:MAX_FILES]
    for path in files:
        for role, time, text in messages(path):
            if text.startswith(("<system-reminder>", "<command-", "[eval ·")):
                continue
            matched = terms & set(_words(text))
            if matched:
                hits.append((len(matched), time, path.stem, role, text))
    hits.sort(key=lambda t: (t[0], t[1]), reverse=True)
    out = []
    for score, time, session, role, text in hits[: max(1, min(max_, 20))]:
        i = min((text.lower().find(t) for t in terms if t in text.lower()), default=0)
        begin = max(0, i - FRAGMENT // 3)
        out.append({
            "session": session, "time": time, "role": role, "score": score,
            "fragment": ("…" if begin else "") + text[begin:begin + FRAGMENT].replace("\n", " "),
        })
    return {"status": "ok", "results": out}
