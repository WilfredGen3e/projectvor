"""Fixed IDs per note type. Numbers are never reused and only issued here."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

PREFIXES = {
    "knowledge": "K",
    "preference": "V",
    "insight": "I",
    "decision": "B",
    "lesson": "L",
    "person": "P",
    "project": "J",
    "source": "S",
}

DIRS = {
    "knowledge": "knowledge",
    "preference": "preferences",
    "insight": "insights",
    "decision": "decisions",
    "lesson": "lessons",
    "person": "people",
    "project": "projects",
    "source": "sources",
    "journal": "journal",
}


def journal_id(day: date) -> str:
    return f"D-{day.isoformat()}"


class Counter:
    """Keeps the last issued number per prefix in .vor/counter.json.

    Must always be used within the write lock.
    """

    def __init__(self, file: Path):
        self.file = file

    def _read(self) -> dict[str, int]:
        if self.file.exists():
            return json.loads(self.file.read_text(encoding="utf-8"))
        return {}

    def new(self, type_: str) -> str:
        if type_ == "journal":
            raise ValueError("Journal IDs follow the date; use journal_id().")
        prefix = PREFIXES.get(type_)
        if prefix is None:
            raise ValueError(f"Unknown type: {type_}")
        stand = self._read()
        number = stand.get(prefix, 0) + 1
        stand[prefix] = number
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.file.with_suffix(".tmp")
        temporary.write_text(json.dumps(stand, indent=2, sort_keys=True), encoding="utf-8")
        temporary.replace(self.file)
        return f"{prefix}-{number:06d}"
