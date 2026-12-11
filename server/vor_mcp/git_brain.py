"""Git in de brain: één commit per actie (spec §11). Geen remote.

Naast committen: de historie bekijken en een commit terugdraaien (`vor brain log`, `vor brain revert`).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import logboek

# Bestanden die bij een revert nooit teruggedraaid mogen worden: het logboek is de bron van waarheid
# voor gebruik, en de ID-teller mag nooit terug (ID's worden niet hergebruikt).
BEHOUDEN = [".vor/teller.json", ".vor/log"]

_SHA = re.compile(r"^[0-9a-fA-F]{4,40}$")


class GitFout(RuntimeError):
    """Een git-actie op de brain die niet kon worden uitgevoerd."""


def is_repo(brain: Path) -> bool:
    return (brain / ".git").exists()


def _git(brain: Path) -> list[str]:
    return ["git", "-C", str(brain), "-c", "user.name=Vör", "-c", "user.email=vor@localhost"]


def commit(brain: Path, bericht: str) -> bool:
    """Commit alle wijzigingen. Geeft False als er niets te committen was of git ontbreekt.

    Een echte git-fout wordt niet stil geslikt maar in het logboek gezet; de wijziging gaat dan mee met de
    volgende commit.
    """
    if not is_repo(brain):
        return False
    git = _git(brain)
    try:
        subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
        status = subprocess.run([*git, "status", "--porcelain"], check=True, capture_output=True, text=True)
        if not status.stdout.strip():
            return False
        subprocess.run([*git, "commit", "-q", "-m", bericht], check=True, capture_output=True)
    except OSError:
        return False
    except subprocess.CalledProcessError as e:
        uitleg = (e.stderr or b"").decode("utf-8", "replace").strip()[:300] if isinstance(e.stderr, bytes) else str(e.stderr)[:300]
        try:
            logboek.schrijf(brain, "git-fout", bericht=bericht, fout=uitleg)
        except OSError:
            pass
        return False
    return True


def historie(brain: Path, *, n: int = 20, zoek: str | None = None) -> list[dict]:
    """De laatste `n` commits (nieuwste eerst), eventueel gefilterd op tekst in de boodschap."""
    if not is_repo(brain):
        raise GitFout("de brain is geen git-repo")
    opdracht = [*_git(brain), "log", f"-n{max(1, min(int(n), 500))}", "--format=%h%x09%aI%x09%s", "--no-merges"]
    if zoek:
        opdracht += ["-F", f"--grep={zoek}"]
    uit = subprocess.run(opdracht, capture_output=True, text=True)
    if uit.returncode != 0:
        raise GitFout(uit.stderr.strip() or "git log mislukt")
    rijen = []
    for regel in uit.stdout.splitlines():
        sha, tijd, onderwerp = regel.split("\t", 2)
        rijen.append({"commit": sha, "tijd": tijd, "onderwerp": onderwerp})
    return rijen


def _schoon(brain: Path) -> bool:
    uit = subprocess.run([*_git(brain), "status", "--porcelain"], capture_output=True, text=True)
    return uit.returncode == 0 and not uit.stdout.strip()


def revert_begin(brain: Path, sha: str) -> str:
    """Draai een commit terug in de werkmap en de staging, zonder te committen. Geeft de onderwerpregel.

    Logboek en ID-teller blijven zoals ze zijn. Bij een conflict wordt alles ongedaan gemaakt.
    Aanroepen onder het schrijfslot; daarna `commit()` aanroepen (of `revert_afbreken`).
    """
    if not is_repo(brain):
        raise GitFout("de brain is geen git-repo")
    if not _SHA.match(sha or ""):
        raise GitFout(f"'{sha}' is geen geldige commit")
    git = _git(brain)
    info = subprocess.run([*git, "show", "-s", "--format=%P%x09%s", sha], capture_output=True, text=True)
    if info.returncode != 0:
        raise GitFout(f"commit {sha} bestaat niet in de brain")
    ouders, _, onderwerp = info.stdout.strip("\n").partition("\t")
    if len(ouders.split()) != 1:
        raise GitFout(f"commit {sha} is geen gewone commit (de eerste of een merge) en kan niet worden teruggedraaid")
    if not _schoon(brain):
        raise GitFout("de brain heeft wijzigingen die nog niet zijn gecommit; draai eerst `vor rebuild` of commit ze")
    uit = subprocess.run([*git, "revert", "--no-commit", sha], capture_output=True, text=True)
    if uit.returncode != 0:
        revert_afbreken(brain)
        raise GitFout(f"terugdraaien van {sha} geeft een conflict met latere wijzigingen; draai eerst die terug")
    # Terug naar de stand van vóór de revert voor logboek en teller.
    subprocess.run([*git, "checkout", "HEAD", "--", *BEHOUDEN], capture_output=True)
    return onderwerp


def revert_afbreken(brain: Path) -> None:
    git = _git(brain)
    subprocess.run([*git, "revert", "--abort"], capture_output=True)
    subprocess.run([*git, "reset", "--hard", "-q", "HEAD"], capture_output=True)
