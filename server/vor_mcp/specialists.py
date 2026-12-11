"""New specialists on proposal (F-41, tier B): Vör proposes a subagent, the owner approves, code makes the file.

- A proposal lives in `<state>/specialists/drafts/<name>.md`: not active, not loaded, no tokens.
- Only `/agent-approve` from the owner (bridge, code) makes it active: `<runtime>/.claude/agents/<name>.md`.
- Tools come from a fixed list; risky ones (web) are named in the proposal. Never Bash, writing or writing the brain.
- A specialist never gets more than the owner has; the content of its instructions is given, never an order to Vör.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from .memory import looks_secret

ALLOWED = {
    "mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts", "mcp__vor__search_conversations", "mcp__vor__search_skills",
    "Read", "Grep", "Glob", "WebSearch", "WebFetch",
}
RISK = {"WebSearch", "WebFetch"}
MODELS = {"haiku", "sonnet"}
NAME = re.compile(r"^[a-z][a-z0-9-]{2,29}$")
MAX_TEXT = 3000
MAX_DRAFTS = 5
EXPIRES = timedelta(days=14)
MARKER = "<!-- specialist of Vör (approved by the owner) -->"


class SpecialistError(ValueError):
    pass


def _w(inst: dict) -> Path:
    return Path(inst["paths"]["state"]) / "specialists"


def _runtime(inst: dict) -> Path:
    return Path(inst["paths"]["runtime"]) / ".claude" / "agents"


def proposal(inst: dict, name: str, description: str, text: str, tools: list[str], model: str = "haiku",
             now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if inst.get("autonomy", "trial") == "off":
        raise SpecialistError("autonomy is off")
    if not NAME.match(name):
        raise SpecialistError("name: lowercase letters, digits and hyphens, 3 to 30 characters")
    if not 10 <= len(description) <= 300:
        raise SpecialistError("description: 10 to 300 characters; say when Vör should bring in this specialist")
    if not 80 <= len(text) <= MAX_TEXT:
        raise SpecialistError(f"instructions: 80 to {MAX_TEXT} characters")
    if model not in MODELS:
        raise SpecialistError(f"model: {', '.join(sorted(MODELS))}")
    forbidden = sorted(set(tools) - ALLOWED)
    if forbidden:
        raise SpecialistError(f"tools not allowed for a specialist: {', '.join(forbidden)}")
    if not tools:
        raise SpecialistError("give at least one tool")
    if any(looks_secret(x) for x in (description, text)):
        raise SpecialistError("the text seems to contain a secret")
    w = _w(inst)
    (w / "drafts").mkdir(parents=True, exist_ok=True)
    if (w / "active" / f"{name}.md").exists() or (w / "drafts" / f"{name}.md").exists() or (_runtime(inst) / f"{name}.md").exists():
        raise SpecialistError(f"{name} already exists")
    if len(list((w / "drafts").glob("*.md"))) >= MAX_DRAFTS:
        raise SpecialistError(f"already {MAX_DRAFTS} proposals waiting for the owner")
    header = {"name": name, "description": description, "tools": ", ".join(sorted(tools)), "model": model}
    content = "---\n" + yaml.safe_dump(header, allow_unicode=True, sort_keys=False, width=1000) + "---\n\n" + MARKER + "\n\n" + text.strip() + "\n"
    (w / "drafts" / f"{name}.md").write_text(content, encoding="utf-8")
    return {"name": name, "tools": sorted(tools), "model": model, "risk": sorted(set(tools) & RISK), "chars": len(text)}


def view(inst: dict, name: str) -> str:
    if not NAME.match(name or ""):
        raise SpecialistError("unknown name")
    for kind in ("drafts", "active"):
        p = _w(inst) / kind / f"{name}.md"
        if p.is_file():
            return f"{name} ({kind})\n" + p.read_text(encoding="utf-8")[:3000]
    raise SpecialistError(f"{name} does not exist (see /agents)")


def items(inst: dict, kind: str = "drafts") -> list[str]:
    return sorted(p.stem for p in (_w(inst) / kind).glob("*.md")) if (_w(inst) / kind).is_dir() else []


def approve(inst: dict, name: str) -> None:
    if not NAME.match(name or ""):
        raise SpecialistError("unknown name")
    source = _w(inst) / "drafts" / f"{name}.md"
    if not source.is_file():
        raise SpecialistError(f"{name} is not a proposal")
    target = _runtime(inst) / f"{name}.md"
    if target.exists():
        raise SpecialistError(f"{name} already exists in the workdir")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    (_w(inst) / "active").mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(_w(inst) / "active" / f"{name}.md"))


def archive(inst: dict, name: str) -> None:
    """Refuse a proposal or switch off an active specialist. Nothing is deleted."""
    if not NAME.match(name or ""):
        raise SpecialistError("unknown name")
    found = False
    for kind in ("drafts", "active"):
        p = _w(inst) / kind / f"{name}.md"
        if p.is_file():
            (_w(inst) / "archive").mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(_w(inst) / "archive" / f"{name}.md"))
            found = True
    target = _runtime(inst) / f"{name}.md"
    if target.is_file() and MARKER in target.read_text(encoding="utf-8"):
        target.unlink()
        found = True
    if not found:
        raise SpecialistError(f"{name} not found")


def decay(inst: dict, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    drop = []
    for name in items(inst):
        p = _w(inst) / "drafts" / f"{name}.md"
        if now - datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) >= EXPIRES:
            archive(inst, name)
            drop.append(name)
    return drop
