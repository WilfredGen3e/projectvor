"""Schrijfslot: vor-mcp is de enige schrijver, en schrijfacties gebeuren na elkaar.

Ook als Telegram, de telefoon en de slaapfase tegelijk actief zijn. Elke sessie start een eigen
vor-mcp-proces (stdio); het slot is een `flock` op een bestand, dus het werkt tussen processen en
valt vanzelf weg als een proces sterft.
"""

from __future__ import annotations

import fcntl
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

STANDAARD_TIMEOUT_S = 120.0

# Wie het slot al heeft (binnen deze thread) mag het opnieuw nemen, bijvoorbeeld `onthoud` dat intern `zoek`
# aanroept. Zonder dit blokkeert een tweede `flock` op een nieuw bestandshandvat zichzelf.
_vast = threading.local()


class SlotTimeout(TimeoutError):
    """Het schrijfslot bleef te lang bezet."""


@contextmanager
def schrijfslot(vor_map: Path, timeout_s: float | None = STANDAARD_TIMEOUT_S):
    """Neem het schrijfslot. `timeout_s=None` wacht onbeperkt."""
    vor_map.mkdir(parents=True, exist_ok=True)
    bestand = vor_map / "schrijf.lock"
    # Na een fork erft het kindproces deze administratie, maar niet het slot zelf: begin dan opnieuw.
    diepte = getattr(_vast, "diepte", None)
    if diepte is None or getattr(_vast, "pid", None) != os.getpid():
        diepte = _vast.diepte = {}
        _vast.pid = os.getpid()
    sleutel = str(bestand.resolve())
    if diepte.get(sleutel):
        diepte[sleutel] += 1
        try:
            yield
        finally:
            diepte[sleutel] -= 1
        return
    with open(bestand, "w") as handvat:
        if timeout_s is None:
            fcntl.flock(handvat, fcntl.LOCK_EX)
        else:
            einde = time.monotonic() + timeout_s
            while True:
                try:
                    fcntl.flock(handvat, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= einde:
                        raise SlotTimeout(f"het schrijfslot was na {timeout_s:g} s nog bezet") from None
                    time.sleep(0.05)
        diepte[sleutel] = 1
        try:
            yield
        finally:
            diepte[sleutel] = 0
            fcntl.flock(handvat, fcntl.LOCK_UN)
