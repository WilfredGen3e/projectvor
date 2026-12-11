"""Tests voor vor setup, apply, check en de sjablonen."""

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
def nep_claude(monkeypatch):
    """Tests mogen niet afhangen van een geïnstalleerde Claude Code (in CI is die er niet)."""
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


class NepAsker(wizard.Asker):
    """Speelt vaste antwoorden af en bewaart wat de wizard zegt."""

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


def test_template_complements_in_en_laat_blokken_drop():
    text = "Hoi {{name}}\n{{#als telegram}}Telegram aan\n{{/als}}\n\n\nEinde\n- {{empty}}\n"
    out = fill_in(text, {"name": "Alex", "telegram": False, "empty": ""})
    assert out == "Hoi Alex\n\nEinde\n"
    assert "Telegram aan" in fill_in(text, {"name": "A", "telegram": True, "empty": ""})


def test_template_onbekende_variabele_is_error():
    with pytest.raises(TemplateError):
        fill_in("{{unknown}}", {})


def test_repo_templates_kennen_alle_variabelen(inst):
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
    inst["pushback"] = "never"
    inst["scopes"] = ["Met Spatie"]
    inst["proactive"]["briefing"] = 420  # zo leest YAML een niet-geciteerde 7:00
    errors = settings.check(inst)
    assert len(errors) == 4
    assert any("quotes" in f for f in errors)


def test_save_en_laden_geven_hetzelfde(tmp_path, inst):
    path = tmp_path / "vor.yaml"
    settings.save(inst, path)
    assert settings.load(path) == inst


# ---------------------------------------------------------------- apply


def test_knowledge_per_query_state_on_en_is_out_too_zetten(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    runtime = Path(paths["runtime"])
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_KNOWLEDGE_PER_QUERY"] == "on"
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"].endswith("hooks/prompt.sh")
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] <= 10
    assert "staat het geheugen dat erbij past al in je context" in (runtime / "CLAUDE.md").read_text(encoding="utf-8")
    assert stat.S_IMODE((runtime / ".claude" / "hooks" / "prompt.sh").stat().st_mode) == 0o755

    inst["knowledge_per_query"] = False
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_KNOWLEDGE_PER_QUERY"] == "out"
    claude = (runtime / "CLAUDE.md").read_text(encoding="utf-8")
    assert "staat het geheugen dat erbij past" not in claude and "eerst `search` (met kader)" in claude


def test_apply_makes_runtime_en_is_idempotent(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    res = apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    runtime = Path(paths["runtime"])
    expected = {"SOUL.md", "CLAUDE.md", ".mcp.json", ".claude/settings.json", ".claude/agents/onderzoeker.md",
                ".claude/agents/bouwer.md", ".claude/agents/archivaris.md", ".claude/hooks/session_start.sh",
                ".claude/hooks/prompt.sh"}
    for name in expected:
        assert (runtime / name).exists(), name
    assert (runtime / "workspace").is_dir()
    assert len(res.new) == 20  # 17 + de 3 bestanden van de mod vor-meter (+ 2 timers)

    soul = (runtime / "SOUL.md").read_text(encoding="utf-8")
    assert "Alex" in soul and "{{" not in soul
    assert "Telegram" not in soul  # standaard uit
    assert (runtime / "CLAUDE.md").read_text(encoding="utf-8").count("@SOUL.md") == 1

    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_BRAIN"] == paths["brain"]
    assert f"Edit(/{paths['brain']}/**)" in settings["permissions"]["deny"]
    assert json.loads((runtime / ".mcp.json").read_text())["mcpServers"]["vor"]["env"]["VOR_BRAIN"] == paths["brain"]
    assert stat.S_IMODE((runtime / ".claude" / "hooks" / "session_start.sh").stat().st_mode) == 0o755

    tweede = apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    assert tweede.changes == 0


def test_apply_shows_change_en_dry_schrijft_nothing(inst):
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    inst["name"] = "Sam"
    res = apply_mod.run_out(apply_mod.create_plan(inst, REPO), dry=True)
    soul = Path(inst["paths"]["runtime"], "SOUL.md")
    assert soul in res.changed and "+Je bent Vör" in res.diffs[soul]
    assert "Alex" in soul.read_text(encoding="utf-8")


def test_apply_ruimt_former_generated_persona_on(inst):
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    agents = Path(inst["paths"]["runtime"], ".claude", "agents")
    (agents / "old.md").write_text(f"<!-- {apply_mod.MARKER}. -->", encoding="utf-8")
    (agents / "own.md").write_text("met de hand", encoding="utf-8")
    res = apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    assert res.removed == [agents / "old.md"]
    assert (agents / "own.md").exists()


def test_apply_refuses_runtime_in_repo(inst):
    inst["paths"]["runtime"] = str(REPO / "runtime")
    with pytest.raises(ValueError, match="niet in de repo"):
        apply_mod.create_plan(inst, REPO)


def test_scopes_komen_in_geheugeninstellingen(inst, paths):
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
                     "--naam", "Alex", "--telegram", "on", "--kaders", "family,homelab",
                     "--brain-pad", paths["brain"], "--runtime-pad", paths["runtime"], "--env-pad", paths["env"]])
    output = capsys.readouterr().out
    assert "XyZtoken" not in output  # geheimen nooit afdrukken
    env = Path(paths["env"])
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert "TELEGRAM_BOT_TOKEN=123:XyZtoken" in env.read_text()
    assert (Path(paths["brain"]) / ".git").is_dir()
    assert stat.S_IMODE(Path(paths["brain"]).stat().st_mode) == 0o700
    assert "Telegram" in Path(paths["runtime"], "SOUL.md").read_text(encoding="utf-8")
    assert yaml.safe_load(config.read_text())["scopes"] == ["family", "homelab"]
    assert code == 0, output


