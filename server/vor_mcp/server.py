"""vor-mcp: Vör's memory server (MCP over stdio).

The tools have English names (`remember`, `search`, `read`, ...).
Phase 1: remember, search, read, confirm, relate, conflicts, resolve_conflict and journal work.
Phase 3: search_conversations, search_skills and schedule_task (reminders) work.
"""

from __future__ import annotations

import functools
import os
import threading

from mcp.server.mcpserver import MCPServer

from .memory import Memory, MemoryFault
from .note import NoteError

mcp = MCPServer("vor")

TOOLS = [
    "remember", "inbox", "search", "read", "confirm", "relate", "conflicts", "resolve_conflict", "forget",
    "journal", "search_conversations", "search_skills", "schedule_task",
]


_memory: Memory | None = None


def scopes_from_environment() -> list[str] | None:
    """VOR_SCOPES="family,homelab" restricts this session to those scopes (ADR 0007). Not set: everything. Set but
    empty: nothing (a wrong setting must never grant more access)."""
    value = os.environ.get("VOR_SCOPES")
    return None if value is None else [k.strip() for k in value.split(",") if k.strip()]


def memory() -> Memory:
    global _memory
    if _memory is None:
        _memory = Memory(os.environ.get("VOR_BRAIN"), scopes=scopes_from_environment(),
                             profile=os.environ.get("VOR_PROFILE"))
    return _memory


# Tool calls arrive on different worker threads and share one Memory with one database connection: one at a time.
_one_at_a_time = threading.Lock()


