"""Nightly export of the brain as .tar.gz (PRD F-26). Keeps the last seven."""

from __future__ import annotations

import os
import tarfile
from datetime import datetime
from pathlib import Path

# Derived or internal: does not belong in the export.
SKIP = {".git", "index.db", "write.lock"}


def _filter(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    parts = Path(info.name).parts
    if any(d in SKIP for d in parts) or info.name.endswith(".tmp"):
        return None
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def create_export(brain: Path, target_dir: Path, *, store: int = 7, now: datetime | None = None) -> Path:
    now = now or datetime.now()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"vor-brain-{now:%Y-%m-%d}.tar.gz"
    temporary = target.with_name(target.name + ".tmp")
    old_umask = os.umask(0o027)
    try:
        with tarfile.open(temporary, "w:gz") as tar:
            tar.add(brain, arcname="vor-brain", filter=_filter)
        temporary.chmod(0o640)
        os.replace(temporary, target)
    finally:
        os.umask(old_umask)
    for old in sorted(target_dir.glob("vor-brain-*.tar.gz"))[:-store]:
        old.unlink()
    return target


def exports(target_dir: Path) -> list[Path]:
    return sorted(target_dir.glob("vor-brain-*.tar.gz"), reverse=True) if target_dir.is_dir() else []
