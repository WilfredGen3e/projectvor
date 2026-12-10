"""`vor units`: systemd-units van Vör installeren of bijwerken (draait ook aan het eind van `vor update`).

Bronnen: `deploy/systemd/*.service` uit de repo en de door `vor apply` gemaakte timers in
`<runtime>/systemd/`. Alleen bestanden die afwijken van `/etc/systemd/system` worden gekopieerd. Daarna een
`daemon-reload` en `try-restart` van de units die al draaiden (een unit die uit staat, gaat niet aan).

Root komt via `sudo -n` (geen wachtwoordvraag). Kan dat niet, dan doet dit niets en toont het de commando's
voor de eigenaar. Alleen bestanden uit de repo en de runtime-map met een naam `vor-*.service|timer` gaan mee.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

SYSTEMD_MAP = Path("/etc/systemd/system")


@dataclass
class Resultaat:
    gewijzigd: list[str] = field(default_factory=list)
    herstart: list[str] = field(default_factory=list)
    aangezet: list[str] = field(default_factory=list)
    handmatig: list[str] = field(default_factory=list)  # commando's als sudo niet kan
    fout: str | None = None


def bronnen(repo: Path, runtime: Path) -> dict[str, Path]:
    uit: dict[str, Path] = {}
    for map_, patroon in ((repo / "deploy" / "systemd", "vor-*.service"), (repo / "deploy" / "systemd", "vor-*.timer"),
                          (runtime / "systemd", "vor-*.timer")):
        for p in sorted(map_.glob(patroon)):
            uit[p.name] = p
    return uit


def afwijkend(repo: Path, runtime: Path, doel: Path = SYSTEMD_MAP) -> dict[str, Path]:
    return {n: p for n, p in bronnen(repo, runtime).items()
            if not (doel / n).exists() or (doel / n).read_bytes() != p.read_bytes()}


def _sudo_kan(run) -> bool:
    if shutil.which("sudo") is None:
        return False
    return run(["sudo", "-n", "true"], capture_output=True, text=True).returncode == 0


def synchroniseer(repo: Path, runtime: Path, *, doel: Path = SYSTEMD_MAP, run=subprocess.run,
                  herstart_brug: bool = False) -> Resultaat:
    res = Resultaat()
    if not (Path("/run/systemd/system").exists() or doel != SYSTEMD_MAP):
        return res  # geen systemd op dit systeem
    afwijkt = afwijkend(repo, runtime, doel)
    if not afwijkt:
        _herstart_brug(res, run, herstart_brug)
        return res
    res.gewijzigd = sorted(afwijkt)
    nieuw_voor = {n for n in afwijkt if (doel / n).exists()}   # bestond al (en wordt dus alleen bijgewerkt)
    if not _sudo_kan(run):
        kopie = " ".join(str(p) for p in afwijkt.values())
        res.handmatig = [f"sudo cp {kopie} {doel}/ && sudo systemctl daemon-reload"]
        return res
    for naam, bron in afwijkt.items():
        r = run(["sudo", "-n", "install", "-m", "644", "-o", "root", "-g", "root", str(bron), str(doel / naam)],
                capture_output=True, text=True)
        if r.returncode != 0:
            res.fout = f"{naam} installeren mislukt: {(r.stderr or r.stdout).strip()}"
            return res
    r = run(["sudo", "-n", "systemctl", "daemon-reload"], capture_output=True, text=True)
    if r.returncode != 0:
        res.fout = f"daemon-reload mislukt: {(r.stderr or r.stdout).strip()}"
        return res
    for naam in sorted(afwijkt):
        # Een nieuwe timer gaat aan (een nieuwe service niet: die start de timer of de eigenaar).
        if naam.endswith(".timer") and naam not in nieuw_voor:
            if run(["sudo", "-n", "systemctl", "enable", "--now", naam], capture_output=True, text=True).returncode == 0:
                res.aangezet.append(naam)
            continue
        actief = run(["systemctl", "is-active", naam], capture_output=True, text=True).stdout.strip() == "active"
        if actief and run(["sudo", "-n", "systemctl", "try-restart", naam], capture_output=True, text=True).returncode == 0:
            res.herstart.append(naam)
    _herstart_brug(res, run, herstart_brug)
    return res


def _herstart_brug(res: Resultaat, run, wens: bool) -> None:
    """Na een update draait de brug nog de oude code; een herstart haalt de nieuwe binnen (alleen als hij draait)."""
    if not wens or "vor-brug.service" in res.herstart:
        return
    actief = run(["systemctl", "is-active", "vor-brug.service"], capture_output=True, text=True).stdout.strip() == "active"
    if actief and run(["sudo", "-n", "systemctl", "try-restart", "vor-brug.service"], capture_output=True, text=True).returncode == 0:
        res.herstart.append("vor-brug.service")
