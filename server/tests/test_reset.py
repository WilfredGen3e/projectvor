"""vor brain-reset: eerst een back-up, dan een lege brain; nooit wissen zonder bevestiging of buiten een brain van Vör."""

import tarfile
from pathlib import Path

import pytest

from vor_mcp import cli, reset
from vor_mcp.wizard import create_brain

REPO = Path(__file__).resolve().parents[2]


def inst_for(tmp_path, brain):
    return {"paths": {"brain": str(brain), "state": str(tmp_path / "state")}}


def test_reset_makes_backup_en_een_lege_brain(tmp_path):
    brain = tmp_path / "brain"
    create_brain(brain, REPO)
    (brain / "knowledge").mkdir(exist_ok=True)
    (brain / "knowledge" / "K-000001.md").write_text("een feit")
    out = reset.reset(inst_for(tmp_path, brain), REPO)
    with tarfile.open(out["backup"]) as tar:
        assert any(n.endswith("K-000001.md") for n in tar.getnames())
    assert not (brain / "knowledge" / "K-000001.md").exists()
    assert (brain / ".vor").is_dir() and (brain / "INDEX.md").exists()
    assert (brain / ".git").is_dir()


def test_reset_refuses_een_map_die_no_brain_is_en_wist_dan_nothing(tmp_path):
    foreign = tmp_path / "documenten"
    foreign.mkdir()
    (foreign / "important.txt").write_text("niet wissen")
    with pytest.raises(reset.ResetError, match="geen brain"):
        reset.reset(inst_for(tmp_path, foreign), REPO)
    assert (foreign / "important.txt").exists()


def test_cli_wist_nothing_without_bevestiging(tmp_path, capsys, monkeypatch):
    brain = tmp_path / "brain"
    create_brain(brain, REPO)
    (brain / "knowledge").mkdir(exist_ok=True)
    (brain / "knowledge" / "K-000001.md").write_text("een feit")
    cfg = tmp_path / "vor.yaml"
    cfg.write_text(f"naam: Test\npaden:\n  brain: {brain}\n  staat: {tmp_path / 'state'}\n  runtime: {tmp_path / 'rt'}\n")
    code = cli.main(["--config", str(cfg), "brain-reset"])
    assert code == 1 and (brain / "knowledge" / "K-000001.md").exists()
    assert "clear-alles" in capsys.readouterr().err
