"""`vor brain-reset` (F-37): a clean start for going into production, always after a backup.

It erases the brain (notes, journal, inbox, git history) and restores the empty brain from `brain-template`. The backup
goes into `<state>/brain-backups/` as `.tar.gz` and is never cleaned up automatically. The model cannot call this (deny).
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from . import export, wizard


class ResetError(RuntimeError):
    pass


def reset(inst: dict, repo: Path, *, also_sessions: bool = False, now: datetime | None = None) -> dict:
    brain = Path(inst["paths"]["brain"])
    state = Path(inst["paths"]["state"])
    if not (repo / "brain-template").is_dir():
        raise ResetError(f"{repo / 'brain-template'} is missing")
    if not brain.is_dir() or not (brain / ".vor").is_dir():
        raise ResetError(f"{brain} is not a Vör brain (no .vor); nothing erased")
    now = now or datetime.now()
    dir_ = state / "brain-backups"
    backup = export.create_export(brain, dir_, store=10_000, now=now)
    if not backup.is_file() or backup.stat().st_size == 0:
        raise ResetError("the backup failed; nothing erased")
    for kind in brain.iterdir():
        if kind.is_dir() and not kind.is_symlink():
            shutil.rmtree(kind)
        else:
            kind.unlink()
    wizard.create_brain(brain, repo)
    erased = []
    if also_sessions:
        for path in (state / "sessions.json", state / "evening-question.json"):
            if path.exists():
                path.unlink()
                erased.append(path.name)
        knowledge = Path.home() / ".local" / "state" / "vor" / "knowledge-per-query"
        if knowledge.is_dir():
            shutil.rmtree(knowledge)
            erased.append("knowledge-per-query")
    return {"backup": str(backup), "also_erased": erased}