def test_setup_not_interactive_without_name_faalt(tmp_path, paths):
    code = cli.main(["--config", str(tmp_path / "vor.yaml"), "setup", "--non-interactive", "--repo", str(REPO),
                     "--brain-pad", paths["brain"], "--runtime-pad", paths["runtime"], "--env-pad", paths["env"]])
    assert code == 2
    assert not (tmp_path / "vor.yaml").exists()


def test_secrets_merge_behoudt_andere_lines(tmp_path):
    env = tmp_path / "vor.env"
    env.write_text("# uitleg\nTELEGRAM_BOT_TOKEN=oud\nANDERS=blijft\n")
    wizard.write_secrets(env, {"TELEGRAM_BOT_TOKEN": "new", "TELEGRAM_CHAT_ID": "7"})
    assert env.read_text() == "# uitleg\nTELEGRAM_BOT_TOKEN=nieuw\nANDERS=blijft\nTELEGRAM_CHAT_ID=7\n"


def test_wizard_quick(tmp_path, paths, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT", {**settings.DEFAULT, "paths": paths})
    config = tmp_path / "vor.yaml"
    v = NepAsker(["1", "Alex", "", "", "n", "j"])  # snel, naam, taal en tijdzone standaard, geen Telegram, opslaan
    code = wizard.interactive(config, repo=REPO, without_claude=True, v=v)
    assert code == 0, "\n".join(v.said)
    assert settings.load(config)["name"] == "Alex"
    assert Path(paths["runtime"], "CLAUDE.md").exists()


def test_wizard_existing_again_makes_back_up(tmp_path, inst):
    config = tmp_path / "vor.yaml"
    settings.save(inst, config)
    # opnieuw beginnen, snel, naam, taal, tijdzone, geen Telegram, niet opslaan
    v = NepAsker(["3", "1", "Sam", "", "", "n", "n"])
    assert wizard.interactive(config, repo=REPO, without_claude=True, v=v) == 1
    assert list(tmp_path.glob("vor.yaml.bak-*"))
    assert settings.load(config)["name"] == "Alex"  # niet opgeslagen = niets veranderd


def test_wizard_abort_saves_nothing_on(tmp_path):
    v = NepAsker(["1"])  # daarna einde invoer
    assert wizard.interactive(tmp_path / "vor.yaml", repo=REPO, without_claude=True, v=v) == 130
    assert not (tmp_path / "vor.yaml").exists()


def test_check_reports_ontbrekende_config(tmp_path, capsys):
    assert check_mod.show(check_mod.checks(tmp_path / "vor.yaml", repo=REPO)) == 1
    assert "vor setup" in capsys.readouterr().out


def test_check_reports_achterlopende_runtime_en_open_brain(tmp_path, inst, paths):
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


def test_timezone_default_en_check(inst):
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


def test_wizard_asks_again_update_onbekende_timezone(tmp_path, paths, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT", {**settings.DEFAULT, "paths": paths})
    v = NepAsker(["1", "Alex", "", "Mars/Olympus", "Europe/Brussels", "n", "j"])
    assert wizard.interactive(tmp_path / "vor.yaml", repo=REPO, without_claude=True, v=v) == 0
    assert settings.load(tmp_path / "vor.yaml")["timezone"] == "Europe/Brussels"


def test_setup_not_interactive_with_timezone(tmp_path, paths, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT", {**settings.DEFAULT, "paths": paths})
    config = tmp_path / "vor.yaml"
    code = cli.main(["--config", str(config), "setup", "--non-interactive", "--naam", "Alex",
                     "--tijdzone", "Europe/Brussels", "--repo", str(REPO)])
    assert code == 0
    assert settings.load(config)["timezone"] == "Europe/Brussels"


def test_check_reports_afwijkende_system_timezone(tmp_path, inst, monkeypatch):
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
        {"family": {"name": "x", "scopes": ["family"], "rechten": "alles"}},
        ["family"],
    ):
        assert any(f.startswith("profiles") for f in settings.check({**inst, "profiles": bad})), bad


def test_profile_dir_gets_alleen_own_scopes_en_een_own_journal(with_family):
    plan = apply_mod.create_plan(with_family, REPO)
    dir_ = Path(with_family["paths"]["profiles"]) / "family"
    claude = plan.files[dir_ / "CLAUDE.md"][0]
    soul = plan.files[dir_ / "SOUL.md"][0]
    assert "`gezin`" in claude and "homelab" not in claude and "home_sport_hobby" not in claude
    assert "eigen dagboek" in claude and "[[ID]]" not in claude and "researcher" not in claude and "{{" not in claude + soul
    assert "Dit gesprek" in soul and "Proactive" not in soul
    # De eigenaar behoudt alles.
    own = plan.files[Path(with_family["paths"]["runtime"]) / "CLAUDE.md"][0]
    assert "journal" in own and "homelab" in own and "Dit gesprek" not in own


def test_profile_settings_en_mcp_are_restricted(with_family):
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
    assert "Bash(vor profile:*)" in deny and "Bash(vor apply:*)" in deny  # koppelen beslist nooit het model
    assert any(r.startswith("Read(/") and "state" in r for r in deny)       # koppelingen
    assert any(r.startswith("Read(/") and r.rstrip("*/)").endswith(Path(with_family["paths"]["env"]).parent.name)
               for r in deny)                                                # geheimen
    assert any(r.startswith("Read(/") and "brain" in r for r in deny)
    assert not (dir_ / "agents").exists() and not any("agents" in str(p) for p in plan.files if dir_ in p.parents)
    # De eigenaar heeft het filter niet.
    own = json.loads(plan.files[Path(with_family["paths"]["runtime"]) / ".claude" / "settings.json"][0])
    assert "VOR_SCOPES" not in own["env"]
    assert "VOR_SCOPES" not in json.loads(plan.files[Path(with_family["paths"]["runtime"]) / ".mcp.json"][0])[
        "mcpServers"]["vor"]["env"]


def test_profile_dir_may_not_in_de_workdir_of_de_owner(with_family, paths):
    error = {**with_family, "paths": {**with_family["paths"], "profiles": paths["runtime"] + "/profielen"}}
    with pytest.raises(ValueError, match="werkregels van de eigenaar"):
        apply_mod.create_plan(error, REPO)


def test_apply_reports_profile_dir_without_profile(with_family):
    res = apply_mod.run_out(apply_mod.create_plan(with_family, REPO))
    assert (Path(with_family["paths"]["profiles"]) / "family" / "CLAUDE.md").exists()
    without = {**with_family, "profiles": {}}
    dry = apply_mod.run_out(apply_mod.create_plan(without, REPO), dry=True)
    assert any("niet meer in vor.yaml" in m for m in dry.notifications)


def test_cli_profile_add_items_remove(tmp_path, inst, capsys):
    config = tmp_path / "vor.yaml"
    settings.save(inst, config)
    basis = ["--config", str(config)]
    assert cli.main([*basis, "profile", "add", "family", "--naam", "Family", "--kaders", "family"]) == 0
    assert cli.main([*basis, "profile", "items"]) == 0
    out = capsys.readouterr().out
    assert "gezin: Gezin (kaders: gezin)" in out and "ik:" in out
    assert cli.main([*basis, "profile", "add", "bad", "--naam", "X", "--kaders", "exists_not"]) == 2
    assert cli.main([*basis, "profile", "remove", "family"]) == 0
    assert settings.load(config)["profiles"] == {}
    assert cli.main([*basis, "profile", "remove", "family"]) == 2


def test_wizard_profile_question_controleert_scopes_en_name(paths):
    inst = settings.supplement({"name": "Alex", "paths": paths})
    # ja; naam "ik" mag niet; "gezin" mag; aanspreeknaam; onbekend kader; geldig kader; geen tweede profiel
    v = NepAsker(["j", "me", "family", "Family", "exists_not", "family", "n"])
    out = wizard.query_profiles(v, inst)
    assert out == {"family": {"name": "Family", "scopes": ["family"]}}
    said = "\n".join(v.said)
    assert "niet 'ik'" in said and "minstens één kader" in said
    assert settings.check({**inst, "profiles": out}) == []


def test_wizard_without_extra_profile_laat_profiles_empty(paths):
    inst = settings.supplement({"name": "Alex", "paths": paths})
    assert wizard.query_profiles(NepAsker(["n"]), inst) == {}


def test_apply_set_de_limit_meter_in_de_runtime_map(inst, paths):
    Path(paths["brain"], ".vor").mkdir(parents=True)
    apply_mod.run_out(apply_mod.create_plan(inst, REPO))
    mod = Path(paths["runtime"]) / "mods" / "vor-meter"
    assert (mod / ".claude-plugin" / "plugin.json").exists() and (mod / "hooks" / "register.ts").exists()
    assert not list(mod.rglob("*.test.ts"))  # tests horen in de repo, niet in de runtime
