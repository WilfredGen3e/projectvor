"""Koppelingen tussen chats en profielen (ADR 0007).

Een koppeling is `kanaal:id` → profiel, bijvoorbeeld `telegram:123` → `gezin`. Ze staan niet in `vor.yaml`
maar in `koppelingen.json` in de staatmap (rechten 600), en worden alleen met akkoord van de eigenaar gemaakt:

1. De eigenaar opent een koppelvenster voor een profiel (opdrachtregel of eigen chat): tien minuten.
2. De eerste onbekende chat die in die tijd schrijft wordt "wachtend", met een code.
3. De eigenaar geeft akkoord met die code (of wijst af). Pas dan is de chat gekoppeld.

Onbekende chats krijgen buiten een koppelvenster nooit een antwoord. Alles hier is gewone code; het model
beslist niets en kan zichzelf of een ander dus geen toegang geven.
"""

from __future__ import annotations

import fcntl
import hmac
import json
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

EIGENAAR = "ik"
VENSTER_MINUTEN = 10
_SLEUTEL = re.compile(r"^[a-z][a-z0-9_]{0,19}:-?[A-Za-z0-9_.@-]{1,64}$")
_CODE_TEKENS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # geen 0/O en 1/I


class KoppelFout(ValueError):
    """Iets wat de eigenaar kan lezen en oplossen."""


def _nu() -> datetime:
    return datetime.now(timezone.utc)


