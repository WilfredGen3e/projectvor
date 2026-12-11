"""`vor watch`: de waakhond. Gewone code, geen tokens: kijkt, vergelijkt en meldt alleen bij een verandering.

- Limieten van het abonnement (de mod `vor-meter`, zie limiet.py): een Telegram-bericht als een venster de grens
  `budget.melden_vanaf` haalt. Het bericht komt één keer per overschrijding; zakt het percentage (reset), dan mag het
  later weer.
- Storing: de brug draait niet meer, of de slaapfase is mislukt. Dat gaat door de stilte en de daglimiet heen.
- `vor watch --allow-background`: mag achtergrondwerk (de archivaris in de slaapfase, later leren) nu starten? Nee boven
  `budget.achtergrond_stopt_bij`. Gesprekken met de eigenaar worden hier nooit door afgekapt. Is de meting oud of
  ontbreekt hij, dan mag het (we weten het niet).
- Een bericht dat door stilte of daglimiet niet is verstuurd, telt niet als gemeld en wordt later opnieuw geprobeerd.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import limiet

HERINNER_STORING = timedelta(hours=24)   # een storing die blijft, wordt dagelijks herinnerd
HYSTERESE = 5.0                          # onder (grens − dit) is een limietmelding "weer rustig"
STIL = 75                                # exitcode van vor-melding: niet verstuurd (stilte of daglimiet)


@dataclass
class Signaal:
    sleutel: str
    tekst: str
    storing: bool = False


LIMIETNAAM = {"five_hour": "vijfuurslimiet", "seven_day": "zevendaagse limiet"}
DAGEN = ["ma", "di", "wo", "do", "vr", "za", "zo"]


def _reset(waarde: str | None, tijdzone: str = "Europe/Amsterdam") -> str:
    if not waarde:
        return ""
    try:
        t = datetime.fromisoformat(waarde.replace("Z", "+00:00")).astimezone(ZoneInfo(tijdzone))
        return f" (reset {DAGEN[t.weekday()]} {t:%H:%M})"
    except (ValueError, ZoneInfoNotFoundError):
        return ""


def limiet_signalen(meting: dict | None, budget: dict, nu: datetime | None = None,
                    tijdzone: str = "Europe/Amsterdam") -> list[Signaal]:
    if meting is None or limiet.is_oud(meting, nu):
        return []
    grens = float(budget["melden_vanaf"])
    uit = []
    for soort, v in meting["vensters"].items():
        if v["procent"] >= grens:
            naam = LIMIETNAAM.get(soort, soort)
            stopt = budget["achtergrond_stopt_bij"].get("zevendaags" if soort == "seven_day" else "vijfuurs")
            extra = " Achtergrondwerk (slaapfase, leren) wacht tot het venster reset." if stopt is not None and v["procent"] >= stopt else ""
            uit.append(Signaal(f"limiet:{soort}", f"Je {naam} staat op {v['procent']:g}%{_reset(v['reset'], tijdzone)}.{extra}"))
    return uit


def dienst_signalen(actief) -> list[Signaal]:
    """`actief(unit)` geeft 'active', 'failed', ... of None zonder systemd."""
    uit = []
    brug = actief("vor-brug.service")
    if brug in ("inactive", "failed") and actief("vor-brug.service", bestaat=True):
        uit.append(Signaal("storing:brug", f"De Telegram-brug draait niet ({brug}). Ik kan geen berichten ontvangen; "
                                           "herstel: sudo systemctl restart vor-brug", storing=True))
    if actief("vor-slaapfase.service") == "failed":
        uit.append(Signaal("storing:slaapfase", "De laatste slaapfase is mislukt. Kijk met: journalctl -u vor-slaapfase",
                           storing=True))
    return uit


def systemd_actief(unit: str, bestaat: bool = False, run=subprocess.run) -> str | None:
    if not (shutil.which("systemctl") and Path("/run/systemd/system").exists()):
        return None
    if bestaat:
        r = run(["systemctl", "cat", unit], capture_output=True, text=True)
        return "ja" if r.returncode == 0 else None
    return run(["systemctl", "is-active", unit], capture_output=True, text=True).stdout.strip() or None


# ---------------------------------------------------------------- staat: wat is al gemeld


def _staat_pad(staat: str | Path) -> Path:
    return Path(staat) / "waak.json"


def lees_staat(staat: str | Path) -> dict:
    try:
        data = json.loads(_staat_pad(staat).read_text(encoding="utf-8"))
        return {k: v for k, v in data.get("gemeld", {}).items() if isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def bewaar_staat(staat: str | Path, gemeld: dict[str, str]) -> None:
    pad = _staat_pad(staat)
    pad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pad.with_suffix(".tmp")
    tmp.write_text(json.dumps({"gemeld": gemeld}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(pad)


def stuur_telegram(tekst: str, storing: bool) -> bool:
    """Via `vor-melding`; True alleen als het bericht echt is verstuurd."""
    cmd = ["vor-melding", *(["--storing"] if storing else []), tekst]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def stuur_herinnering(tekst: str) -> bool:
    try:
        r = subprocess.run(["vor-melding", "--herinnering", tekst], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def waak(inst: dict, *, nu: datetime | None = None, stuur=stuur_telegram, actief=systemd_actief,
         droog: bool = False, uit=None) -> list[str]:
    """Eén ronde. Geeft de regels terug die zijn gemeld of (bij droog) gemeld zouden worden."""
    uit = uit or sys.stdout
    nu = nu or datetime.now(timezone.utc)
    staat = inst["paden"]["staat"]
    meting = limiet.lees(staat)
    actieve = limiet_signalen(meting, inst["budget"], nu, inst.get("tijdzone", "Europe/Amsterdam")) + dienst_signalen(actief)
    from . import leer

    actieve += [Signaal(f"leer:{k}", t) for k, t in sorted(leer.wachtend(staat).items())]
    gemeld = lees_staat(staat)
    actieve_sleutels = {s.sleutel for s in actieve}

    # Een signaal dat weg is (en bij een limiet: duidelijk onder de grens) mag later opnieuw gemeld worden.
    for sleutel in list(gemeld):
        if sleutel in actieve_sleutels:
            continue
        if sleutel.startswith("limiet:") and meting is not None and not limiet.is_oud(meting, nu):
            soort = sleutel.split(":", 1)[1]
            procent = meting["vensters"].get(soort, {}).get("procent", 0.0)
            if procent >= float(inst["budget"]["melden_vanaf"]) - HYSTERESE:
                continue  # nog net boven de hysterese: nog niet opnieuw laten melden
        if sleutel.startswith("limiet:") and (meting is None or limiet.is_oud(meting, nu)):
            continue  # geen betrouwbare meting: niets afboeken
        del gemeld[sleutel]

    regels = []
    for s in actieve:
        eerder = gemeld.get(s.sleutel)
        if eerder:
            herinner = s.storing and nu - datetime.fromisoformat(eerder) >= HERINNER_STORING
            if not herinner:
                continue
        regels.append(s.tekst)
        if droog:
            print(f"[droog] {s.tekst}", file=uit)
            continue
        if stuur(s.tekst, s.storing):
            gemeld[s.sleutel] = nu.isoformat(timespec="seconds")
            if s.sleutel.startswith("leer:"):
                leer.afgehandeld(staat, s.sleutel.split(":", 1)[1])
            print(f"gemeld: {s.tekst}", file=uit)
        else:
            print(f"niet verstuurd (stilte of daglimiet), later opnieuw: {s.tekst}", file=uit)
    if not droog:
        bewaar_staat(staat, gemeld)
    if not regels:
        print("waak: niets te melden" + (f" ({limiet.samenvatting(meting)})" if meting else " (nog geen limietmeting)"), file=uit)
    return regels


# ---------------------------------------------------------------- mag achtergrondwerk starten?


def mag_achtergrond(inst: dict, nu: datetime | None = None) -> tuple[bool, str]:
    meting = limiet.lees(inst["paden"]["staat"])
    if meting is None:
        return True, "geen limietmeting; ik ga door"
    if limiet.is_oud(meting, nu):
        return True, f"limietmeting is oud ({limiet.samenvatting(meting)}); ik ga door"
    stop = inst["budget"]["achtergrond_stopt_bij"]
    for soort, sleutel in (("seven_day", "zevendaags"), ("five_hour", "vijfuurs")):
        v = meting["vensters"].get(soort)
        grens = stop.get(sleutel)
        if v is not None and grens is not None and v["procent"] >= grens:
            return False, (f"{LIMIETNAAM[soort]} op {v['procent']:g}% (grens {grens:g}%)"
                           f"{_reset(v['reset'], inst.get('tijdzone', 'Europe/Amsterdam'))}")
    return True, limiet.samenvatting(meting)
