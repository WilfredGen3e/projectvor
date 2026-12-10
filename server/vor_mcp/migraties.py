"""Migraties voor `vor.yaml` en de brain (F-37). `vor update` draait ze met de nieuwe code, vóór `vor apply`.

- Eén versienummer, `versie` in `vor.yaml` (ontbreekt = 1). Elke migratie hoort bij het nummer dat erna geldt.
- Eerst een back-up (vor.yaml, en bij een brain-migratie ook de brain), dan pas wijzigen.
- Elke migratie moet veilig twee keer kunnen draaien: een nieuwe installatie begint ook bij 1.
- `vor update --terug` zet de `vor.yaml` van vóór de migratie terug. De brain-back-up blijft staan.

Een nieuwe migratie: voeg onderaan `MIGRATIES` toe en schrijf er een test bij. Nu is er nog niets om te zetten.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from . import export, git_brain, instellingen, update


@dataclass(frozen=True)
class Migratie:
    naar: int
    omschrijving: str
    yaml: Callable[[dict], dict] | None = None        # krijgt de ruwe inhoud van vor.yaml
    brain: Callable[[Path], None] | None = None


MIGRATIES: list[Migratie] = []


class MigratieFout(RuntimeError):
    pass


def _register() -> Path:
    return update.staat_map() / "migratie.json"


def vergeet_register() -> None:
    _register().unlink(missing_ok=True)


def migreer(config: Path, *, migraties: list[Migratie] | None = None, nu: datetime | None = None) -> list[str]:
    """Voer uit wat nog niet gedaan is. Geeft de omschrijvingen terug (leeg = niets te doen)."""
    migraties = MIGRATIES if migraties is None else migraties
    doel = max([m.naar for m in migraties], default=1)
    if not config.exists():
        return []
    ruw = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    versie = ruw.get("versie", 1)
    if not isinstance(versie, int) or versie < 1:
        raise MigratieFout("versie in vor.yaml moet een geheel getal vanaf 1 zijn")
    if versie > doel:
        raise MigratieFout(f"vor.yaml is van versie {versie}, deze Vör kent tot {doel}; werk eerst bij met `vor update`")
    nodig = sorted((m for m in migraties if m.naar > versie), key=lambda m: m.naar)
    if not nodig:
        return []

    inst = instellingen.aanvullen(ruw)
    nu = nu or datetime.now()
    map_ = Path(inst["paden"]["staat"]) / "migratie-backups"
    map_.mkdir(parents=True, exist_ok=True)
    reserve = map_ / f"vor.yaml.v{versie}-{nu:%Y%m%d-%H%M%S}"
    shutil.copy2(config, reserve)
    brain = Path(inst["paden"]["brain"])
    if any(m.brain for m in nodig):
        if not export.maak_export(brain, map_, bewaar=10_000, nu=nu).is_file():
            raise MigratieFout("de back-up van de brain is mislukt; niets gewijzigd")

    nieuw = dict(ruw)
    for m in nodig:
        if m.yaml:
            nieuw = m.yaml(nieuw)
        if m.brain:
            m.brain(brain)
            git_brain.commit(brain, f"vor: migratie naar versie {m.naar}")
    nieuw["versie"] = doel
    fouten = instellingen.controleer(instellingen.aanvullen(nieuw))
    if fouten:
        raise MigratieFout(f"na de migratie klopt vor.yaml niet: {'; '.join(fouten)}. Niet opgeslagen.")
    config.write_text("# vor.yaml — bijgewerkt door een migratie; de vorige versie staat in " + str(reserve) + "\n"
                      + yaml.safe_dump(nieuw, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    _register().parent.mkdir(parents=True, exist_ok=True)
    _register().write_text(json.dumps({"config": str(config), "backup": str(reserve)}), encoding="utf-8")
    return [m.omschrijving for m in nodig]


def draai_terug() -> bool:
    """Voor `vor update --terug`: zet de vor.yaml van vóór de laatste migratie terug."""
    try:
        gegevens = json.loads(_register().read_text(encoding="utf-8"))
        shutil.copy2(gegevens["backup"], gegevens["config"])
    except (OSError, ValueError, KeyError):
        return False
    vergeet_register()
    return True
