"""The subscription limits (five-hour and seven-day) as the `vor-meter` mod writes them.

The mod runs in every Claude session of Vör (via `CLAUDE_CODE_PLUGIN_DIRS`) and writes `<state>/limit.json` at every change of a
whole point. This is the account-wide percentage, so it includes what the owner does with Claude themselves.
Everything here is plain code: reading, comparing and reporting cost no tokens.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

MOD = "vor-meter"
OLD_AFTER = timedelta(minutes=90)   # a measurement older than this says nothing about now
NAMES = {"five_hour": "five_hour", "seven_day": "seven_day"}


def plugin_env(runtime: str | Path) -> dict[str, str]:
    """The environment with which a Claude session loads the meter (same as `--plugin-dir`)."""
    return {"CLAUDE_CODE_PLUGIN_DIRS": str(Path(runtime) / "mods" / MOD)}


def read(state: str | Path) -> dict | None:
    """{'updated': datetime, 'windows': {'five_hour': {'percent', 'reset'}, ...}} or None without a (valid) measurement.

    A reader may find the file half written (the mod does not write atomically); that counts as no measurement.
    """
    try:
        data = json.loads((Path(state) / "limit.json").read_text(encoding="utf-8"))
        updated = datetime.fromisoformat(str(data["updated"]).replace("Z", "+00:00"))
        windows = {v["kind"]: {"percent": float(v["percent"]), "reset": v.get("reset")} for v in data["windows"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {"updated": updated, "windows": windows}


def is_old(measurement: dict, now: datetime | None = None) -> bool:
    return (now or datetime.now(timezone.utc)) - measurement["updated"] > OLD_AFTER


def summary(measurement: dict) -> str:
    parts = [f"{NAMES.get(k, k)} {v['percent']:g}%" for k, v in measurement["windows"].items()]
    return ", ".join(parts)


def highest(measurement: dict) -> float:
    return max((v["percent"] for v in measurement["windows"].values()), default=0.0)
