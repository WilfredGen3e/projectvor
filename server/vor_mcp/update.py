"""`vor update`: Vör bijwerken vanuit de repo op GitHub.

- `vor update --controleer` haalt alleen op (git fetch) en schrijft de status voor de beheerpagina.
- `vor update` werkt bij: alleen fast-forward op `main`, alleen zonder lokale wijzigingen. Daarna het
  Python-pakket opnieuw installeren, `vor apply` en `vor check`.
- `vor update --terug` gaat terug naar de versie van vóór de laatste update.

Systemd-units installeert `vor units` (aan het eind van `vor update`, met `sudo -n`). Nginx en systeempakketten
vragen root; die doet `vor update` niet: het meldt wel wat er veranderd is.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import __version__

TAK = "main"
# Bestanden die buiten de repo zijn geïnstalleerd en na een wijziging met de hand (als root) opnieuw moeten
# (de systemd-units gaan vanzelf: `vor units`).
ROOTBESTANDEN = {
    "deploy/nginx/": "pas /etc/nginx/sites-available/vor aan (zie deploy/nginx/vor.conf) en: sudo systemctl reload nginx",
    "deploy/lxc-binnen.sh": "bekijk de wijziging in deploy/lxc-binnen.sh; mogelijk is er een pakket bijgekomen",
}


class UpdateFout(RuntimeError):
    pass


def staat_map() -> Path:
    basis = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return basis / "vor"


def status_pad() -> Path:
    return staat_map() / "update.json"


def _git(repo: Path, *args: str, controleer: bool = True) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateFout(f"git {' '.join(args)}: {e}") from e
    if controleer and r.returncode != 0:
        raise UpdateFout(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


@dataclass
class Versie:
    pakket: str
    commit: str
    datum: str
    tak: str
    schoon: bool

    @property
    def tekst(self) -> str:
        return f"{self.pakket} ({self.commit}, {self.datum})"


def huidige_versie(repo: Path) -> Versie:
    if not (repo / ".git").exists():
        return Versie(__version__, "onbekend", "", "", True)
    commit = _git(repo, "rev-parse", "--short", "HEAD")
    datum = _git(repo, "log", "-1", "--format=%cd", "--date=format:%d-%m-%Y")
    tak = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    schoon = _git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    return Versie(__version__, commit, datum, tak, schoon)


@dataclass
class Status:
    versie: Versie
    achter: int = 0
    nieuw: list[str] = field(default_factory=list)
    gecontroleerd: str = ""
    fout: str | None = None

    def als_dict(self) -> dict:
        return {
            "versie": self.versie.tekst,
            "commit": self.versie.commit,
            "achter": self.achter,
            "nieuw": self.nieuw,
            "gecontroleerd": self.gecontroleerd,
            "fout": self.fout,
        }


def controleer(repo: Path, *, ophalen: bool = True, schrijf: bool = True) -> Status:
    """Kijk of er een nieuwere versie op GitHub staat. Verandert niets aan de werkkopie."""
    status = Status(huidige_versie(repo), gecontroleerd=datetime.now().astimezone().isoformat(timespec="minutes"))
    try:
        if ophalen:
            _git(repo, "fetch", "--quiet", "origin", f"+refs/heads/{TAK}:refs/remotes/origin/{TAK}")
        status.achter = int(_git(repo, "rev-list", "--count", f"HEAD..origin/{TAK}") or 0)
        if status.achter:
            # Alleen de titels van merges en commits op main, nieuwste eerst; maximaal tien.
            log = _git(repo, "log", "--first-parent", "--format=%s", f"HEAD..origin/{TAK}", "-n", "10")
            status.nieuw = [r for r in log.splitlines() if r.strip()]
    except UpdateFout as e:
        status.fout = str(e)
    if schrijf:
        pad = status_pad()
        pad.parent.mkdir(parents=True, exist_ok=True)
        pad.write_text(json.dumps(status.als_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return status


def laatste_status() -> dict | None:
    try:
        return json.loads(status_pad().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _installeer(repo: Path) -> None:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-e", str(repo / "server")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise UpdateFout(f"pip install mislukt: {(r.stderr or r.stdout).strip()[-500:]}")


@dataclass
class Resultaat:
    van: str
    naar: str
    titels: list[str]
    gewijzigd: list[str]
    root_acties: list[str]


def _root_acties(gewijzigd: list[str]) -> list[str]:
    acties = []
    for voorvoegsel, actie in ROOTBESTANDEN.items():
        if any(p.startswith(voorvoegsel) for p in gewijzigd):
            acties.append(actie)
    return acties


def werk_bij(repo: Path, *, installeer=_installeer) -> Resultaat:
    """Fast-forward naar origin/main en installeer opnieuw. Gooit UpdateFout als dat niet veilig kan."""
    v = huidige_versie(repo)
    if v.tak != TAK:
        raise UpdateFout(f"de repo staat op tak '{v.tak}', niet op {TAK}; updaten kan alleen vanaf {TAK}")
    if not v.schoon:
        raise UpdateFout("er zijn lokale wijzigingen in de repo; die worden niet overschreven "
                         "(bekijk ze met: git -C ~/vor status)")
    status = controleer(repo, schrijf=False)
    if status.fout:
        raise UpdateFout(status.fout)
    if status.achter == 0:
        controleer(repo, ophalen=False)
        return Resultaat(v.commit, v.commit, [], [], [])
    van = _git(repo, "rev-parse", "HEAD")
    gewijzigd = _git(repo, "diff", "--name-only", f"HEAD..origin/{TAK}").splitlines()
    _git(repo, "merge", "--ff-only", "--quiet", f"origin/{TAK}")
    pad = staat_map() / "vorige-versie"
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(van + "\n", encoding="utf-8")
    (staat_map() / "migratie.json").unlink(missing_ok=True)   # alleen de migratie van déze update is terug te draaien
    try:
        installeer(repo)
    except UpdateFout:
        _git(repo, "reset", "--hard", "--quiet", van)
        raise
    naar = _git(repo, "rev-parse", "--short", "HEAD")
    controleer(repo, ophalen=False)
    return Resultaat(van[:7], naar, status.nieuw, gewijzigd, _root_acties(gewijzigd))


def terug(repo: Path, *, installeer=_installeer) -> Resultaat:
    """Ga terug naar de versie van vóór de laatste `vor update`."""
    pad = staat_map() / "vorige-versie"
    if not pad.exists():
        raise UpdateFout("er is geen vorige versie bekend; er is nog geen update gedaan met `vor update`")
    vorige = pad.read_text(encoding="utf-8").strip()
    v = huidige_versie(repo)
    if not v.schoon:
        raise UpdateFout("er zijn lokale wijzigingen in de repo; eerst opruimen")
    gewijzigd = _git(repo, "diff", "--name-only", f"{vorige}..HEAD").splitlines()
    _git(repo, "reset", "--hard", "--quiet", vorige)
    installeer(repo)
    pad.unlink()
    controleer(repo, ophalen=False)
    return Resultaat(v.commit, vorige[:7], [], gewijzigd, _root_acties(gewijzigd))
