"""Eén notitie: YAML-frontmatter plus markdowntekst (geheugenspec §5)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from . import SCHEMA_VERSIE

# Volgorde van de velden in de frontmatter, zodat diffs in git rustig blijven.
VELDVOLGORDE = [
    "id", "schema_versie", "type", "titel", "kader", "onderwerpen", "synoniemen",
    "zekerheid", "bevestigingen", "tegenbewijs", "herkomst", "status",
    "aangemaakt", "laatst_bevestigd", "laatst_gebruikt", "bronnen", "relaties", "vervangen_door",
]

# Velden die alleen vor-mcp schrijft (spec §5). Claude levert de rest aan via de tools.
SERVERVELDEN = {
    "id", "schema_versie", "zekerheid", "bevestigingen", "tegenbewijs", "status",
    "aangemaakt", "laatst_bevestigd", "laatst_gebruikt", "bronnen", "vervangen_door",
}

STATUSSEN = {"actief", "conflict", "tegenbewijs", "vervangen", "samengevoegd", "gearchiveerd"}

# Typen zonder zekerheidsvelden.
ZONDER_ZEKERHEID = {"persoon", "project", "bron", "dagboek"}

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)


class NotitieFout(ValueError):
    pass


def slug(titel: str, max_lengte: int = 50) -> str:
    tekst = unicodedata.normalize("NFKD", titel).encode("ascii", "ignore").decode()
    tekst = re.sub(r"[^a-zA-Z0-9]+", "-", tekst).strip("-").lower()
    return (tekst[:max_lengte].rstrip("-")) or "notitie"


def _datum(waarde) -> date | None:
    if waarde is None or isinstance(waarde, date):
        return waarde
    return date.fromisoformat(str(waarde))


@dataclass
class Notitie:
    id: str
    type: str
    titel: str
    tekst: str = ""
    kader: str | None = None
    onderwerpen: list[str] = field(default_factory=list)
    synoniemen: list[str] = field(default_factory=list)
    zekerheid: float | None = None
    bevestigingen: int = 0
    tegenbewijs: int = 0
    herkomst: str | None = None
    status: str = "actief"
    aangemaakt: date | None = None
    laatst_bevestigd: date | None = None
    laatst_gebruikt: date | None = None
    bronnen: list[str] = field(default_factory=list)
    relaties: list[dict] = field(default_factory=list)
    vervangen_door: str | None = None
    pad: Path | None = None

    # ------------------------------------------------------------ lezen en schrijven

    @classmethod
    def lees(cls, pad: Path) -> "Notitie":
        inhoud = pad.read_text(encoding="utf-8")
        m = _FRONTMATTER.match(inhoud)
        if not m:
            raise NotitieFout(f"{pad.name}: geen frontmatter")
        try:
            kop = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError as e:
            raise NotitieFout(f"{pad.name}: frontmatter is geen geldige YAML: {e}") from e
        if not isinstance(kop, dict) or not kop.get("id") or not kop.get("type"):
            raise NotitieFout(f"{pad.name}: id of type ontbreekt")
        return cls(
            id=str(kop["id"]),
            type=str(kop["type"]),
            titel=str(kop.get("titel") or ""),
            tekst=m.group(2).strip("\n"),
            kader=kop.get("kader"),
            onderwerpen=list(kop.get("onderwerpen") or []),
            synoniemen=list(kop.get("synoniemen") or []),
            zekerheid=None if kop.get("zekerheid") is None else float(kop["zekerheid"]),
            bevestigingen=int(kop.get("bevestigingen") or 0),
            tegenbewijs=int(kop.get("tegenbewijs") or 0),
            herkomst=kop.get("herkomst"),
            status=str(kop.get("status") or "actief"),
            aangemaakt=_datum(kop.get("aangemaakt")),
            laatst_bevestigd=_datum(kop.get("laatst_bevestigd")),
            laatst_gebruikt=_datum(kop.get("laatst_gebruikt")),
            bronnen=[str(b) for b in kop.get("bronnen") or []],
            relaties=[dict(r) for r in kop.get("relaties") or []],
            vervangen_door=kop.get("vervangen_door"),
            pad=pad,
        )

    def kop(self) -> dict:
        waarden = {
            "id": self.id,
            "schema_versie": SCHEMA_VERSIE,
            "type": self.type,
            "titel": self.titel,
            "kader": self.kader,
            "onderwerpen": self.onderwerpen,
            "synoniemen": self.synoniemen,
            "zekerheid": self.zekerheid,
            "bevestigingen": self.bevestigingen,
            "tegenbewijs": self.tegenbewijs,
            "herkomst": self.herkomst,
            "status": self.status,
            "aangemaakt": self.aangemaakt,
            "laatst_bevestigd": self.laatst_bevestigd,
            "laatst_gebruikt": self.laatst_gebruikt,
            "bronnen": self.bronnen,
            "relaties": self.relaties,
            "vervangen_door": self.vervangen_door,
        }
        if self.type in ZONDER_ZEKERHEID:
            for veld in ("zekerheid", "bevestigingen", "tegenbewijs", "herkomst", "laatst_bevestigd"):
                waarden.pop(veld)
        # Lege optionele velden weglaten; de kern altijd tonen.
        altijd = {"id", "schema_versie", "type", "titel", "status", "aangemaakt"}
        if self.type not in ZONDER_ZEKERHEID:
            altijd |= {"zekerheid", "bevestigingen", "herkomst"}
        return {
            k: waarden[k] for k in VELDVOLGORDE
            if k in waarden and (k in altijd or waarden[k] not in (None, [], 0))
        }

    def naar_tekst(self) -> str:
        kop = yaml.safe_dump(self.kop(), allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)
        return f"---\n{kop}---\n{self.tekst.strip()}\n"

    def schrijf(self, pad: Path) -> None:
        pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = pad.with_name(pad.name + ".tmp")
        tijdelijk.write_text(self.naar_tekst(), encoding="utf-8")
        tijdelijk.replace(pad)
        self.pad = pad

    def bestandsnaam(self) -> str:
        if self.type == "dagboek":
            return f"{self.id}.md"
        return f"{self.id}-{slug(self.titel)}.md"

    @property
    def eerste_zin(self) -> str:
        platte = " ".join(self.tekst.split())
        m = re.match(r"(.+?[.!?])(\s|$)", platte)
        zin = m.group(1) if m else platte
        return zin[:200]
