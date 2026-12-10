"""`vor praat`: Claude Code in de werkmap, met de omgeving van Vör; opties gaan door, elders niet."""

import pytest

from vor_mcp import cli


@pytest.fixture
def inst(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    (runtime / "mods" / "vor-meter").mkdir(parents=True)
    (runtime / "CLAUDE.md").write_text("x")
    monkeypatch.setattr(cli.shutil, "which", lambda n: "/bin/sh")
    return {"paden": {"runtime": str(runtime), "brain": "/srv/brein"}}


def test_start_in_de_werkmap_met_de_omgeving_van_vor(inst):
    claude, argv, env, map_ = cli.praat_opdracht(inst, ["-c"], {"PATH": "/usr/bin"})
    assert argv == [claude, "-c"] and map_ == inst["paden"]["runtime"]
    assert env["VOR_BRAIN"] == "/srv/brein" and env["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
    assert env["CLAUDE_CODE_PLUGIN_DIRS"].endswith("mods/vor-meter") and env["PATH"].endswith(":/usr/bin")


def test_niet_klaargezette_werkmap(tmp_path):
    with pytest.raises(FileNotFoundError, match="vor apply"):
        cli.praat_opdracht({"paden": {"runtime": str(tmp_path), "brain": "x"}}, [], {})


def test_onbekende_opties_bij_andere_commandos_blijven_een_fout(capsys):
    with pytest.raises(SystemExit):
        cli.main(["over", "--onzin"])
    assert "onbekende opties" in capsys.readouterr().err
