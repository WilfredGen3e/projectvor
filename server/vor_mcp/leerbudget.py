"""Het leerbudget (F-46): hoeveel procentpunten van de zevendaagse limiet het leren deze week mag kosten.

Gewone code, geen tokens. Voor en na een achtergrondtaak leest `start`/`stop` de meter (limiet.py); het verschil gaat in het
boek `<staat>/leerbudget.jsonl`. De meter is account-breed: gebruikt de eigenaar tijdens de taak zelf Claude, dan telt dat
mee. Dat is bewust te voorzichtig, niet te ruim.

- soort `leren`: telt tegen het budget (`budget.leren_per_week`, standaard 5 punten per rollend etmaal×7).
- soort `onderhoud` (de archivaris): staat in het boek voor inzicht, telt niet tegen het leerbudget.
- Een onbekende meting (geen of oude meter) boekt `punten: null`; die telt voor 0, zodat een kapotte meter het leren niet
  eeuwig blokkeert. De waakhond meldt een kapotte meter al.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import limiet

VENSTER = timedelta(days=7)
SOORTEN = ("leren", "onderhoud")


def _boek(staat) -> Path:
    return Path(staat) / "leerbudget.jsonl"


def _lopend(staat) -> Path:
    return Path(staat) / "leerbudget-lopend.json"


def _zeven_dagen(meting: dict | None, nu: datetime) -> dict | None:
    if meting is None or limiet.is_oud(meting, nu):
        return None
    return meting["vensters"].get("seven_day")


def start(staat, taak: str, soort: str = "leren", nu: datetime | None = None) -> None:
    """Onthoud de stand van de meter voor een taak."""
    if soort not in SOORTEN:
        raise ValueError(f"soort moet {SOORTEN} zijn")
    nu = nu or datetime.now(timezone.utc)
    v = _zeven_dagen(limiet.lees(staat), nu)
    Path(staat).mkdir(parents=True, exist_ok=True)
    _lopend(staat).write_text(json.dumps({
        "taak": taak, "soort": soort, "start": nu.isoformat(timespec="seconds"),
        "procent": None if v is None else v["procent"], "reset": None if v is None else v["reset"]}), encoding="utf-8")


def stop(staat, nu: datetime | None = None) -> dict | None:
    """Boek het verschil sinds `start`. Geeft de boeking terug, of None als er niets liep."""
    nu = nu or datetime.now(timezone.utc)
    try:
        begin = json.loads(_lopend(staat).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    na = _zeven_dagen(limiet.lees(staat), nu)
    punten: float | None
    if begin["procent"] is None or na is None:
        punten = None
    elif na["reset"] != begin["reset"]:
        punten = na["procent"]               # het venster is tussendoor gereset: alles sinds de reset
    else:
        punten = max(0.0, round(na["procent"] - begin["procent"], 2))
    regel = {"tijd": nu.isoformat(timespec="seconds"), "taak": begin["taak"], "soort": begin["soort"], "punten": punten}
    with _boek(staat).open("a", encoding="utf-8") as f:
        f.write(json.dumps(regel, ensure_ascii=False) + "\n")
    _lopend(staat).unlink(missing_ok=True)
    return regel


def regels(staat, nu: datetime | None = None) -> list[dict]:
    nu = nu or datetime.now(timezone.utc)
    uit = []
    try:
        tekst = _boek(staat).read_text(encoding="utf-8")
    except OSError:
        return []
    for lijn in tekst.splitlines():
        try:
            r = json.loads(lijn)
            if nu - datetime.fromisoformat(r["tijd"]) <= VENSTER:
                uit.append(r)
        except (ValueError, KeyError, TypeError):
            continue
    return uit


def verbruikt(staat, nu: datetime | None = None, soort: str = "leren") -> float:
    return round(sum(r["punten"] or 0.0 for r in regels(staat, nu) if r.get("soort") == soort), 2)


def mag_leren(inst: dict, nu: datetime | None = None) -> tuple[bool, str]:
    """Is er nog leerbudget deze week? (Het algemene budget van N-12 controleert `waak.mag_achtergrond`.)"""
    staat = inst["paden"]["staat"]
    cap = float(inst["budget"]["leren_per_week"])
    nu = nu or datetime.now(timezone.utc)
    gebruikt = verbruikt(staat, nu)
    if gebruikt >= cap:
        return False, f"leerbudget op: {gebruikt:g} van {cap:g} punten in de laatste 7 dagen"
    return True, f"leerbudget: {gebruikt:g} van {cap:g} punten gebruikt"


def overzicht(inst: dict, nu: datetime | None = None) -> str:
    nu = nu or datetime.now(timezone.utc)
    staat = inst["paden"]["staat"]
    _, regel = mag_leren(inst, nu)
    rest = [f"  {r['tijd'][:16]}  {r['soort']:<9} {r['taak']:<22} " + ("onbekend" if r["punten"] is None else f"{r['punten']:g} punten")
            for r in regels(staat, nu)]
    onderhoud = verbruikt(staat, nu, "onderhoud")
    return "\n".join([regel, f"onderhoud (archivaris): {onderhoud:g} punten in de laatste 7 dagen", *rest])
