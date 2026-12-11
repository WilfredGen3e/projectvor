"""Engelse commando's, acties en vlaggen zijn de officiële namen; de Nederlandse blijven als alias werken."""

import shutil
import subprocess
from pathlib import Path

import pytest

from vor_mcp.cli import ACTIE_NAMEN, COMMANDO_NAMEN, main
from vor_mcp.geheugen import Geheugen

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def brain(tmp_path):
    pad = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", pad)
    subprocess.run(["git", "-C", str(pad), "init", "-q"], check=True)
    g = Geheugen(pad)
    g.onthoud("De VM-disks van het cluster staan op een NFS-share van een oude pc.", kader="homelab")
    g.sluit()
    return pad


def uitvoer(capsys, brain, *args):
    code = main(["--brain", str(brain), *args])
    return code, capsys.readouterr().out


@pytest.mark.parametrize("en,nl", [("search", "zoek"), ("read", "lees")])
def test_zoeken_en_lezen_in_beide_talen(capsys, brain, en, nl):
    arg = ["NFS"] if en == "search" else ["K-000001"]
    assert uitvoer(capsys, brain, en, *arg) == uitvoer(capsys, brain, nl, *arg)


def test_acties_in_beide_talen(capsys, brain):
    assert uitvoer(capsys, brain, "inbox", "list") == uitvoer(capsys, brain, "inbox", "lijst")
    assert uitvoer(capsys, brain, "conflicts", "--json") == uitvoer(capsys, brain, "conflicten", "--json")
    assert uitvoer(capsys, brain, "duplicates") == uitvoer(capsys, brain, "dubbelen")


def test_vlaggen_in_beide_talen(capsys, brain):
    code, uit = uitvoer(capsys, brain, "forget", "K-000001", "--reason", "test")
    assert code == 0
    code, uit = uitvoer(capsys, brain, "vergeet", "K-000001", "--reden", "nog een keer")
    assert code in (0, 2)  # al gearchiveerd: mag een nette fout zijn, geen argparse-fout


def test_alle_namen_zijn_unieke_overzetting():
    assert len(set(COMMANDO_NAMEN.values())) == len(COMMANDO_NAMEN)
    for vertaling in ACTIE_NAMEN.values():
        assert len(set(vertaling.values())) == len(vertaling)


def test_help_toont_engels_en_oude_naam(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    uit = capsys.readouterr().out
    assert "sleep (slaapfase)" in uit and "search (zoek)" in uit
