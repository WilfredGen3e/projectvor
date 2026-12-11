"""Tests for vor setup, apply, check and the templates."""

import json
import stat
from pathlib import Path

import pytest
import yaml

from vor_mcp import apply as apply_mod
from vor_mcp import check as check_mod
from vor_mcp import cli, settings, wizard
from vor_mcp.config import load as load_memory
from vor_mcp.template import TemplateError, fill_in

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def fake_claude(monkeypatch):
    """Tests must not depend on an installed Claude Code (CI has none)."""
    monkeypatch.setattr(check_mod, "claude_path", lambda: "/usr/local/bin/claude")


@pytest.fixture
def paths(tmp_path):
    return {
        "brain": str(tmp_path / "brain"),
        "runtime": str(tmp_path / "runtime"),
        "env": str(tmp_path / "etc" / "vor.env"),
        "profiles": str(tmp_path / "profiles"),
        "state": str(tmp_path / "state"),
    }


@pytest.fixture
def inst(paths):
    return settings.supplement({"name": "Alex", "paths": paths})


class FakeAsker(wizard.Asker):
    """Plays fixed answers and keeps what the wizard says."""

    def __init__(self, answers, secrets=()):
        self.answers, self.secrets, self.said = list(answers), list(secrets), []
        super().__init__(entry=self._next_, secret=self._secret, out=self.said.append)

    def _next_(self, prompt):
        if not self.answers:
            raise EOFError(prompt)
        return self.answers.pop(0)

    def _secret(self, prompt):
        if not self.secrets:
            raise EOFError(prompt)
        return self.secrets.pop(0)


# ---------------------------------------------------------------- sjablonen


def test_template_complements_in_and_lets_blocks_drop():
    text = "Hi {{name}}\n{{#if telegram}}Telegram on\n{{/if}}\n\n\nEnd\n- {{empty}}\n"
    out = fill_in(text, {"name": "Alex", "telegram": False, "empty": ""})
    assert out == "Hi Alex\n\nEnd\n"
    assert "Telegram on" in fill_in(text, {"name": "A", "telegram": True, "empty": ""})


def test_template_unknown_variable_is_error():
    with pytest.raises(TemplateError):
        fill_in("{{unknown}}", {})


def test_repo_templates_know_alle_variables(inst):
    w = apply_mod.values(inst)
    for path in [REPO / "agent" / "agents" / "vor" / "SOUL.md", REPO / "agent" / "CLAUDE.md.template",
                REPO / "agent" / "settings.json"]:
        assert "{{" not in fill_in(path.read_text(encoding="utf-8"), w, source=path.name)


# ---------------------------------------------------------------- instellingen


def test_example_file_is_valid():
    inst = settings.load(REPO / "vor.yaml.example")
    assert inst["name"] == "Alex"


def test_check_finds_errors(inst):
    inst["name"] = ""
    inst["pushback"] = "sometimes"
    inst["scopes"] = ["With Space"]
    inst["proactive"]["briefing"] = 420  # this is how YAML reads an unquoted 7:00
    errors = settings.check(inst)
    assert len(errors) == 4
    assert any("quotes" in f for f in errors)


def test_save_and_laden_give_same(tmp_path, inst):
    path = tmp_path / "vor.yaml"
    settings.save(inst, path)
    assert settings.load(path) == inst


# ---------------------------------------------------------------- apply


