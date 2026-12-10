"""`vor brain-reset` (F-37): een schone start voor de productiestart, altijd na een back-up.

Het wist de brain (notities, dagboek, inbox, git-geschiedenis) en zet de lege brain uit `brain-template` terug. De back-up
komt als `.tar.gz` in `<staat>/brain-backups/` en wordt nooit automatisch opgeruimd. Het model kan dit niet aanroepen (deny).
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from . import export, wizard


class ResetFout(RuntimeError):
    pass


def reset(inst: dict, repo: Path, *, ook_sessies: bool = False, nu: datetime | None = None) -> dict:
    brain = Path(inst["paden"]["brain"])
    staat = Path(inst["paden"]["staat"])
    if not (repo / "brain-template").is_dir():
        raise ResetFout(f"{repo / 'brain-template'} ontbreekt")
    if not brain.is_dir() or not (brain / ".vor").is_dir():
        raise ResetFout(f"{brain} is geen brain van Vör (geen .vor); niets gewist")
    nu = nu or datetime.now()
    map_ = staat / "brain-backups"
    backup = export.maak_export(brain, map_, bewaar=10_000, nu=nu)
    if not backup.is_file() or backup.stat().st_size == 0:
        raise ResetFout("de back-up is mislukt; niets gewist")
    for kind in brain.iterdir():
        if kind.is_dir() and not kind.is_symlink():
            shutil.rmtree(kind)
        else:
            kind.unlink()
    wizard.maak_brain(brain, repo)
    gewist = []
    if ook_sessies:
        for pad in (staat / "sessies.json", staat / "avondvraag.json"):
            if pad.exists():
                pad.unlink()
                gewist.append(pad.name)
        kennis = Path.home() / ".local" / "state" / "vor" / "kennis-per-vraag"
        if kennis.is_dir():
            shutil.rmtree(kennis)
            gewist.append("kennis-per-vraag")
    return {"backup": str(backup), "ook_gewist": gewist}
