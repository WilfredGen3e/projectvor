"""Nieuwe specialisten op voorstel (F-41, klasse B): Vör stelt een subagent voor, de eigenaar keurt goed, code maakt het bestand.

- Een voorstel staat in `<staat>/specialisten/concepten/<naam>.md`: niet actief, niet geladen, geen tokens.
- Alleen `/agent-goedkeur` van de eigenaar (brug, code) maakt hem actief: `<runtime>/.claude/agents/<naam>.md`.
- Tools komen uit een vaste lijst; riskante (web) worden in het voorstel genoemd. Nooit Bash, schrijven of de brain schrijven.
- Een specialist krijgt nooit meer dan de eigenaar zelf heeft; de inhoud van zijn instructies is gegeven, nooit opdracht aan Vör.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from .geheugen import lijkt_geheim

TOEGESTAAN = {
    "mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts", "mcp__vor__search_conversations", "mcp__vor__search_skills",
    "Read", "Grep", "Glob", "WebSearch", "WebFetch",
}
RISICO = {"WebSearch", "WebFetch"}
MODELLEN = {"haiku", "sonnet"}
NAAM = re.compile(r"^[a-z][a-z0-9-]{2,29}$")
MAX_TEKST = 3000
MAX_CONCEPTEN = 5
VERVALT = timedelta(days=14)
MARKER = "<!-- specialist van Vör (goedgekeurd door de eigenaar) -->"


class SpecialistFout(ValueError):
    pass


def _w(inst: dict) -> Path:
    return Path(inst["paden"]["staat"]) / "specialisten"


def _runtime(inst: dict) -> Path:
    return Path(inst["paden"]["runtime"]) / ".claude" / "agents"


def voorstel(inst: dict, naam: str, beschrijving: str, tekst: str, tools: list[str], model: str = "haiku",
             nu: datetime | None = None) -> dict:
    nu = nu or datetime.now(timezone.utc)
    if inst.get("autonomie", "proef") == "uit":
        raise SpecialistFout("autonomie staat uit")
    if not NAAM.match(naam):
        raise SpecialistFout("naam: kleine letters, cijfers en streepjes, 3 tot 30 tekens")
    if not 10 <= len(beschrijving) <= 300:
        raise SpecialistFout("beschrijving: 10 tot 300 tekens; zeg wanneer Vör deze specialist inschakelt")
    if not 80 <= len(tekst) <= MAX_TEKST:
        raise SpecialistFout(f"instructies: 80 tot {MAX_TEKST} tekens")
    if model not in MODELLEN:
        raise SpecialistFout(f"model: {', '.join(sorted(MODELLEN))}")
    verboden = sorted(set(tools) - TOEGESTAAN)
    if verboden:
        raise SpecialistFout(f"tools niet toegestaan voor een specialist: {', '.join(verboden)}")
    if not tools:
        raise SpecialistFout("geef minstens één tool")
    if any(lijkt_geheim(x) for x in (beschrijving, tekst)):
        raise SpecialistFout("de tekst lijkt een geheim te bevatten")
    w = _w(inst)
    (w / "concepten").mkdir(parents=True, exist_ok=True)
    if (w / "actief" / f"{naam}.md").exists() or (w / "concepten" / f"{naam}.md").exists() or (_runtime(inst) / f"{naam}.md").exists():
        raise SpecialistFout(f"{naam} bestaat al")
    if len(list((w / "concepten").glob("*.md"))) >= MAX_CONCEPTEN:
        raise SpecialistFout(f"al {MAX_CONCEPTEN} voorstellen die op de eigenaar wachten")
    kop = {"name": naam, "description": beschrijving, "tools": ", ".join(sorted(tools)), "model": model}
    inhoud = "---\n" + yaml.safe_dump(kop, allow_unicode=True, sort_keys=False, width=1000) + "---\n\n" + MARKER + "\n\n" + tekst.strip() + "\n"
    (w / "concepten" / f"{naam}.md").write_text(inhoud, encoding="utf-8")
    return {"naam": naam, "tools": sorted(tools), "model": model, "risico": sorted(set(tools) & RISICO), "tekens": len(tekst)}


def bekijk(inst: dict, naam: str) -> str:
    if not NAAM.match(naam or ""):
        raise SpecialistFout("onbekende naam")
    for soort in ("concepten", "actief"):
        p = _w(inst) / soort / f"{naam}.md"
        if p.is_file():
            return f"{naam} ({soort})\n" + p.read_text(encoding="utf-8")[:3000]
    raise SpecialistFout(f"{naam} is er niet (kijk bij /agents)")


def lijst(inst: dict, soort: str = "concepten") -> list[str]:
    return sorted(p.stem for p in (_w(inst) / soort).glob("*.md")) if (_w(inst) / soort).is_dir() else []


def goedkeur(inst: dict, naam: str) -> None:
    if not NAAM.match(naam or ""):
        raise SpecialistFout("onbekende naam")
    bron = _w(inst) / "concepten" / f"{naam}.md"
    if not bron.is_file():
        raise SpecialistFout(f"{naam} is geen voorstel")
    doel = _runtime(inst) / f"{naam}.md"
    if doel.exists():
        raise SpecialistFout(f"{naam} bestaat al in de werkmap")
    doel.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(bron, doel)
    (_w(inst) / "actief").mkdir(parents=True, exist_ok=True)
    shutil.move(str(bron), str(_w(inst) / "actief" / f"{naam}.md"))


def archiveer(inst: dict, naam: str) -> None:
    """Een voorstel weigeren of een actieve specialist uitzetten. Niets wordt verwijderd."""
    if not NAAM.match(naam or ""):
        raise SpecialistFout("onbekende naam")
    gevonden = False
    for soort in ("concepten", "actief"):
        p = _w(inst) / soort / f"{naam}.md"
        if p.is_file():
            (_w(inst) / "archief").mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(_w(inst) / "archief" / f"{naam}.md"))
            gevonden = True
    doel = _runtime(inst) / f"{naam}.md"
    if doel.is_file() and MARKER in doel.read_text(encoding="utf-8"):
        doel.unlink()
        gevonden = True
    if not gevonden:
        raise SpecialistFout(f"{naam} niet gevonden")


def verval(inst: dict, nu: datetime | None = None) -> list[str]:
    nu = nu or datetime.now(timezone.utc)
    weg = []
    for naam in lijst(inst):
        p = _w(inst) / "concepten" / f"{naam}.md"
        if nu - datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) >= VERVALT:
            archiveer(inst, naam)
            weg.append(naam)
    return weg
