"""vor brain-reset: eerst een back-up, dan een lege brain; nooit wissen zonder bevestiging of buiten een brain van Vör."""

import tarfile
from pathlib import Path

import pytest

from vor_mcp import cli, reset
from vor_mcp.wizard import maak_brain

REPO = Path(__file__).resolve().parents[2]


def inst_voor(tmp_path, brain):
    return {"paden": {"brain": str(brain), "staat": str(tmp_path / "staat")}}


def test_reset_maakt_backup_en_een_lege_brain(tmp_path):
    brain = tmp_path / "brain"
    maak_brain(brain, REPO)
    (brain / "kennis").mkdir(exist_ok=True)
    (brain / "kennis" / "K-000001.md").write_text("een feit")
    uit = reset.reset(inst_voor(tmp_path, brain), REPO)
    with tarfile.open(uit["backup"]) as tar:
        assert any(n.endswith("K-000001.md") for n in tar.getnames())
    assert not (brain / "kennis" / "K-000001.md").exists()
    assert (brain / ".vor").is_dir() and (brain / "INDEX.md").exists()
    assert (brain / ".git").is_dir()


def test_reset_weigert_een_map_die_geen_brain_is_en_wist_dan_niets(tmp_path):
    vreemd = tmp_path / "documenten"
    vreemd.mkdir()
    (vreemd / "belangrijk.txt").write_text("niet wissen")
    with pytest.raises(reset.ResetFout, match="geen brain"):
        reset.reset(inst_voor(tmp_path, vreemd), REPO)
    assert (vreemd / "belangrijk.txt").exists()


def test_cli_wist_niets_zonder_bevestiging(tmp_path, capsys, monkeypatch):
    brain = tmp_path / "brain"
    maak_brain(brain, REPO)
    (brain / "kennis").mkdir(exist_ok=True)
    (brain / "kennis" / "K-000001.md").write_text("een feit")
    cfg = tmp_path / "vor.yaml"
    cfg.write_text(f"naam: Test\npaden:\n  brain: {brain}\n  staat: {tmp_path / 'staat'}\n  runtime: {tmp_path / 'rt'}\n")
    code = cli.main(["--config", str(cfg), "brain-reset"])
    assert code == 1 and (brain / "kennis" / "K-000001.md").exists()
    assert "wis-alles" in capsys.readouterr().err
