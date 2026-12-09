"""Configuratie: pad naar de brain-repo en de instellingen uit .vor/config.yaml."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

STANDAARD = {
    "startwaarden": {
        "gebruiker_expliciet": 0.90,
        "gebruiker_terloops": 0.50,
        "extern": 0.40,
        "afgeleid": 0.30,
    },
    "versterkingsfactor": 0.3,
    "expliciet_minimum": 0.95,
    # Halveringstijd in dagen; None = geen verval.
    "halveringstijden": {
        "kennis": 365,
        "voorkeur": 540,
        "les": 240,
        "inzicht": 120,
        "beslissing": None,
        "persoon": None,
        "project": None,
        "bron": None,
        "dagboek": None,
    },
    "archief": {"drempel": 0.20, "dagen_onbruik": 180},
    # Tegenspraak tegen sterke kennis eerst als tegenbewijs tellen (spec §8, Kuhn).
    "sterk_drempel": 0.80,
    "tegenbewijs_drempel": 2,
    # Vanaf deze gelijkenis (trigram-Jaccard, 0-1) vraagt onthoud eerst om een oordeel.
    "gelijkenis_drempel": 0.30,
    # Vanaf deze gelijkenis legt de slaapfase twee notities als mogelijk dubbel voor.
    "dubbel_drempel": 0.60,
    "relatiesoorten": [
        "hoort_bij", "over", "ondersteunt", "weerspreekt", "volgt_uit", "vult_aan",
        "vervangt", "besloten_op_basis_van", "bron",
    ],
    # Maximale grootte van INDEX.md in bytes (startcontext klein houden, spec §10).
    "index_max_bytes": 6000,
    "kaders": ["gezin", "homelab", "huis_sport_hobby"],
    "onderwerpen": [],
}


@dataclass
class Config:
    brain: Path
    instellingen: dict = field(default_factory=lambda: dict(STANDAARD))

    @property
    def vor_map(self) -> Path:
        return self.brain / ".vor"


def laad(brain: str | Path | None = None) -> Config:
    """Laad de configuratie. Het brain-pad komt uit het argument of VOR_BRAIN."""
    pad = Path(brain or os.environ.get("VOR_BRAIN", "/srv/vor-brain"))
    instellingen = {k: (dict(v) if isinstance(v, dict) else v) for k, v in STANDAARD.items()}
    # Eerst de geheugeninstellingen, dan wat `vor apply` uit vor.yaml afleidt (kaders, proactief).
    for naam in ("config.yaml", "gegenereerd.yaml"):
        bestand = pad / ".vor" / naam
        if not bestand.exists():
            continue
        eigen = yaml.safe_load(bestand.read_text(encoding="utf-8")) or {}
        for sleutel, waarde in eigen.items():
            if isinstance(waarde, dict) and isinstance(instellingen.get(sleutel), dict):
                instellingen[sleutel].update(waarde)
            else:
                instellingen[sleutel] = waarde
    return Config(brain=pad, instellingen=instellingen)
