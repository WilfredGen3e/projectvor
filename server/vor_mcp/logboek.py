"""Logboek: één JSONL-regel per actie, één bestand per maand (spec §11). Is bron van waarheid."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def nu() -> datetime:
    return datetime.now().astimezone()


def schrijf(brain: Path, actie: str, *, tijd: datetime | None = None, **velden) -> dict:
    tijd = tijd or nu()
    regel = {"t": tijd.isoformat(timespec="seconds"), "actie": actie}
    regel.update({k: v for k, v in velden.items() if v is not None})
    logmap = brain / ".vor" / "log"
    logmap.mkdir(parents=True, exist_ok=True)
    with open(logmap / f"{tijd:%Y-%m}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(regel, ensure_ascii=False) + "\n")
    return regel


def lees(brain: Path, maand: str | None = None) -> list[dict]:
    logmap = brain / ".vor" / "log"
    bestanden = [logmap / f"{maand}.jsonl"] if maand else sorted(logmap.glob("*.jsonl"))
    uit: list[dict] = []
    for b in bestanden:
        if b.exists():
            uit += [json.loads(r) for r in b.read_text(encoding="utf-8").splitlines() if r.strip()]
    return uit
