"""Git in the brain: one commit per action (spec §11). No remote.

Besides committing: viewing the history and reverting a commit (`vor brain log`, `vor brain revert`).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import log

# Files that must never be reverted by a revert: the log is the source of truth
# for usage, and the ID counter must never go back (IDs are not reused).
KEPT = [".vor/counter.json", ".vor/log"]

_SHA = re.compile(r"^[0-9a-fA-F]{4,40}$")


class GitError(RuntimeError):
    """A git action on the brain that could not be carried out."""


def is_repo(brain: Path) -> bool:
    return (brain / ".git").exists()


def _git(brain: Path) -> list[str]:
    return ["git", "-C", str(brain), "-c", "user.name=Vör", "-c", "user.email=vor@localhost"]


def commit(brain: Path, message: str) -> bool:
    """Commit all changes. Returns False if there was nothing to commit or git is missing.

    A real git error is not swallowed silently but written to the log; the change then goes along with the
    next commit.
    """
    if not is_repo(brain):
        return False
    git = _git(brain)
    try:
        subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
        status = subprocess.run([*git, "status", "--porcelain"], check=True, capture_output=True, text=True)
        if not status.stdout.strip():
            return False
        subprocess.run([*git, "commit", "-q", "-m", message], check=True, capture_output=True)
    except OSError:
        return False
    except subprocess.CalledProcessError as e:
        explanation = (e.stderr or b"").decode("utf-8", "replace").strip()[:300] if isinstance(e.stderr, bytes) else str(e.stderr)[:300]
        try:
            log.write(brain, "git-error", message=message, error=explanation)
        except OSError:
            pass
        return False
    return True


def history(brain: Path, *, n: int = 20, search: str | None = None) -> list[dict]:
    """The latest `n` commits (newest first), optionally filtered on text in the message."""
    if not is_repo(brain):
        raise GitError("the brain is not a git repo")
    instruction = [*_git(brain), "log", f"-n{max(1, min(int(n), 500))}", "--format=%h%x09%aI%x09%s", "--no-merges"]
    if search:
        instruction += ["-F", f"--grep={search}"]
    out = subprocess.run(instruction, capture_output=True, text=True)
    if out.returncode != 0:
        raise GitError(out.stderr.strip() or "git log failed")
    rows = []
    for line in out.stdout.splitlines():
        sha, time, topic = line.split("\t", 2)
        rows.append({"commit": sha, "time": time, "topic": topic})
    return rows


def _clean(brain: Path) -> bool:
    out = subprocess.run([*_git(brain), "status", "--porcelain"], capture_output=True, text=True)
    return out.returncode == 0 and not out.stdout.strip()


def revert_begin(brain: Path, sha: str) -> str:
    """Revert a commit in the working tree and the staging area, without committing. Returns the subject line.

    Log and ID counter stay as they are. On a conflict everything is undone.
    Call under the write lock; then call `commit()` (or `revert_abort`).
    """
    if not is_repo(brain):
        raise GitError("the brain is not a git repo")
    if not _SHA.match(sha or ""):
        raise GitError(f"'{sha}' is not a valid commit")
    git = _git(brain)
    info = subprocess.run([*git, "show", "-s", "--format=%P%x09%s", sha], capture_output=True, text=True)
    if info.returncode != 0:
        raise GitError(f"commit {sha} does not exist in the brain")
    parents, _, topic = info.stdout.strip("\n").partition("\t")
    if len(parents.split()) != 1:
        raise GitError(f"commit {sha} is not a regular commit (the first one or a merge) and cannot be reverted")
    if not _clean(brain):
        raise GitError("the brain has changes that have not been committed; run `vor rebuild` first or commit them")
    out = subprocess.run([*git, "revert", "--no-commit", sha], capture_output=True, text=True)
    if out.returncode != 0:
        revert_abort(brain)
        raise GitError(f"reverting {sha} conflicts with later changes; revert those first")
    # Back to the state from before the revert for log and counter.
    subprocess.run([*git, "checkout", "HEAD", "--", *KEPT], capture_output=True)
    return topic


def revert_abort(brain: Path) -> None:
    git = _git(brain)
    subprocess.run([*git, "revert", "--abort"], capture_output=True)
    subprocess.run([*git, "reset", "--hard", "-q", "HEAD"], capture_output=True)
