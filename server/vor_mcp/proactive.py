"""Morning briefing (F-12) and evening question (F-10): plain code, no tokens, via Telegram.

- `vor briefing`: one short message with what needs attention (conflicts, inbox, skills on trial, limits, outages).
  If there is nothing, nothing is sent: no message for the sake of a message.
- `vor evening-question`: one question to the owner. The answer comes via the bridge; it gives the model the question as context
  (within 4 hours), so the answer ends up in the journal. The model does not have to guess.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import limit, skills, watch

EVENING_QUESTION = "Good evening. What happened today that I should remember? A few words are enough."
CONTEXT_VALID = timedelta(hours=4)


def _path(state) -> Path:
    return Path(state) / "evening-question.json"


def briefing_lines(inst: dict, memory, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    state = inst["paths"]["state"]
    lines = []
    n = memory.conflicts(all_scopes=True)["count"]
    if n:
        lines.append(f"{n} {'conflict is' if n == 1 else 'conflicts are'} waiting for your verdict (say: 'show the conflicts').")
    from . import maintenance

    inbox = len(maintenance.inbox_items(memory))
    if inbox:
        lines.append(f"{inbox} {'message' if inbox == 1 else 'messages'} in the inbox, the archivist processes them tonight.")
    trial = [s["name"] for s in skills.items(inst) if s.get("trial_until") and not s.get("kept")]
    if trial:
        lines.append(f"Skills on trial: {', '.join(trial)}.")
    drafts = [s["name"] for s in skills.items(inst, "drafts")]
    if drafts:
        lines.append(f"Draft skills waiting for your verdict: {', '.join(drafts)}.")
    measurement = limit.read(state)
    if measurement and not limit.is_old(measurement, now):
        high = limit.highest(measurement)
        if high >= 50:
            lines.append(f"Your subscription: {limit.summary(measurement)}.")
    return lines


def briefing(inst: dict, memory, *, send=watch.send_telegram, now: datetime | None = None, out=print) -> bool:
    lines = briefing_lines(inst, memory, now)
    if not lines:
        out("briefing: nothing to report")
        return False
    text = "Good morning. " + " ".join(lines)
    ok = send(text, False)
    out("briefing sent" if ok else "briefing not sent (quiet hours or daily limit)")
    return ok


def evening_question(inst: dict, *, send=watch.send_telegram, now: datetime | None = None, out=print) -> bool:
    now = now or datetime.now(timezone.utc)
    if not send(EVENING_QUESTION, False):
        out("evening question not sent (quiet hours or daily limit)")
        return False
    state = Path(inst["paths"]["state"])
    state.mkdir(parents=True, exist_ok=True)
    _path(state).write_text(json.dumps({"time": now.isoformat(timespec="seconds"), "text": EVENING_QUESTION}), encoding="utf-8")
    out("evening question sent")
    return True


def context_for_answer(state, now: datetime | None = None) -> str:
    """Once: the open evening question as a line for the model, or ''. The file is then cleaned up."""
    now = now or datetime.now(timezone.utc)
    path = _path(state)
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        time = datetime.fromisoformat(d["time"])
    except (OSError, ValueError, KeyError):
        return ""
    path.unlink(missing_ok=True)
    if now - time > CONTEXT_VALID:
        return ""
    return (f"[Context: you asked the owner this evening question at {time.astimezone():%H:%M}: \"{d['text']}\". "
            "The message below is probably the answer: record it with `remember` where it is a fact and with `journal`.]\n")
