"""Git in de brain: één commit per actie (spec §11). Geen remote."""

from __future__ import annotations

import subprocess
from pathlib import Path


def is_repo(brain: Path) -> bool:
    return (brain / ".git").exists()


def commit(brain: Path, bericht: str) -> bool:
    """Commit alle wijzigingen. Geeft False als er niets te committen was of git ontbreekt."""
    if not is_repo(brain):
        return False
    git = ["git", "-C", str(brain), "-c", "user.name=Vör", "-c", "user.email=vor@localhost"]
    try:
        subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
        status = subprocess.run([*git, "status", "--porcelain"], check=True, capture_output=True, text=True)
        if not status.stdout.strip():
            return False
        subprocess.run([*git, "commit", "-q", "-m", bericht], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True
