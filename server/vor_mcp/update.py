"""`vor update`: update Vör from the repo on GitHub.

- `vor update --check` only fetches (git fetch) and writes the status for the admin page.
- `vor update` updates: only fast-forward on `main`, only without local changes. Then reinstall the
  Python package, `vor apply` and `vor check`.
- `vor update --back` goes back to the version from before the latest update.

`vor units` installs systemd units (at the end of `vor update`, with `sudo -n`). Nginx and system packages
need root; `vor update` does not do those: it does report what has changed.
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

BRANCH = "main"
# Files installed outside the repo that must be redone by hand (as root) after a change
# (the systemd units go by themselves: `vor units`).
ROOT_FILES = {
    "deploy/nginx/": "adjust /etc/nginx/sites-available/vor (see deploy/nginx/vor.conf) and: sudo systemctl reload nginx",
    "deploy/lxc-within.sh": "look at the change in deploy/lxc-within.sh; a package may have been added",
}


class UpdateError(RuntimeError):
    pass


def state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    return base / "vor"


def status_path() -> Path:
    return state_dir() / "update.json"


def _git(repo: Path, *args: str, check: bool = True) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(f"git {' '.join(args)}: {e}") from e
    if check and r.returncode != 0:
        raise UpdateError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


@dataclass
class Version:
    package: str
    commit: str
    date: str
    branch: str
    clean: bool

    @property
    def text(self) -> str:
        return f"{self.package} ({self.commit}, {self.date})"


def current_version(repo: Path) -> Version:
    if not (repo / ".git").exists():
        return Version(__version__, "unknown", "", "", True)
    commit = _git(repo, "rev-parse", "--short", "HEAD")
    date = _git(repo, "log", "-1", "--format=%cd", "--date=format:%d-%m-%Y")
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    clean = _git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    return Version(__version__, commit, date, branch, clean)


@dataclass
class Status:
    version: Version
    behind: int = 0
    new: list[str] = field(default_factory=list)
    checked: str = ""
    error: str | None = None

    def if_dict(self) -> dict:
        return {
            "version": self.version.text,
            "commit": self.version.commit,
            "behind": self.behind,
            "new": self.new,
            "checked": self.checked,
            "error": self.error,
        }


def check(repo: Path, *, fetch: bool = True, write: bool = True) -> Status:
    """Check whether a newer version is on GitHub. Changes nothing in the working copy."""
    status = Status(current_version(repo), checked=datetime.now().astimezone().isoformat(timespec="minutes"))
    try:
        if fetch:
            _git(repo, "fetch", "--quiet", "origin", f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}")
        status.behind = int(_git(repo, "rev-list", "--count", f"HEAD..origin/{BRANCH}") or 0)
        if status.behind:
            # Only the titles of merges and commits on main, newest first; at most ten.
            log = _git(repo, "log", "--first-parent", "--format=%s", f"HEAD..origin/{BRANCH}", "-n", "10")
            status.new = [r for r in log.splitlines() if r.strip()]
    except UpdateError as e:
        status.error = str(e)
    if write:
        path = status_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(status.if_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return status


def last_status() -> dict | None:
    try:
        return json.loads(status_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _install(repo: Path) -> None:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-e", str(repo / "server")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise UpdateError(f"pip install failed: {(r.stderr or r.stdout).strip()[-500:]}")
    from . import links

    links.ensure(repo)


@dataclass
class Result:
    from_id: str
    to_id: str
    titles: list[str]
    changed: list[str]
    root_actions: list[str]


def _root_actions(changed: list[str]) -> list[str]:
    actions = []
    for prefix, action in ROOT_FILES.items():
        if any(p.startswith(prefix) for p in changed):
            actions.append(action)
    return actions


def work_update(repo: Path, *, install=_install) -> Result:
    """Fast-forward to origin/main and reinstall. Raises UpdateError if that cannot be done safely."""
    v = current_version(repo)
    if v.branch != BRANCH:
        raise UpdateError(f"the repo is on branch '{v.branch}', not on {BRANCH}; updating is only possible from {BRANCH}")
    if not v.clean:
        raise UpdateError("there are local changes in the repo; they are not overwritten "
                         "(look at them with: git -C ~/vor status)")
    status = check(repo, write=False)
    if status.error:
        raise UpdateError(status.error)
    if status.behind == 0:
        check(repo, fetch=False)
        return Result(v.commit, v.commit, [], [], [])
    from_id = _git(repo, "rev-parse", "HEAD")
    changed = _git(repo, "diff", "--name-only", f"HEAD..origin/{BRANCH}").splitlines()
    _git(repo, "merge", "--ff-only", "--quiet", f"origin/{BRANCH}")
    path = state_dir() / "prior-version"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(from_id + "\n", encoding="utf-8")
    (state_dir() / "migration.json").unlink(missing_ok=True)   # only the migration of this update can be reverted
    try:
        install(repo)
    except UpdateError:
        _git(repo, "reset", "--hard", "--quiet", from_id)
        raise
    to_id = _git(repo, "rev-parse", "--short", "HEAD")
    check(repo, fetch=False)
    return Result(from_id[:7], to_id, status.new, changed, _root_actions(changed))


def back(repo: Path, *, install=_install) -> Result:
    """Go back to the version from before the latest `vor update`."""
    path = state_dir() / "prior-version"
    if not path.exists():
        raise UpdateError("no previous version is known; no update has been done with `vor update` yet")
    prior = path.read_text(encoding="utf-8").strip()
    v = current_version(repo)
    if not v.clean:
        raise UpdateError("there are local changes in the repo; clean up first")
    changed = _git(repo, "diff", "--name-only", f"{prior}..HEAD").splitlines()
    _git(repo, "reset", "--hard", "--quiet", prior)
    install(repo)
    path.unlink()
    check(repo, fetch=False)
    return Result(v.commit, prior[:7], [], changed, _root_actions(changed))
