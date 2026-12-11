"""The commands in `~/.local/bin`: symlinks to the console scripts and the scripts of the repo.

`install.sh` makes them once. After a rename (a script or a console script gets a new name) an existing installation would
keep a dangling link, and everything that calls the command (timers, hooks) fails without anyone noticing. So
`vor update` makes them again every time and removes dangling `vor-*` links that point into this repo.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path


def wanted(repo: Path, venv_bin: Path) -> dict[str, Path]:
    """Command name -> what it must point at."""
    scripts = tomllib.loads((repo / "server" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    out = {name: venv_bin / name for name in scripts}
    for path in sorted((repo / "scripts").glob("vor-*")):
        if path.is_file() and path.suffix == "":
            out[path.name] = path
    return out


def ensure(repo: Path, bin_dir: Path | None = None, venv_bin: Path | None = None) -> list[str]:
    """Returns what was made or removed (for the report)."""
    bin_dir = bin_dir or Path.home() / ".local" / "bin"
    venv_bin = venv_bin or Path(sys.executable).parent
    bin_dir.mkdir(parents=True, exist_ok=True)
    done = []
    want = wanted(repo, venv_bin)
    for name, target in want.items():
        link = bin_dir / name
        if link.is_symlink() and link.resolve() == target.resolve() and target.exists():
            continue
        if not target.exists():
            continue
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        done.append(f"linked {name}")
    for link in sorted(bin_dir.glob("vor-*")):
        if link.name in want or not link.is_symlink():
            continue
        if not link.exists() and str(repo) in str(link.readlink()):
            link.unlink()
            done.append(f"removed {link.name} (old name)")
    return done
