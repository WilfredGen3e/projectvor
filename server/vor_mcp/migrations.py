"""Migrations for `vor.yaml` and the brain (F-37). `vor update` runs them with the new code, before `vor apply`.

- One version number, `version` in `vor.yaml` (missing = 1). Every migration belongs to the number that applies after it.
- First a backup (vor.yaml, and for a brain migration also the brain), only then change.
- Every migration must be safe to run twice: a new installation also starts at 1.
- `vor update --back` restores the `vor.yaml` from before the migration. The brain backup stays.

A new migration: add it at the bottom of `MIGRATIONS` and write a test for it.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from . import export, git_brain, settings, update


@dataclass(frozen=True)
class Migration:
    to_version: int
    description: str
    yaml: Callable[[dict], dict] | None = None        # receives the raw content of vor.yaml
    brain: Callable[[Path], None] | None = None


MIGRATIONS: list[Migration] = []


class MigrationError(RuntimeError):
    pass


def _register() -> Path:
    return update.state_map() / "migration.json"


def forget_register() -> None:
    _register().unlink(missing_ok=True)


def migrate(config: Path, *, migrations: list[Migration] | None = None, now: datetime | None = None) -> list[str]:
    """Run what has not been done yet. Returns the descriptions (empty = nothing to do)."""
    migrations = MIGRATIONS if migrations is None else migrations
    target = max([m.to_version for m in migrations], default=1)
    if not config.exists():
        return []
    raw = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
    version = raw.get("version", 1)
    if not isinstance(version, int) or version < 1:
        raise MigrationError("version in vor.yaml must be an integer from 1")
    if version > target:
        raise MigrationError(f"vor.yaml is version {version}, this Vör knows up to {target}; update first with `vor update`")
    needed = sorted((m for m in migrations if m.to_version > version), key=lambda m: m.to_version)
    if not needed:
        return []

    inst = settings.supplement(raw)
    now = now or datetime.now()
    dir_ = Path(inst["paths"]["state"]) / "migration-backups"
    dir_.mkdir(parents=True, exist_ok=True)
    reserve = dir_ / f"vor.yaml.v{version}-{now:%Y%m%d-%H%M%S}"
    shutil.copy2(config, reserve)
    brain = Path(inst["paths"]["brain"])
    if any(m.brain for m in needed):
        if not export.create_export(brain, dir_, store=10_000, now=now).is_file():
            raise MigrationError("the brain backup failed; nothing changed")

    new = dict(raw)
    for m in needed:
        if m.yaml:
            new = m.yaml(new)
        if m.brain:
            m.brain(brain)
            git_brain.commit(brain, f"vor: migration to version {m.to_version}")
    new["version"] = target
    errors = settings.check(settings.supplement(new))
    if errors:
        raise MigrationError(f"vor.yaml is not valid after the migration: {'; '.join(errors)}. Not saved.")
    config.write_text("# vor.yaml — updated by a migration; the previous version is in " + str(reserve) + "\n"
                      + yaml.safe_dump(new, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    _register().parent.mkdir(parents=True, exist_ok=True)
    _register().write_text(json.dumps({"config": str(config), "backup": str(reserve)}), encoding="utf-8")
    return [m.description for m in needed]


def run_back() -> bool:
    """For `vor update --back`: restore the vor.yaml from before the latest migration."""
    try:
        data = json.loads(_register().read_text(encoding="utf-8"))
        shutil.copy2(data["backup"], data["config"])
    except (OSError, ValueError, KeyError):
        return False
    forget_register()
    return True