def _tijd(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _sleutel(kanaal: str, id_: str | int) -> str:
    sleutel = f"{kanaal}:{id_}"
    if not _SLEUTEL.match(sleutel):
        raise KoppelFout(f"'{sleutel}' is geen geldige chat (verwacht bijvoorbeeld telegram:123)")
    return sleutel


class Koppelingen:
    """De koppelingen op schijf. Elke bewerking neemt een slot, zodat de brug en de opdrachtregel elkaar niet
    overschrijven."""

    def __init__(self, staatmap: str | Path, profielen: set[str] | list[str], *, nu=_nu):
        self.map = Path(staatmap)
        self.pad = self.map / "koppelingen.json"
        self.profielen = set(profielen) | {EIGENAAR}
        self.nu = nu

    # ------------------------------------------------------------ opslag

    @contextmanager
    def _slot(self):
        self.map.mkdir(parents=True, exist_ok=True)
        with open(self.map / "koppelingen.lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def _lees(self) -> dict:
        try:
            data = json.loads(self.pad.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except ValueError as e:
            raise KoppelFout(f"{self.pad} is beschadigd: {e}") from e
        data.setdefault("koppelingen", {})
        data.setdefault("venster", None)
        data.setdefault("wachtend", None)
        return data

    def _schrijf(self, data: dict) -> None:
        tijdelijk = self.pad.with_name(self.pad.name + ".tmp")
        fd = os.open(tijdelijk, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tijdelijk, self.pad)
        os.chmod(self.pad, 0o600)

    def _controleer_profiel(self, profiel: str) -> None:
        if profiel not in self.profielen:
            raise KoppelFout(f"profiel '{profiel}' bestaat niet in vor.yaml; kies uit {', '.join(sorted(self.profielen))}")

    def _verlopen(self, data: dict) -> bool:
        """Ruim een verlopen venster (en wat erbij wachtte) op. Geeft True als er iets veranderde."""
        v = data["venster"]
        if v and datetime.fromisoformat(v["tot"]) <= self.nu():
            data["venster"] = data["wachtend"] = None
            return True
        return False

    # ------------------------------------------------------------ opzoeken

    def profiel_van(self, kanaal: str, id_: str | int) -> str | None:
        """Het profiel van een chat, of None als hij niet gekoppeld is (dan krijgt hij geen antwoord)."""
        with self._slot():
            data = self._lees()
        k = data["koppelingen"].get(_sleutel(kanaal, id_))
        return k["profiel"] if k and k["profiel"] in self.profielen else None

    def chats_van(self, profiel: str) -> list[str]:
        with self._slot():
            data = self._lees()
        return [s for s, k in data["koppelingen"].items() if k["profiel"] == profiel]

    def momentopname(self) -> dict:
        """Alleen lezen, zonder slot of mappen aan te maken (voor `vor check`)."""
        try:
            data = json.loads(self.pad.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            data = {}
        return {"koppelingen": data.get("koppelingen", {}), "venster": data.get("venster"),
                "wachtend": data.get("wachtend")}

    def overzicht(self) -> dict:
        with self._slot():
            data = self._lees()
            if self._verlopen(data):
                self._schrijf(data)
        return data

    # ------------------------------------------------------------ koppelen met akkoord

    def open_venster(self, profiel: str, *, minuten: int = VENSTER_MINUTEN) -> dict:
        """Alleen de eigenaar roept dit aan (opdrachtregel of eigen chat); de aanroeper controleert dat."""
        self._controleer_profiel(profiel)
        if profiel == EIGENAAR:
            raise KoppelFout("een extra chat voor jezelf koppel je met `koppel-direct`; het koppelvenster is voor andere profielen")
        with self._slot():
            data = self._lees()
            self._verlopen(data)
            data["venster"] = {"profiel": profiel, "tot": _tijd(self.nu() + timedelta(minutes=minuten))}
            data["wachtend"] = None
            self._schrijf(data)
            return dict(data["venster"])

    def aanmelding(self, kanaal: str, id_: str | int, label: str) -> dict:
        """Een onbekende chat schreef de bot. Geeft {"status": "onbekend"} (geen antwoord sturen) of
        {"status": "wacht", "code", "profiel", "label"} (eigenaar om akkoord vragen)."""
        sleutel = _sleutel(kanaal, id_)
        with self._slot():
            data = self._lees()
            if self._verlopen(data):
                self._schrijf(data)
            if sleutel in data["koppelingen"]:
                return {"status": "gekoppeld", "profiel": data["koppelingen"][sleutel]["profiel"]}
            if not data["venster"]:
                return {"status": "onbekend"}
            w = data["wachtend"]
            if w and w["sleutel"] == sleutel:
                return {"status": "wacht", **w, "nieuw": False}
            if w:
                return {"status": "onbekend"}  # er wacht al een chat op akkoord; anderen worden genegeerd
            code = "".join(secrets.choice(_CODE_TEKENS) for _ in range(6))
            w = {"sleutel": sleutel, "label": label[:80], "code": code, "profiel": data["venster"]["profiel"],
                 "sinds": _tijd(self.nu())}
            data["wachtend"] = w
            self._schrijf(data)
            return {"status": "wacht", **w, "nieuw": True}

    def akkoord(self, code: str) -> dict:
        """De eigenaar keurt de wachtende chat goed. Sluit het koppelvenster."""
        with self._slot():
            data = self._lees()
            self._verlopen(data)
            w = data["wachtend"]
            if not w:
                raise KoppelFout("er wacht geen chat op akkoord (het koppelvenster is gesloten of verlopen)")
            if not hmac.compare_digest(w["code"], (code or "").strip().upper()):
                raise KoppelFout("die code klopt niet")
            data["koppelingen"][w["sleutel"]] = {"profiel": w["profiel"], "label": w["label"],
                                                 "gekoppeld": _tijd(self.nu())}
            data["venster"] = data["wachtend"] = None
            self._schrijf(data)
            return {"status": "gekoppeld", "sleutel": w["sleutel"], "profiel": w["profiel"], "label": w["label"]}

    def afwijzen(self) -> dict:
        """De eigenaar wijst de wachtende chat af. Het koppelvenster sluit ook."""
        with self._slot():
            data = self._lees()
            w = data["wachtend"]
            data["venster"] = data["wachtend"] = None
            self._schrijf(data)
            return {"status": "afgewezen", "sleutel": w["sleutel"] if w else None}

    # ------------------------------------------------------------ direct en loskoppelen

    def koppel_direct(self, profiel: str, kanaal: str, id_: str | int, label: str = "") -> dict:
        """Zonder koppelvenster: voor de eerste chat van de eigenaar en voor wie op de LXC zelf zit."""
        self._controleer_profiel(profiel)
        sleutel = _sleutel(kanaal, id_)
        with self._slot():
            data = self._lees()
            data["koppelingen"][sleutel] = {"profiel": profiel, "label": label[:80], "gekoppeld": _tijd(self.nu())}
            self._schrijf(data)
        return {"status": "gekoppeld", "sleutel": sleutel, "profiel": profiel}

    def zorg_eigenaar(self, kanaal: str, id_: str | int) -> bool:
        """De chat uit `vor.env` hoort bij de eigenaar zolang `ik` nog geen chats heeft. True als er gekoppeld is."""
        sleutel = _sleutel(kanaal, id_)
        with self._slot():
            data = self._lees()
            if any(k["profiel"] == EIGENAAR for k in data["koppelingen"].values()) or sleutel in data["koppelingen"]:
                return False
            data["koppelingen"][sleutel] = {"profiel": EIGENAAR, "label": "eigenaar", "gekoppeld": _tijd(self.nu())}
            self._schrijf(data)
            return True

    def loskoppelen(self, wat: str) -> list[str]:
        """Een chat (`telegram:123`) of alle chats van een profiel. De laatste chat van de eigenaar blijft staan."""
        with self._slot():
            data = self._lees()
            kies = [s for s, k in data["koppelingen"].items() if s == wat or k["profiel"] == wat]
            if not kies:
                raise KoppelFout(f"niets gevonden om los te koppelen voor '{wat}'")
            over = [s for s, k in data["koppelingen"].items() if k["profiel"] == EIGENAAR and s not in kies]
            if not over and any(data["koppelingen"][s]["profiel"] == EIGENAAR for s in kies):
                raise KoppelFout("je kunt je laatste eigen chat niet loskoppelen; je zou jezelf buitensluiten")
            for s in kies:
                del data["koppelingen"][s]
            self._schrijf(data)
            return kies
