"""Vaste ID's per notitietype. Nummers worden nooit hergebruikt en alleen hier uitgegeven."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

VOORVOEGSELS = {
    "kennis": "K",
    "voorkeur": "V",
    "inzicht": "I",
    "beslissing": "B",
    "les": "L",
    "persoon": "P",
    "project": "J",
    "bron": "S",
}

MAPPEN = {
    "kennis": "kennis",
    "voorkeur": "voorkeuren",
    "inzicht": "inzichten",
    "beslissing": "beslissingen",
    "les": "lessen",
    "persoon": "mensen",
    "project": "projecten",
    "bron": "bronnen",
    "dagboek": "dagboek",
}


def dagboek_id(dag: date) -> str:
    return f"D-{dag.isoformat()}"


class Teller:
    """Houdt per voorvoegsel het laatst uitgegeven nummer bij in .vor/teller.json.

    Moet altijd binnen het schrijfslot worden gebruikt.
    """

    def __init__(self, bestand: Path):
        self.bestand = bestand

    def _lees(self) -> dict[str, int]:
        if self.bestand.exists():
            return json.loads(self.bestand.read_text(encoding="utf-8"))
        return {}

    def nieuw(self, type_: str) -> str:
        if type_ == "dagboek":
            raise ValueError("Dagboek-ID's volgen de datum; gebruik dagboek_id().")
        voorvoegsel = VOORVOEGSELS.get(type_)
        if voorvoegsel is None:
            raise ValueError(f"Onbekend type: {type_}")
        stand = self._lees()
        nummer = stand.get(voorvoegsel, 0) + 1
        stand[voorvoegsel] = nummer
        self.bestand.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = self.bestand.with_suffix(".tmp")
        tijdelijk.write_text(json.dumps(stand, indent=2, sort_keys=True), encoding="utf-8")
        tijdelijk.replace(self.bestand)
        return f"{voorvoegsel}-{nummer:06d}"