def test_knowledge_per_query_state_on_and_is_out_too_put(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    runtime = Path(paths["runtime"])
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_KNOWLEDGE_PER_QUERY"] == "on"
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"].endswith("hooks/prompt.sh")
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] <= 10
    assert "is already in your context" in (runtime / "CLAUDE.md").read_text(encoding="utf-8")
    assert stat.S_IMODE((runtime / ".claude" / "hooks" / "prompt.sh").stat().st_mode) == 0o755

    inst["knowledge_per_query"] = False
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_KNOWLEDGE_PER_QUERY"] == "off"
    claude = (runtime / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Use that first" not in claude and "first `search` (with scope)" in claude


def test_apply_makes_runtime_and_is_idempotent(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    res = apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    runtime = Path(paths["runtime"])
    expected = {"SOUL.md", "CLAUDE.md", ".mcp.json", ".claude/settings.json", ".claude/agents/researcher.md",
                ".claude/agents/builder.md", ".claude/agents/archivist.md", ".claude/hooks/session_start.sh",
                ".claude/hooks/prompt.sh"}
    for name in expected:
        assert (runtime / name).exists(), name
    assert (runtime / "workspace").is_dir()
    assert len(res.new) == 20  # 17 + the 3 files of the vor-meter mod (+ 2 timers)

    soul = (runtime / "SOUL.md").read_text(encoding="utf-8")
    assert "Alex" in soul and "{{" not in soul
    assert "Telegram" not in soul  # standaard uit
    assert (runtime / "CLAUDE.md").read_text(encoding="utf-8").count("@SOUL.md") == 1

    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_BRAIN"] == paths["brain"]
    assert f"Edit(/{paths['brain']}/**)" in settings["permissions"]["deny"]
    assert json.loads((runtime / ".mcp.json").read_text())["mcpServers"]["vor"]["env"]["VOR_BRAIN"] == paths["brain"]
    assert stat.S_IMODE((runtime / ".claude" / "hooks" / "session_start.sh").stat().st_mode) == 0o755

    second = apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    assert second.changes == 0


def test_apply_shows_change_and_dry_writes_nothing(inst):
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    inst["name"] = "Sam"
    res = apply_mod.run_out(apply_mod.create_plan(inst, REPO), dry=True)
    soul = Path(inst["paths"]["runtime"], "SOUL.md")
    assert soul in res.changed and "+You are Vör" in res.diffs[soul]
    assert "Alex" in soul.read_text(encoding="utf-8")


def test_apply_cleans_former_generated_persona_on(inst):
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    agents = Path(inst["paths"]["runtime"], ".claude", "agents")
    (agents / "old.md").write_text(f"<!-- {apply_mod.MARKER}. -->", encoding="utf-8")
    (agents / "own.md").write_text("by hand", encoding="utf-8")
    res = apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    assert res.removed == [agents / "old.md"]
    assert (agents / "own.md").exists()


def test_apply_refuses_runtime_in_repo(inst):
    inst["paths"]["runtime"] = str(REPO / "runtime")
    with pytest.raises(ValueError, match="must not be in the repo"):
        apply_mod.create_plan(inst, REPO)


def test_scopes_come_in_memory_settings(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    inst["scopes"] = ["family", "work"]
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    assert load_memory(paths["brain"]).settings["scopes"] == ["family", "work"]


# ---------------------------------------------------------------- setup en check


def test_setup_not_interactive(tmp_path, paths, monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:XyZtoken")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    config = tmp_path / "vor.yaml"
    code = cli.main(["--config", str(config), "setup", "--non-interactive", "--repo", str(REPO),
                     "--name", "Alex", "--telegram", "on", "--scopes", "family,homelab",
                     "--brain-path", paths["brain"], "--runtime-path", paths["runtime"], "--env-path", paths["env"]])
    output = capsys.readouterr().out
    assert "XyZtoken" not in output  # never print secrets
    env = Path(paths["env"])
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert "TELEGRAM_BOT_TOKEN=123:XyZtoken" in env.read_text()
    assert (Path(paths["brain"]) / ".git").is_dir()
    assert stat.S_IMODE(Path(paths["brain"]).stat().st_mode) == 0o700
    assert "Telegram" in Path(paths["runtime"], "SOUL.md").read_text(encoding="utf-8")
    assert yaml.safe_load(config.read_text())["scopes"] == ["family", "homelab"]
    assert code == 0, output


def test_setup_not_interactive_without_name_fails(tmp_path, paths):
    code = cli.main(["--config", str(tmp_path / "vor.yaml"), "setup", "--non-interactive", "--repo", str(REPO),
                     "--brain-path", paths["brain"], "--runtime-path", paths["runtime"], "--env-path", paths["env"]])
    assert code == 2
    assert not (tmp_path / "vor.yaml").exists()


def test_secrets_merge_keeps_other_lines(tmp_path):
    env = tmp_path / "vor.env"
    env.write_text("# explanation\nTELEGRAM_BOT_TOKEN=old\nOTHER=stays\n")
    wizard.write_secrets(env, {"TELEGRAM_BOT_TOKEN": "new", "TELEGRAM_CHAT_ID": "7"})
    assert env.read_text() == "# explanation\nTELEGRAM_BOT_TOKEN=new\nOTHER=stays\nTELEGRAM_CHAT_ID=7\n"


def test_wizard_quick(tmp_path, paths, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT", {**settings.DEFAULT, "paths": paths})
    config = tmp_path / "vor.yaml"
    v = FakeAsker(["1", "Alex", "", "", "n", "j"])  # quick, name, language and timezone default, no Telegram, save
    code = wizard.interactive(config, repo=REPO, without_claude=True, v=v)
    assert code == 0, "\n".join(v.said)
    assert settings.load(config)["name"] == "Alex"
    assert Path(paths["runtime"], "CLAUDE.md").exists()


def test_wizard_existing_again_makes_back_up(tmp_path, inst):
    config = tmp_path / "vor.yaml"
    settings.save(inst, config)
    # start over, quick, name, language, timezone, no Telegram, do not save
    v = FakeAsker(["3", "1", "Sam", "", "", "n", "n"])
    assert wizard.interactive(config, repo=REPO, without_claude=True, v=v) == 1
    assert list(tmp_path.glob("vor.yaml.bak-*"))
    assert settings.load(config)["name"] == "Alex"  # not saved = nothing changed


def test_wizard_abort_saves_nothing_on(tmp_path):
    v = FakeAsker(["1"])  # then end of input
    assert wizard.interactive(tmp_path / "vor.yaml", repo=REPO, without_claude=True, v=v) == 130
    assert not (tmp_path / "vor.yaml").exists()


def test_check_reports_missing_config(tmp_path, capsys):
    assert check_mod.show(check_mod.checks(tmp_path / "vor.yaml", repo=REPO)) == 1
    assert "vor setup" in capsys.readouterr().out


def test_check_reports_lagging_runtime_and_open_brain(tmp_path, inst, paths):
    config = tmp_path / "vor.yaml"
    settings.save(inst, config)
    Path(paths["brain"], ".vor").mkdir(parents=True)
    Path(paths["brain"]).chmod(0o755)
    items = {c.name: c for c in check_mod.checks(config, repo=REPO)}
    assert items["runtime"].status == check_mod.ERROR and "vor apply" in items["runtime"].solution
    assert items["brain"].status == check_mod.ERROR and "chmod 700" in items["brain"].solution


def test_about(capsys):
    assert cli.main(["about"]) == 0
    assert "/vœːr/" in capsys.readouterr().out


# ---------------------------------------------------------------- tijdzone


def test_timezone_default_and_check(inst):
    assert inst["timezone"] == "Europe/Amsterdam"
    assert settings.check(inst) == []
    assert any(f.startswith("timezone") for f in settings.check({**inst, "timezone": "Mars/Olympus"}))
    assert any(f.startswith("timezone") for f in settings.check({**inst, "timezone": ""}))


def test_apply_makes_timer_with_timezone(inst):
    inst = {**inst, "timezone": "Europe/London"}
    plan = apply_mod.create_plan(inst, REPO)
    timer = plan.files[Path(inst["paths"]["runtime"]) / "systemd" / "vor-sleep-phase.timer"][0]
    assert "OnCalendar=*-*-* 03:00:00 Europe/London" in timer
    assert "{{" not in timer


def test_wizard_asks_again_update_unknown_timezone(tmp_path, paths, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT", {**settings.DEFAULT, "paths": paths})
    v = FakeAsker(["1", "Alex", "", "Mars/Olympus", "Europe/Brussels", "n", "j"])
    assert wizard.interactive(tmp_path / "vor.yaml", repo=REPO, without_claude=True, v=v) == 0
    assert settings.load(tmp_path / "vor.yaml")["timezone"] == "Europe/Brussels"


def test_setup_not_interactive_with_timezone(tmp_path, paths, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT", {**settings.DEFAULT, "paths": paths})
    config = tmp_path / "vor.yaml"
    code = cli.main(["--config", str(config), "setup", "--non-interactive", "--name", "Alex",
                     "--timezone", "Europe/Brussels", "--repo", str(REPO)])
    assert code == 0
    assert settings.load(config)["timezone"] == "Europe/Brussels"


def test_check_reports_deviating_system_timezone(tmp_path, inst, monkeypatch):
    monkeypatch.setattr(check_mod, "_system_timezone", lambda: "UTC")
    items = check_mod._timezone_checks(inst, REPO)
    assert items[0].status == check_mod.WARNING
    assert "timedatectl set-timezone Europe/Amsterdam" in items[0].solution
    monkeypatch.setattr(check_mod, "_system_timezone", lambda: "Europe/Amsterdam")
    assert check_mod._timezone_checks(inst, REPO)[0].status == check_mod.OK


# ---------------------------------------------------------------- profielen (ADR 0007)


@pytest.fixture
def with_family(inst):
    return {**inst, "profiles": {"family": {"name": "Family", "scopes": ["family"]}}}


def test_profiles_check(inst):
    ok = {**inst, "profiles": {"family": {"name": "Family", "scopes": ["family"]}}}
    assert settings.check(ok) == []
    for bad in (
        {"me": {"name": "x", "scopes": ["family"]}},
        {"Family": {"name": "x", "scopes": ["family"]}},
        {"family": {"name": "", "scopes": ["family"]}},
        {"family": {"name": "x", "scopes": []}},
        {"family": {"name": "x", "scopes": ["exists_not"]}},
        {"family": {"name": "x", "scopes": ["family"], "rights": "all"}},
        ["family"],
    ):
        assert any(f.startswith("profiles") for f in settings.check({**inst, "profiles": bad})), bad


def test_profile_dir_gets_only_own_scopes_and_a_own_journal(with_family):
    plan = apply_mod.create_plan(with_family, REPO)
    dir_ = Path(with_family["paths"]["profiles"]) / "family"
    claude = plan.files[dir_ / "CLAUDE.md"][0]
    soul = plan.files[dir_ / "SOUL.md"][0]
    assert "`family`" in claude and "homelab" not in claude and "home_sport_hobby" not in claude
    assert "journal" in claude and "profile's own" in claude and "[[ID]]" not in claude and "researcher" not in claude and "{{" not in claude + soul
    assert "This conversation" in soul and "Proactive" not in soul
    # The owner keeps everything.
    own = plan.files[Path(with_family["paths"]["runtime"]) / "CLAUDE.md"][0]
    assert "journal" in own and "homelab" in own and "This conversation" not in own


def test_profile_settings_and_mcp_are_restricted(with_family):
    plan = apply_mod.create_plan(with_family, REPO)
    dir_ = Path(with_family["paths"]["profiles"]) / "family"
    settings = json.loads(plan.files[dir_ / ".claude" / "settings.json"][0])
    mcp = json.loads(plan.files[dir_ / ".mcp.json"][0])
    assert settings["env"]["VOR_SCOPES"] == "family"
    assert mcp["mcpServers"]["vor"]["env"]["VOR_SCOPES"] == "family"
    allow = settings["permissions"]["allow"]
    assert allow and all(r.startswith("mcp__vor__") for r in allow)
    assert "mcp__vor__journal" in allow and settings["permissions"]["ask"] == []
    assert settings["env"]["VOR_PROFILE"] == mcp["mcpServers"]["vor"]["env"]["VOR_PROFILE"] == "family"
    assert settings["enabledPlugins"] == {"telegram@claude-plugins-official": False}
    deny = settings["permissions"]["deny"]
    assert "Bash(vor profile:*)" in deny and "Bash(vor apply:*)" in deny  # linking is never decided by the model
    assert any(r.startswith("Read(/") and "state" in r for r in deny)       # koppelingen
    assert any(r.startswith("Read(/") and r.rstrip("*/)").endswith(Path(with_family["paths"]["env"]).parent.name)
               for r in deny)                                                # geheimen
    assert any(r.startswith("Read(/") and "brain" in r for r in deny)
    assert not (dir_ / "agents").exists() and not any("agents" in str(p) for p in plan.files if dir_ in p.parents)
    # The owner does not have the filter.
    own = json.loads(plan.files[Path(with_family["paths"]["runtime"]) / ".claude" / "settings.json"][0])
    assert "VOR_SCOPES" not in own["env"]
    assert "VOR_SCOPES" not in json.loads(plan.files[Path(with_family["paths"]["runtime"]) / ".mcp.json"][0])[
        "mcpServers"]["vor"]["env"]


def test_profile_dir_may_not_in_the_workdir_of_the_owner(with_family, paths):
    error = {**with_family, "paths": {**with_family["paths"], "profiles": paths["runtime"] + "/profielen"}}
    with pytest.raises(ValueError, match="owner's work rules"):
        apply_mod.create_plan(error, REPO)


def test_apply_reports_profile_dir_without_profile(with_family):
    res = apply_mod.run_out(apply_mod.create_plan(with_family, REPO))
    assert (Path(with_family["paths"]["profiles"]) / "family" / "CLAUDE.md").exists()
    without = {**with_family, "profiles": {}}
    dry = apply_mod.run_out(apply_mod.create_plan(without, REPO), dry=True)
    assert any("no longer in vor.yaml" in m for m in dry.notifications)


def test_cli_profile_add_list_remove(tmp_path, inst, capsys):
    config = tmp_path / "vor.yaml"
    settings.save(inst, config)
    base = ["--config", str(config)]
    assert cli.main([*base, "profile", "add", "family", "--name", "Family", "--scopes", "family"]) == 0
    assert cli.main([*base, "profile", "list"]) == 0
    out = capsys.readouterr().out
    assert "family: Family (scopes: family)" in out and "me:" in out
    assert cli.main([*base, "profile", "add", "bad", "--name", "X", "--scopes", "exists_not"]) == 2
    assert cli.main([*base, "profile", "remove", "family"]) == 0
    assert settings.load(config)["profiles"] == {}
    assert cli.main([*base, "profile", "remove", "family"]) == 2


def test_wizard_profile_question_checks_scopes_and_name(paths):
    inst = settings.supplement({"name": "Alex", "paths": paths})
    # yes; name "me" is not allowed; "family" is; form of address; unknown scope; valid scope; no second profile
    v = FakeAsker(["j", "me", "family", "Family", "exists_not", "family", "n"])
    out = wizard.query_profiles(v, inst)
    assert out == {"family": {"name": "Family", "scopes": ["family"]}}
    said = "\n".join(v.said)
    assert "not 'me'" in said and "at least one scope" in said
    assert settings.check({**inst, "profiles": out}) == []


def test_wizard_without_extra_profile_lets_profiles_empty(paths):
    inst = settings.supplement({"name": "Alex", "paths": paths})
    assert wizard.query_profiles(FakeAsker(["n"]), inst) == {}


def test_apply_set_the_limit_meter_in_the_runtime_dir(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    mod = Path(paths["runtime"]) / "mods" / "vor-meter"
    assert (mod / ".claude-plugin" / "plugin.json").exists() and (mod / "hooks" / "register.ts").exists()
    assert not list(mod.rglob("*.test.ts"))  # tests belong in the repo, not in the runtime


def test_apply_removes_generated_files_with_the_old_dutch_names(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    runtime = Path(paths["runtime"])
    old_agent = runtime / ".claude" / "agents" / "archivaris.md"
    old_agent.write_text("<!-- Gegenereerd door `vor apply` uit x. -->", encoding="utf-8")
    old_timer = runtime / "systemd" / "vor-slaapfase.timer"
    old_timer.write_text("old", encoding="utf-8")
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    assert not old_agent.exists() and not old_timer.exists()
