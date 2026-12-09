"""Nachtelijke export van de brain als .tar.gz (PRD F-26). Bewaart de laatste zeven."""

from __future__ import annotations

import os
import tarfile
from datetime import datetime
from pathlib import Path

# Afgeleid of intern: hoort niet in de export.
OVERSLAAN = {".git", "index.db", "schrijf.lock"}


def _filter(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    delen = Path(info.name).parts
    if any(d in OVERSLAAN for d in delen) or info.name.endswith(".tmp"):
        return None
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def maak_export(brain: Path, doelmap: Path, *, bewaar: int = 7, nu: datetime | None = None) -> Path:
    nu = nu or datetime.now()
    doelmap.mkdir(parents=True, exist_ok=True)
    doel = doelmap / f"vor-brain-{nu:%Y-%m-%d}.tar.gz"
    tijdelijk = doel.with_name(doel.name + ".tmp")
    oud_umask = os.umask(0o027)
    try:
        with tarfile.open(tijdelijk, "w:gz") as tar:
            tar.add(brain, arcname="vor-brain", filter=_filter)
        tijdelijk.chmod(0o640)
        os.replace(tijdelijk, doel)
    finally:
        os.umask(oud_umask)
    for oud in sorted(doelmap.glob("vor-brain-*.tar.gz"))[:-bewaar]:
        oud.unlink()
    return doel


def exports(doelmap: Path) -> list[Path]:
    return sorted(doelmap.glob("vor-brain-*.tar.gz"), reverse=True) if doelmap.is_dir() else []
