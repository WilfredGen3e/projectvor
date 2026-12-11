"""Zoeken in eerdere Claude Code-sessies (PRD §7, `search_conversations`).

Claude Code bewaart elke sessie als JSONL onder `~/.claude/projects/<werkmap>/`. We lezen alleen de gewone
tekst van gebruiker en assistent (geen tool-uitvoer, geen hooks, geen denkblokken) en zoeken daarin op
woorden. Het zijn kleine bestanden; een index is niet nodig.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

MAX_BESTANDEN = 400
FRAGMENT = 240


def sessiemap() -> Path | None:
    """Map met sessies: $VOR_SESSIES, anders die van de werkmap (uit $VOR_RUNTIME of de huidige map)."""
    if os.environ.get("VOR_SESSIES"):
        return Path(os.environ["VOR_SESSIES"])
    werk = Path(os.environ.get("VOR_RUNTIME") or os.getcwd()).resolve()
    kandidaat = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(werk))
    return kandidaat if kandidaat.is_dir() else None


def _tekst(bericht: dict) -> str:
    inhoud = bericht.get("content")
    if isinstance(inhoud, str):
        return inhoud
    if isinstance(inhoud, list):
        return "\n".join(b.get("text", "") for b in inhoud if isinstance(b, dict) and b.get("type") == "text")
    return ""


def berichten(pad: Path):
    """(rol, tijdstip, tekst) per gewoon bericht in één sessiebestand."""
    try:
        with pad.open(encoding="utf-8") as f:
            for regel in f:
                try:
                    d = json.loads(regel)
                except ValueError:
                    continue
                if d.get("type") not in ("user", "assistant") or not isinstance(d.get("message"), dict):
                    continue
                tekst = _tekst(d["message"]).strip()
                if tekst:
                    yield d["type"], d.get("timestamp", ""), tekst
    except OSError:
        return


def _woorden(tekst: str) -> list[str]:
    return [w for w in re.findall(r"\w+", tekst.lower()) if len(w) > 2]


def zoek(vraag: str, *, map_: Path | None = None, max_: int = 5) -> dict:
    map_ = map_ or sessiemap()
    termen = set(_woorden(vraag))
    if not termen:
        return {"status": "fout", "fout": "vraag is leeg"}
    if map_ is None or not map_.is_dir():
        return {"status": "ok", "resultaten": [], "uitleg": "geen sessies gevonden"}
    treffers = []
    bestanden = sorted(map_.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:MAX_BESTANDEN]
    for pad in bestanden:
        for rol, tijd, tekst in berichten(pad):
            if tekst.startswith(("<system-reminder>", "<command-", "[toets ·")):
                continue
            hits = termen & set(_woorden(tekst))
            if hits:
                treffers.append((len(hits), tijd, pad.stem, rol, tekst))
    treffers.sort(key=lambda t: (t[0], t[1]), reverse=True)
    uit = []
    for score, tijd, sessie, rol, tekst in treffers[: max(1, min(max_, 20))]:
        i = min((tekst.lower().find(t) for t in termen if t in tekst.lower()), default=0)
        begin = max(0, i - FRAGMENT // 3)
        uit.append({
            "sessie": sessie, "tijd": tijd, "rol": rol, "score": score,
            "fragment": ("…" if begin else "") + tekst[begin:begin + FRAGMENT].replace("\n", " "),
        })
    return {"status": "ok", "resultaten": uit}
