"""Eigen geplande herinneringen (`schedule_task`, PRD §7): vastleggen door Vör, afleveren door gewone code.

- Een taak is een herinnering: een korte tekst die op een tijdstip in Telegram komt. Afleveren kost geen tokens; er draait
  geen model en er wordt niets uitgevoerd.
- Tijdstip: `JJJJ-MM-DD UU:MM` (eenmalig), `dagelijks UU:MM` of `wekelijks <ma..zo> UU:MM`, in de tijdzone van `vor.yaml`.
- De waakhond levert af (elke paar minuten). Een herinnering gaat door stilte en daglimiet heen: de eigenaar vroeg om dit
  tijdstip. Lukt versturen niet, dan probeert de volgende ronde het opnieuw.
- Grenzen: hoogstens 20 actieve taken, tekst tot 300 tekens, geen geheimen, niet meer dan een jaar vooruit.
"""

from __future__ import annotations

import fcntl
import json
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .geheugen import lijkt_geheim

MAX_ACTIEF = 20
MAX_TEKST = 300
DAGEN = ["ma", "di", "wo", "do", "vr", "za", "zo"]
_EENMALIG = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})$")
_DAGELIJKS = re.compile(r"^dagelijks (\d{2}:\d{2})$")
_WEKELIJKS = re.compile(r"^wekelijks (ma|di|wo|do|vr|za|zo) (\d{2}:\d{2})$")


class TaakFout(ValueError):
    pass


def _tz(inst: dict) -> ZoneInfo:
    return ZoneInfo(inst.get("tijdzone", "Europe/Amsterdam"))


def _pad(inst: dict) -> Path:
    return Path(inst["paden"]["staat"]) / "jobs.json"


@contextmanager
def _slot(inst: dict):
    """De MCP-server en de waakhond schrijven allebei; één tegelijk."""
    _pad(inst).parent.mkdir(parents=True, exist_ok=True)
    with open(_pad(inst).with_suffix(".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _lees(inst: dict) -> list[dict]:
    try:
        data = json.loads(_pad(inst).read_text(encoding="utf-8"))
        return [t for t in data if isinstance(t, dict) and "id" in t]
    except (OSError, ValueError):
        return []


def _schrijf(inst: dict, taken: list[dict]) -> None:
    tmp = _pad(inst).with_suffix(".tmp")
    tmp.write_text(json.dumps(taken, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_pad(inst))


def _op(datum, tijd: str, tz: ZoneInfo) -> datetime:
    u, m = (int(x) for x in tijd.split(":"))
    if not (0 <= u < 24 and 0 <= m < 60):
        raise TaakFout("tijd: gebruik UU:MM")
    return datetime(datum.year, datum.month, datum.day, u, m, tzinfo=tz)


def volgende(wanneer: str, na: datetime, tz: ZoneInfo) -> datetime | None:
    """Het eerstvolgende moment van `wanneer` ná `na`; None als een eenmalig moment voorbij is. Fouten zijn TaakFout."""
    wanneer = wanneer.strip().lower()
    lokaal = na.astimezone(tz)
    if m := _EENMALIG.match(wanneer.upper().replace("T", " ") if "T" in wanneer.upper() else wanneer):
        try:
            datum = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError as e:
            raise TaakFout("datum bestaat niet") from e
        moment = _op(datum, m.group(2), tz)
        return moment if moment > na else None
    if m := _DAGELIJKS.match(wanneer):
        moment = _op(lokaal.date(), m.group(1), tz)
        return moment if moment > na else _op(lokaal.date() + timedelta(days=1), m.group(1), tz)
    if m := _WEKELIJKS.match(wanneer):
        vooruit = (DAGEN.index(m.group(1)) - lokaal.weekday()) % 7
        moment = _op(lokaal.date() + timedelta(days=vooruit), m.group(2), tz)
        return moment if moment > na else _op(lokaal.date() + timedelta(days=vooruit + 7), m.group(2), tz)
    raise TaakFout("wanneer: 'JJJJ-MM-DD UU:MM', 'dagelijks UU:MM' of 'wekelijks ma UU:MM'")


def maak(inst: dict, opdracht: str, wanneer: str, nu: datetime | None = None) -> dict:
    nu = nu or datetime.now(timezone.utc)
    opdracht = (opdracht or "").strip()
    if not 3 <= len(opdracht) <= MAX_TEKST:
        raise TaakFout(f"opdracht: de tekst van de herinnering, 3 tot {MAX_TEKST} tekens")
    if lijkt_geheim(opdracht):
        raise TaakFout("de tekst lijkt een geheim te bevatten")
    moment = volgende(wanneer or "", nu, _tz(inst))
    if moment is None:
        raise TaakFout("dat tijdstip is al voorbij")
    if moment - nu > timedelta(days=366):
        raise TaakFout("niet meer dan een jaar vooruit")
    with _slot(inst):
        taken = _lees(inst)
        if len(taken) >= MAX_ACTIEF:
            raise TaakFout(f"al {MAX_ACTIEF} geplande taken; stop er eerst een")
        nummer = max([t["id"] for t in taken], default=0) + 1
        taak = {"id": nummer, "tekst": opdracht, "wanneer": wanneer.strip().lower(), "volgende": moment.isoformat()}
        _schrijf(inst, [*taken, taak])
    return taak


def toon(inst: dict) -> list[dict]:
    return sorted(_lees(inst), key=lambda t: t["volgende"])


def stop(inst: dict, nummer: int) -> dict:
    with _slot(inst):
        taken = _lees(inst)
        weg = [t for t in taken if t["id"] == nummer]
        if not weg:
            raise TaakFout(f"er is geen taak {nummer}")
        _schrijf(inst, [t for t in taken if t["id"] != nummer])
    return weg[0]


def lever_af(inst: dict, stuur, nu: datetime | None = None) -> list[str]:
    """Verstuur wat aan de beurt is. `stuur(tekst)` geeft True als het echt verstuurd is. Geeft de teksten terug."""
    nu = nu or datetime.now(timezone.utc)
    verstuurd = []
    with _slot(inst):
        taken, blijft = _lees(inst), []
        for t in taken:
            if datetime.fromisoformat(t["volgende"]) > nu or not stuur(f"Herinnering: {t['tekst']}"):
                blijft.append(t)
                continue
            verstuurd.append(t["tekst"])
            if _EENMALIG.match(t["wanneer"].replace("t", " ")):
                continue
            blijft.append({**t, "volgende": volgende(t["wanneer"], nu, _tz(inst)).isoformat()})
        if verstuurd:
            _schrijf(inst, blijft)
    return verstuurd
