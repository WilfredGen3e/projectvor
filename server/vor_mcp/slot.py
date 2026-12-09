"""Schrijfslot: vor-mcp is de enige schrijver, en schrijfacties gebeuren na elkaar.

Ook als Telegram, de telefoon en de slaapfase tegelijk actief zijn.
"""

from __future__ import annotations

import fcntl
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def schrijfslot(vor_map: Path, timeout_s: float | None = None):
    vor_map.mkdir(parents=True, exist_ok=True)
    bestand = vor_map / "schrijf.lock"
    with open(bestand, "w") as handvat:
        # Blokkerend wachten; schrijfacties zijn kort.
        fcntl.flock(handvat, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handvat, fcntl.LOCK_UN)
