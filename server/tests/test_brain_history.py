"""`vor brain log` en `vor brain revert`: een commit terugdraaien zonder logboek of ID-teller te verliezen."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vor_mcp import git_brain
from vor_mcp.memory import Memory, MemoryFault

REPO = Path(__file__).resolve().parents[2]
FIRST = "De VM-disks van het cluster staan op een NFS-share van een oude pc."
TWEEDE = "De back-ups van de mailserver draaien elke nacht om drie uur via rsync."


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
    memory.remember("De router draait OpenWrt en staat in de gang naast de meterkast.", scope="homelab")
    yield memory
    memory.close()


def test_log_shows_newest_eerst_en_filtert(g):
    g.remember(TWEEDE, scope="homelab")
    rows = git_brain.history(g.brain)
    assert rows[0]["topic"] == "vor: nieuw K-000003"
    assert [r["topic"] for r in git_brain.history(g.brain, search="K-000002")] == ["vor: nieuw K-000002"]


def test_revert_haalt_note_drop_maar_behoudt_counter_en_log(g):
    g.remember(TWEEDE, scope="homelab")
    sha = git_brain.history(g.brain, n=1)[0]["commit"]
    r = g.revert(sha)
    assert r["status"] == "reverted"
    assert not list((g.brain / "knowledge").glob("K-000003-*.md"))
    assert list((g.brain / "knowledge").glob("K-000001-*.md"))
    # Het ID wordt nooit hergebruikt.
    assert json.loads((g.brain / ".vor" / "counter.json").read_text())["K"] == 3
    assert g.remember("Het cluster heeft drie nodes met elk 64 GB werkgeheugen.", scope="homelab")["id"] == "K-000004"
    # Het logboek bewaart ook de teruggedraaide actie, plus de revert zelf.
    actions = [json.loads(x)["action"] for f in (g.brain / ".vor" / "log").glob("*.jsonl") for x in f.read_text().splitlines()]
    assert "revert" in actions and actions.count("creation") == 4
    # De index klopt en de historie blijft.
    assert "rsync" not in str(g.search("rsync"))
    assert any(x["topic"].startswith("vor: revert") for x in git_brain.history(g.brain))


def test_dry_run_verandert_nothing(g):
    g.remember(TWEEDE, scope="homelab")
    sha = git_brain.history(g.brain, n=1)[0]["commit"]
    assert g.revert(sha, dry=True)["status"] == "dry"
    assert list((g.brain / "knowledge").glob("K-000003-*.md"))
    assert git_brain._clean(g.brain)


def test_foute_entry_en_conflict(g):
    with pytest.raises(MemoryFault, match="geen geldige commit"):
        g.revert("; rm -rf")
    with pytest.raises(MemoryFault, match="bestaat niet"):
        g.revert("deadbeef")
    # De eerste commit van een notitie terugdraaien nadat een latere hem wijzigt, geeft een conflict en laat alles heel.
    old = git_brain.history(g.brain, n=1)[0]["commit"]
    g.confirm("K-000002", explicit=True)
    with pytest.raises(MemoryFault, match="conflict"):
        g.revert(old)
    assert git_brain._clean(g.brain)
    assert list((g.brain / "knowledge").glob("K-000002-*.md"))


def test_first_commit_can_not(g):
    first = git_brain.history(g.brain, n=10)[-1]["commit"]
    with pytest.raises(MemoryFault, match="geen gewone commit"):
        g.revert(first)


def test_ongecommitte_changes_blokkeren(g):
    (g.brain / "knowledge" / "resolve.md").write_text("handwerk", encoding="utf-8")
    with pytest.raises(MemoryFault, match="niet zijn gecommit"):
        g.revert(git_brain.history(g.brain, n=1)[0]["commit"])
