"""`vor chat`: Claude Code in the workdir, with Vör's environment; options pass through, elsewhere not."""

import shutil

import pytest

from vor_mcp import cli


@pytest.fixture
def inst(tmp_path, monkeypatch):
    runtime = tmp_path / "runtime"
    (runtime / "mods" / "vor-meter").mkdir(parents=True)
    (runtime / "CLAUDE.md").write_text("x")
    monkeypatch.setattr(shutil, "which", lambda n: "/bin/sh")
    return {"paths": {"runtime": str(runtime), "brain": "/srv/brein"}}


def test_start_in_the_workdir_with_the_environment_of_vor(inst):
    claude, argv, env, dir_ = cli.chat_instruction(inst, ["-c"], {"PATH": "/usr/bin"})
    assert argv == [claude, "-c"] and dir_ == inst["paths"]["runtime"]
    assert env["VOR_BRAIN"] == "/srv/brein" and env["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
    assert env["CLAUDE_CODE_PLUGIN_DIRS"].endswith("mods/vor-meter") and env["PATH"].endswith(":/usr/bin")


def test_not_prepared_workdir(tmp_path):
    with pytest.raises(FileNotFoundError, match="vor apply"):
        cli.chat_instruction({"paths": {"runtime": str(tmp_path), "brain": "x"}}, [], {})


def test_unknown_options_update_other_commands_stay_an_error(capsys):
    with pytest.raises(SystemExit):
        cli.main(["about", "--nonsense"])
    assert "unknown options" in capsys.readouterr().err
