"""`vor brain log` en `vor brain revert`: een commit terugdraaien zonder logboek of ID-teller te verliezen."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vor_mcp import git_brain
from vor_mcp.geheugen import Geheugen, GeheugenFout

REPO = Path(__file__).resolve().parents[2]
EERSTE = "De VM-disks van het cluster staan op een NFS-share van een oude pc."
TWEEDE = "De back-ups van de mailserver draaien elke nacht om drie uur via rsync."


@pytest.fixture
def brain(tmp_path):
    pad = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", pad)
    subprocess.run(["git", "-C", str(pad), "init", "-q"], check=True)
    return pad


@pytest.fixture
def g(brain):
    geheugen = Geheugen(brain)
    geheugen.onthoud(EERSTE, kader="homelab")
    geheugen.onthoud("De router draait OpenWrt en staat in de gang naast de meterkast.", kader="homelab")
    yield geheugen
    geheugen.sluit()


def test_log_toont_nieuwste_eerst_en_filtert(g):
    g.onthoud(TWEEDE, kader="homelab")
    rijen = git_brain.historie(g.brain)
    assert rijen[0]["onderwerp"] == "vor: nieuw K-000003"
    assert [r["onderwerp"] for r in git_brain.historie(g.brain, zoek="K-000002")] == ["vor: nieuw K-000002"]


def test_revert_haalt_notitie_weg_maar_behoudt_teller_en_logboek(g):
    g.onthoud(TWEEDE, kader="homelab")
    sha = git_brain.historie(g.brain, n=1)[0]["commit"]
    r = g.revert(sha)
    assert r["status"] == "teruggedraaid"
    assert not list((g.brain / "kennis").glob("K-000003-*.md"))
    assert list((g.brain / "kennis").glob("K-000001-*.md"))
    # Het ID wordt nooit hergebruikt.
    assert json.loads((g.brain / ".vor" / "teller.json").read_text())["K"] == 3
    assert g.onthoud("Het cluster heeft drie nodes met elk 64 GB werkgeheugen.", kader="homelab")["id"] == "K-000004"
    # Het logboek bewaart ook de teruggedraaide actie, plus de revert zelf.
    acties = [json.loads(x)["actie"] for f in (g.brain / ".vor" / "log").glob("*.jsonl") for x in f.read_text().splitlines()]
    assert "revert" in acties and acties.count("aanmaak") == 4
    # De index klopt en de historie blijft.
    assert "rsync" not in str(g.zoek("rsync"))
    assert any(x["onderwerp"].startswith("vor: revert") for x in git_brain.historie(g.brain))


def test_dry_run_verandert_niets(g):
    g.onthoud(TWEEDE, kader="homelab")
    sha = git_brain.historie(g.brain, n=1)[0]["commit"]
    assert g.revert(sha, droog=True)["status"] == "droog"
    assert list((g.brain / "kennis").glob("K-000003-*.md"))
    assert git_brain._schoon(g.brain)


def test_foute_invoer_en_conflict(g):
    with pytest.raises(GeheugenFout, match="geen geldige commit"):
        g.revert("; rm -rf")
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        g.revert("deadbeef")
    # De eerste commit van een notitie terugdraaien nadat een latere hem wijzigt, geeft een conflict en laat alles heel.
    oud = git_brain.historie(g.brain, n=1)[0]["commit"]
    g.bevestig("K-000002", expliciet=True)
    with pytest.raises(GeheugenFout, match="conflict"):
        g.revert(oud)
    assert git_brain._schoon(g.brain)
    assert list((g.brain / "kennis").glob("K-000002-*.md"))


def test_eerste_commit_kan_niet(g):
    eerste = git_brain.historie(g.brain, n=10)[-1]["commit"]
    with pytest.raises(GeheugenFout, match="geen gewone commit"):
        g.revert(eerste)


def test_ongecommitte_wijzigingen_blokkeren(g):
    (g.brain / "kennis" / "los.md").write_text("handwerk", encoding="utf-8")
    with pytest.raises(GeheugenFout, match="niet zijn gecommit"):
        g.revert(git_brain.historie(g.brain, n=1)[0]["commit"])
