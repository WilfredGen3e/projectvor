"""De limieten van het abonnement (vijfuurs en zevendaags) zoals de mod `vor-meter` ze wegschrijft.

De mod draait in elke Claude-sessie van Vör (via `CLAUDE_CODE_PLUGIN_DIRS`) en schrijft bij elke wijziging van een heel
punt `<staat>/limiet.json`. Dit is het account-brede percentage, dus inclusief wat de eigenaar zelf met Claude doet.
Alles hier is gewone code: lezen, vergelijken en melden kost geen tokens.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

MOD = "vor-meter"
OUD_NA = timedelta(minutes=90)   # een meting van langer geleden zegt niets over nu
NAMEN = {"five_hour": "vijfuurs", "seven_day": "zevendaags"}


def plugin_env(runtime: str | Path) -> dict[str, str]:
    """De omgeving waarmee een Claude-sessie de meter laadt (hetzelfde als `--plugin-dir`)."""
    return {"CLAUDE_CODE_PLUGIN_DIRS": str(Path(runtime) / "mods" / MOD)}


def lees(staat: str | Path) -> dict | None:
    """{'bijgewerkt': datetime, 'vensters': {'five_hour': {'procent', 'reset'}, ...}} of None zonder (geldige) meting.

    Een lezer kan het bestand half geschreven aantreffen (de mod schrijft niet atomair); dat telt als geen meting.
    """
    try:
        data = json.loads((Path(staat) / "limiet.json").read_text(encoding="utf-8"))
        bijgewerkt = datetime.fromisoformat(str(data["bijgewerkt"]).replace("Z", "+00:00"))
        vensters = {v["soort"]: {"procent": float(v["procent"]), "reset": v.get("reset")} for v in data["vensters"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {"bijgewerkt": bijgewerkt, "vensters": vensters}


def is_oud(meting: dict, nu: datetime | None = None) -> bool:
    return (nu or datetime.now(timezone.utc)) - meting["bijgewerkt"] > OUD_NA


def samenvatting(meting: dict) -> str:
    delen = [f"{NAMEN.get(k, k)} {v['procent']:g}%" for k, v in meting["vensters"].items()]
    return ", ".join(delen)


def hoogste(meting: dict) -> float:
    return max((v["procent"] for v in meting["vensters"].values()), default=0.0)
