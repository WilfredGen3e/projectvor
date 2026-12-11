"""`vor brain log` and `vor brain revert`: reverting a commit without losing the log or ID counter."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vor_mcp import git_brain
from vor_mcp.memory import Memory, MemoryFault

REPO = Path(__file__).resolve().parents[2]
FIRST = "The VM disks of the cluster are on an NFS share on an old PC."
TWEEDE = "The mail server backups run every night at three o'clock via rsync."


@pytest.fixture
def brain(tmp_path):
    path = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", path)
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    return path


@pytest.fixture
def g(brain):
    memory = Memory(brain)
    memory.remember(FIRST, scope="homelab")
    memory.remember("The router runs OpenWrt and sits in the hallway next to the meter cupboard.", scope="homelab")
    yield memory
    memory.close()


def test_log_shows_newest_first_and_filters(g):
    g.remember(TWEEDE, scope="homelab")
    rows = git_brain.history(g.brain)
    assert rows[0]["topic"] == "vor: new K-000003"
    assert [r["topic"] for r in git_brain.history(g.brain, search="K-000002")] == ["vor: new K-000002"]


def test_revert_reaches_note_drop_but_keeps_counter_and_log(g):
    g.remember(TWEEDE, scope="homelab")
    sha = git_brain.history(g.brain, n=1)[0]["commit"]
    r = g.revert(sha)
    assert r["status"] == "reverted"
    assert not list((g.brain / "knowledge").glob("K-000003-*.md"))
    assert list((g.brain / "knowledge").glob("K-000001-*.md"))
    # The ID is never reused.
    assert json.loads((g.brain / ".vor" / "counter.json").read_text())["K"] == 3
    assert g.remember("The cluster has three nodes with 64 GB of memory each.", scope="homelab")["id"] == "K-000004"
    # The log also keeps the reverted action, plus the revert itself.
    actions = [json.loads(x)["action"] for f in (g.brain / ".vor" / "log").glob("*.jsonl") for x in f.read_text().splitlines()]
    assert "revert" in actions and actions.count("creation") == 4
    # The index is right and the history stays.
    assert "rsync" not in str(g.search("rsync"))
    assert any(x["topic"].startswith("vor: revert") for x in git_brain.history(g.brain))


def test_dry_run_changes_nothing(g):
    g.remember(TWEEDE, scope="homelab")
    sha = git_brain.history(g.brain, n=1)[0]["commit"]
    assert g.revert(sha, dry=True)["status"] == "dry"
    assert list((g.brain / "knowledge").glob("K-000003-*.md"))
    assert git_brain._clean(g.brain)


def test_foute_entry_and_conflict(g):
    with pytest.raises(MemoryFault, match="not a valid commit"):
        g.revert("; rm -rf")
    with pytest.raises(MemoryFault, match="does not exist"):
        g.revert("deadbeef")
    # Reverting the first commit of a note after a later one changes it gives a conflict and leaves everything intact.
    old = git_brain.history(g.brain, n=1)[0]["commit"]
    g.confirm("K-000002", explicit=True)
    with pytest.raises(MemoryFault, match="conflict"):
        g.revert(old)
    assert git_brain._clean(g.brain)
    assert list((g.brain / "knowledge").glob("K-000002-*.md"))


def test_first_commit_can_not(g):
    first = git_brain.history(g.brain, n=10)[-1]["commit"]
    with pytest.raises(MemoryFault, match="not a regular commit"):
        g.revert(first)


def test_uncommitted_changes_block(g):
    (g.brain / "knowledge" / "resolve.md").write_text("handwerk", encoding="utf-8")
    with pytest.raises(MemoryFault, match="not been committed"):
        g.revert(git_brain.history(g.brain, n=1)[0]["commit"])