def _safe(fn):
    """One memory tool at a time. Errors become an answer Claude can explain, not a crash of the server."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            with _one_at_a_time:
                return fn(*args, **kwargs)
        except (MemoryFault, NoteError) as e:
            return {"status": "error", "error": str(e)}

    return wrapper


@mcp.tool(name="remember")
@_safe
def remember(text: str, scope: str, type: str = "knowledge", origin: str = "user_casual",
            title: str | None = None, topics: list[str] | None = None, synonyms: list[str] | None = None,
            source: str | None = None, verdict: str | None = None, target: str | None = None,
            follows_from: list[str] | None = None) -> dict:
    """Record one fact, preference, decision, lesson, insight, person or project.

    One subject per note. If the user adds to or changes something that is already noted (the same trip, project,
    person or preference), rewrite that note: verdict="update", target=its ID, text=the complete new text with
    everything that still holds. Never put a second note beside it.

    One subject per call. scope: one of the scopes from your work rules. type: knowledge, preference, insight,
    decision, lesson, person or project. origin: user_explicit ("remember this"), user_casual
    (mentioned in passing), external (outside source), derived (your own conclusion). source: where it comes from
    (URL, document or S-ID); leave empty for something the user says. An insight (your own conclusion,
    origin derived) requires follows_from = the IDs it follows from.

    If it resembles something that already exists, you get status "check" with candidates. Then call again
    with verdict = new | same | update | addition | pushback and target = the ID of the candidate (not for new).
    addition is only for a separate fact that stands on its own; update only for what the user said themselves.
    On status "conflict": if the user's current message is itself the correction, resolve it straight away with
    resolve_conflict; only when it is unclear which is right, ask.
    """
    return memory().remember(text, title=title, type_=type, origin=origin, scope=scope,
                              topics=topics, synonyms=synonyms, source=source, verdict=verdict, target=target,
                              follows_from=follows_from)


@mcp.tool(name="inbox")
@_safe
def inbox(text: str) -> dict:
    """Put a loose idea or message in the inbox, without organising. The sleep phase processes it at night.

    Use this for quick thoughts ("idea: ...", "don't forget: ...") when sorting it out now is not needed.
    Clear facts are better recorded directly with remember.
    """
    from .maintenance import inbox_write

    return inbox_write(memory(), text)


@mcp.tool(name="search")
@_safe
def search(query: str, scope: str | None = None, min_certainty: float = 0.0, max: int = 10,
         also_archive: bool = False) -> dict:
    """Search the memory by keywords (at least 3 letters per word works best).

    Returns per hit ID, title, type, first sentence and the current (effective) certainty. Then read only what
    you really need with read. Below 0.6, tell the user in plain words that you are not sure.
    """
    return memory().search(query, scope=scope, min_certainty=min_certainty, max_=max, also_archive=also_archive)


@mcp.tool(name="read")
@_safe
def read(id: str) -> dict:
    """Read one full note, with certainty, origin and the titles of linked notes."""
    return memory().read(id)


@mcp.tool(name="confirm")
@_safe
def confirm(id: str, source: str | None = None, explicit: bool = False) -> dict:
    """Strengthen an existing note.

    With a new, independent source (URL, document, S-ID) the certainty rises; the same source counts once.
    explicit=true if the user says themselves that it is right (certainty becomes at least 0.95).
    """
    return memory().confirm(id, source, explicit=explicit)


@mcp.tool(name="relate")
@_safe
def relate(from_id: str, kind: str, to_id: str) -> dict:
    """Create a relation between two notes.

    kind: belongs_to, about, supports, contradicts, follows_from, complements, replaces,
    decided_based_on or source. One direction is enough; the reverse is computed.
    contradicts puts both notes in conflict.
    """
    return memory().relate(from_id, kind, to_id)


@mcp.tool(name="conflicts")
@_safe
def conflicts() -> dict:
    """Show open contradictions as pairs (new versus old). Put them forward; never decide yourself."""
    return memory().conflicts()


@mcp.tool(name="resolve_conflict")
@_safe
def resolve_conflict(winner: str, loser: str, text: str | None = None) -> dict:
    """Carry out the user's choice in a conflict. Only call after the user has chosen; correcting something themselves is choosing.

    The winner is confirmed (certainty at least 0.95), the loser goes to the archive as superseded.
    Confirming counts for the whole winning note. Did the user name only part of it, or something else? Ask
    a follow-up with an open question, or pass `text` with only what they said themselves (without additions from you).
    """
    return memory().resolve_conflict(winner, loser, text)


@mcp.tool(name="forget")
@_safe
def forget(ids: list[str], reason: str) -> dict:
    """Put notes in the archive because the user says so themselves (for example "that was test content, can go").

    Only call after the user has said this; `reason` is what they said. Nothing is erased: the
    notes stay in git and come back on a new confirmation. If the result names `still_referenced_by`,
    put those notes to the user in an open question; do not delete them on your own authority.
    """
    return memory().forget(ids, reason)


@mcp.tool(name="journal")
@_safe
def journal(action: str = "read", text: str | None = None, date: str | None = None) -> dict:
    """Read (action=read) or add to (action=write) the journal of today or of a date (YYYY-MM-DD).

    Write short lines about what was discussed, learned or decided that day, with [[ID]] to notes.
    """
    return memory().journal(action, text, date)


@mcp.tool(name="search_conversations")
def search_conversations(query: str, max: int = 5) -> dict:
    """Search earlier conversations with Vör (words from the query). Returns fragments with session and time."""
    from . import conversations

    return conversations.search(query, max_=max)


@mcp.tool(name="search_skills")
def search_skills(query: str, max: int = 5) -> dict:
    """Search the skill library (also skills that are not loaded). Returns name, description and kind; no full text."""
    from . import settings, skills

    if scopes_from_environment() is not None:      # a restricted profile does not see the owner's skills
        return {"status": "ok", "skills": []}
    inst = settings.load(settings.default_path())
    return skills.search(inst, query, max_=max)


@mcp.tool(name="schedule_task")
def schedule_task(action: str, when: str | None = None, instruction: str | None = None, number: int | None = None,
                  kind: str = "reminder") -> dict:
    """Scheduled tasks for the owner. action: 'create', 'show' or 'stop'.

    create: `when` is 'YYYY-MM-DD HH:MM', 'daily HH:MM' or 'weekly mon HH:MM' (their timezone). `kind` is 'reminder'
    (default: `instruction` is the text the owner then receives) or 'run' (`instruction` is a task that is carried out
    at that time, read-only with search and web, and the answer goes to the owner; it never stores anything).
    Only create if the owner asks, and name the moment back afterwards.
    stop: give `number` from show.
    """
    from . import settings, tasks

    if scopes_from_environment() is not None:
        return {"status": "error", "error": "only the owner can schedule reminders"}
    try:
        inst = settings.load(settings.default_path())
        if action == "create":
            return {"status": "ok", "task": tasks.create(inst, instruction or "", when or "", kind=kind)}
        if action == "show":
            return {"status": "ok", "tasks": tasks.show(inst)}
        if action == "stop" and number is not None:
            return {"status": "ok", "stopped": tasks.stop(inst, number)}
        return {"status": "error", "error": "action: create, show or stop (with number)"}
    except tasks.TaskError as e:
        return {"status": "error", "error": str(e)}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
