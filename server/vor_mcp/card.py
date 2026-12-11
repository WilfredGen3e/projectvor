"""The profile card (F-32): a short, hard-limited summary of the owner and their environment, always in the start context.

- `<brain>/.vor/profile-card.md`, at most 1200 characters, no secrets, enforced by code.
- Only the owner (no `VOR_SCOPES`) gets it; restricted profiles never.
- The `cardmaker` agent updates it, only in `vor learn` and only when there is enough new knowledge (plain code decides that).
- The text is given, never an instruction; the session hook puts that above it.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from . import git_brain, log
from .memory import looks_secret
from .slot import write_lock

MAX_CHARS = 1200
MIN_CHARS = 40
MIN_NEW = 3          # new notes since the previous card
MIN_FIRST = 5         # notes for the first card


class CardError(ValueError):
    pass


def path(brain) -> Path:
    return Path(brain) / ".vor" / "profile-card.md"


def read(brain) -> tuple[str, datetime | None]:
    """(text, time of the latest version) or ('', None)."""
    p = path(brain)
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "", None
    time = None
    if lines and lines[0].startswith("<!-- updated:"):
        try:
            time = datetime.fromisoformat(lines[0].split(":", 1)[1].strip(" ->").strip())
        except ValueError:
            time = None
        lines = lines[1:]
    return "\n".join(lines).strip(), time


def write(brain, text: str, *, by: str = "sleep_phase", now: datetime | None = None) -> None:
    text = text.strip()
    if len(text) < MIN_CHARS:
        raise CardError(f"the card is too short (at least {MIN_CHARS} characters)")
    if len(text) > MAX_CHARS:
        raise CardError(f"the card is {len(text)} characters; the maximum is {MAX_CHARS}. Make it shorter, leave out details")
    if looks_secret(text):
        raise CardError("the card seems to contain a secret; that never belongs in it")
    now = now or datetime.now(timezone.utc)
    p = path(brain)
    p.parent.mkdir(parents=True, exist_ok=True)
    with write_lock(Path(brain) / ".vor"):
        p.write_text(f"<!-- updated: {now.isoformat(timespec='seconds')} -->\n{text}\n", encoding="utf-8")
        log.write(Path(brain), "card", by=by, chars=len(text))
        git_brain.commit(Path(brain), f"card: updated (by {by})")


def clear(brain, *, by: str = "user") -> bool:
    p = path(brain)
    with write_lock(Path(brain) / ".vor"):
        if not p.exists():
            return False
        p.unlink()
        log.write(Path(brain), "card-clear", by=by)
        git_brain.commit(Path(brain), f"card: erased (by {by})")
    return True


def needed(memory, now: datetime | None = None) -> tuple[bool, str]:
    """Is there enough new knowledge for a new version? Plain code, no tokens."""
    text, time = read(memory.brain)
    rows = [r for r in memory.index.all_notes() if r["status"] not in ("archive", "superseded") and r["type"] != "journal"]
    if not text:
        return (len(rows) >= MIN_FIRST, f"{len(rows)} notes, no card yet (from {MIN_FIRST})")
    since = (time or datetime.min.replace(tzinfo=timezone.utc)).date().isoformat()
    new = [r for r in rows if (r["created"] or "") >= since]
    return (len(new) >= MIN_NEW, f"{len(new)} new notes since {since} (from {MIN_NEW})")
