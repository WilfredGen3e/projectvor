"""Tests voor vor setup, apply, check en de sjablonen."""

import json
import stat
from pathlib import Path

import pytest
import yaml

from vor_mcp import apply as apply_mod
from vor_mcp import check as check_mod
from vor_mcp import cli, instellingen, wizard
from vor_mcp.config import laad as laad_geheugen
from vor_mcp.sjabloon import SjabloonFout, vul_in

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def nep_claude(monkeypatch):
    """Tests mogen niet afhangen van een geïnstalleerde Claude Code (in CI is die er niet)."""
    monkeypatch.setattr(check_mod, "claude_pad", lambda: "/usr/local/bin/claude")


@pytest.fixture
def paden(tmp_path):
    return {
        "brain": str(tmp_path / "brain"),
        "runtime": str(tmp_path / "runtime"),
        "env": str(tmp_path / "etc" / "vor.env"),
        "profielen": str(tmp_path / "profielen"),
        "staat": str(tmp_path / "staat"),
    }


@pytest.fixture
def inst(paden):
    return instellingen.aanvullen({"naam": "Alex", "paden": paden})


class NepVrager(wizard.Vrager):
    """Speelt vaste antwoorden af en bewaart wat de wizard zegt."""

    def __init__(self, antwoorden, geheimen=()):
        self.antwoorden, self.geheimen, self.gezegd = list(antwoorden), list(geheimen), []
        super().__init__(invoer=self._volgende, geheim=self._geheim, uit=self.gezegd.append)

    def _volgende(self, prompt):
        if not self.antwoorden:
            raise EOFError(prompt)
        return self.antwoorden.pop(0)

    def _geheim(self, prompt):
        if not self.geheimen:
            raise EOFError(prompt)
        return self.geheimen.pop(0)


# ---------------------------------------------------------------- sjablonen


def test_sjabloon_vult_in_en_laat_blokken_weg():
    tekst = "Hoi {{naam}}\n{{#als telegram}}Telegram aan\n{{/als}}\n\n\nEinde\n- {{leeg}}\n"
    uit = vul_in(tekst, {"naam": "Alex", "telegram": False, "leeg": ""})
    assert uit == "Hoi Alex\n\nEinde\n"
    assert "Telegram aan" in vul_in(tekst, {"naam": "A", "telegram": True, "leeg": ""})


def test_sjabloon_onbekende_variabele_is_fout():
    with pytest.raises(SjabloonFout):
        vul_in("{{onbekend}}", {})


def test_repo_sjablonen_kennen_alle_variabelen(inst):
    w = apply_mod.waarden(inst)
    for pad in [REPO / "agent" / "agents" / "vor" / "SOUL.md", REPO / "agent" / "CLAUDE.md.template",
                REPO / "agent" / "settings.json"]:
        assert "{{" not in vul_in(pad.read_text(encoding="utf-8"), w, bron=pad.name)


# ---------------------------------------------------------------- instellingen


def test_voorbeeldbestand_is_geldig():
    inst = instellingen.laad(REPO / "vor.yaml.example")
    assert inst["naam"] == "Alex"


def test_controle_vindt_fouten(inst):
    inst["naam"] = ""
    inst["tegenspraak"] = "nooit"
    inst["kaders"] = ["Met Spatie"]
    inst["proactief"]["briefing"] = 420  # zo leest YAML een niet-geciteerde 7:00
    fouten = instellingen.controleer(inst)
    assert len(fouten) == 4
    assert any("aanhalingstekens" in f for f in fouten)


def test_opslaan_en_laden_geven_hetzelfde(tmp_path, inst):
    pad = tmp_path / "vor.yaml"
    instellingen.opslaan(inst, pad)
    assert instellingen.laad(pad) == inst


# ---------------------------------------------------------------- apply


def test_kennis_per_vraag_staat_aan_en_is_uit_te_zetten(inst, paden):
    Path(paden["brain"], ".vor").mkdir(parents=True)
    runtime = Path(paden["runtime"])
    apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_KENNIS_PER_VRAAG"] == "aan"
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"].endswith("hooks/prompt.sh")
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["timeout"] <= 10
    assert "staat het geheugen dat erbij past al in je context" in (runtime / "CLAUDE.md").read_text(encoding="utf-8")
    assert stat.S_IMODE((runtime / ".claude" / "hooks" / "prompt.sh").stat().st_mode) == 0o755

    inst["kennis_per_vraag"] = False
    apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_KENNIS_PER_VRAAG"] == "uit"
    claude = (runtime / "CLAUDE.md").read_text(encoding="utf-8")
    assert "staat het geheugen dat erbij past" not in claude and "eerst `search` (met kader)" in claude


def test_apply_maakt_runtime_en_is_idempotent(inst, paden):
    Path(paden["brain"], ".vor").mkdir(parents=True)
    res = apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    runtime = Path(paden["runtime"])
    verwacht = {"SOUL.md", "CLAUDE.md", ".mcp.json", ".claude/settings.json", ".claude/agents/onderzoeker.md",
                ".claude/agents/bouwer.md", ".claude/agents/archivaris.md", ".claude/hooks/session_start.sh",
                ".claude/hooks/prompt.sh"}
    for naam in verwacht:
        assert (runtime / naam).exists(), naam
    assert (runtime / "workspace").is_dir()
    assert len(res.nieuw) == 20  # 17 + de 3 bestanden van de mod vor-meter (+ 2 timers)

    soul = (runtime / "SOUL.md").read_text(encoding="utf-8")
    assert "Alex" in soul and "{{" not in soul
    assert "Telegram" not in soul  # standaard uit
    assert (runtime / "CLAUDE.md").read_text(encoding="utf-8").count("@SOUL.md") == 1

    settings = json.loads((runtime / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["env"]["VOR_BRAIN"] == paden["brain"]
    assert f"Edit(/{paden['brain']}/**)" in settings["permissions"]["deny"]
    assert json.loads((runtime / ".mcp.json").read_text())["mcpServers"]["vor"]["env"]["VOR_BRAIN"] == paden["brain"]
    assert stat.S_IMODE((runtime / ".claude" / "hooks" / "session_start.sh").stat().st_mode) == 0o755

    tweede = apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    assert tweede.wijzigingen == 0


def test_apply_toont_wijziging_en_droog_schrijft_niets(inst):
    apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    inst["naam"] = "Sam"
    res = apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO), droog=True)
    soul = Path(inst["paden"]["runtime"], "SOUL.md")
    assert soul in res.gewijzigd and "+Je bent Vör" in res.diffs[soul]
    assert "Alex" in soul.read_text(encoding="utf-8")


def test_apply_ruimt_oude_gegenereerde_persona_op(inst):
    apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    agents = Path(inst["paden"]["runtime"], ".claude", "agents")
    (agents / "oud.md").write_text(f"<!-- {apply_mod.MARKER}. -->", encoding="utf-8")
    (agents / "eigen.md").write_text("met de hand", encoding="utf-8")
    res = apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    assert res.verwijderd == [agents / "oud.md"]
    assert (agents / "eigen.md").exists()


def test_apply_weigert_runtime_in_repo(inst):
    inst["paden"]["runtime"] = str(REPO / "runtime")
    with pytest.raises(ValueError, match="niet in de repo"):
        apply_mod.maak_plan(inst, REPO)


def test_kaders_komen_in_geheugeninstellingen(inst, paden):
    Path(paden["brain"], ".vor").mkdir(parents=True)
    inst["kaders"] = ["gezin", "werk"]
    apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    assert laad_geheugen(paden["brain"]).instellingen["kaders"] == ["gezin", "werk"]


# ---------------------------------------------------------------- setup en check


def test_setup_niet_interactief(tmp_path, paden, monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:XyZtoken")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    config = tmp_path / "vor.yaml"
    code = cli.main(["--config", str(config), "setup", "--non-interactive", "--repo", str(REPO),
                     "--naam", "Alex", "--telegram", "aan", "--kaders", "gezin,homelab",
                     "--brain-pad", paden["brain"], "--runtime-pad", paden["runtime"], "--env-pad", paden["env"]])
    uitvoer = capsys.readouterr().out
    assert "XyZtoken" not in uitvoer  # geheimen nooit afdrukken
    env = Path(paden["env"])
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert "TELEGRAM_BOT_TOKEN=123:XyZtoken" in env.read_text()
    assert (Path(paden["brain"]) / ".git").is_dir()
    assert stat.S_IMODE(Path(paden["brain"]).stat().st_mode) == 0o700
    assert "Telegram" in Path(paden["runtime"], "SOUL.md").read_text(encoding="utf-8")
    assert yaml.safe_load(config.read_text())["kaders"] == ["gezin", "homelab"]
    assert code == 0, uitvoer


def test_setup_niet_interactief_zonder_naam_faalt(tmp_path, paden):
    code = cli.main(["--config", str(tmp_path / "vor.yaml"), "setup", "--non-interactive", "--repo", str(REPO),
                     "--brain-pad", paden["brain"], "--runtime-pad", paden["runtime"], "--env-pad", paden["env"]])
    assert code == 2
    assert not (tmp_path / "vor.yaml").exists()


def test_geheimen_samenvoegen_behoudt_andere_regels(tmp_path):
    env = tmp_path / "vor.env"
    env.write_text("# uitleg\nTELEGRAM_BOT_TOKEN=oud\nANDERS=blijft\n")
    wizard.schrijf_geheimen(env, {"TELEGRAM_BOT_TOKEN": "nieuw", "TELEGRAM_CHAT_ID": "7"})
    assert env.read_text() == "# uitleg\nTELEGRAM_BOT_TOKEN=nieuw\nANDERS=blijft\nTELEGRAM_CHAT_ID=7\n"


def test_wizard_snel(tmp_path, paden, monkeypatch):
    monkeypatch.setattr(instellingen, "STANDAARD", {**instellingen.STANDAARD, "paden": paden})
    config = tmp_path / "vor.yaml"
    v = NepVrager(["1", "Alex", "", "", "n", "j"])  # snel, naam, taal en tijdzone standaard, geen Telegram, opslaan
    code = wizard.interactief(config, repo=REPO, zonder_claude=True, v=v)
    assert code == 0, "\n".join(v.gezegd)
    assert instellingen.laad(config)["naam"] == "Alex"
    assert Path(paden["runtime"], "CLAUDE.md").exists()


def test_wizard_bestaand_opnieuw_maakt_back_up(tmp_path, inst):
    config = tmp_path / "vor.yaml"
    instellingen.opslaan(inst, config)
    # opnieuw beginnen, snel, naam, taal, tijdzone, geen Telegram, niet opslaan
    v = NepVrager(["3", "1", "Sam", "", "", "n", "n"])
    assert wizard.interactief(config, repo=REPO, zonder_claude=True, v=v) == 1
    assert list(tmp_path.glob("vor.yaml.bak-*"))
    assert instellingen.laad(config)["naam"] == "Alex"  # niet opgeslagen = niets veranderd


def test_wizard_afbreken_slaat_niets_op(tmp_path):
    v = NepVrager(["1"])  # daarna einde invoer
    assert wizard.interactief(tmp_path / "vor.yaml", repo=REPO, zonder_claude=True, v=v) == 130
    assert not (tmp_path / "vor.yaml").exists()


def test_check_meldt_ontbrekende_config(tmp_path, capsys):
    assert check_mod.toon(check_mod.controles(tmp_path / "vor.yaml", repo=REPO)) == 1
    assert "vor setup" in capsys.readouterr().out


def test_check_meldt_achterlopende_runtime_en_open_brain(tmp_path, inst, paden):
    config = tmp_path / "vor.yaml"
    instellingen.opslaan(inst, config)
    Path(paden["brain"], ".vor").mkdir(parents=True)
    Path(paden["brain"]).chmod(0o755)
    lijst = {c.naam: c for c in check_mod.controles(config, repo=REPO)}
    assert lijst["runtime"].status == check_mod.FOUT and "vor apply" in lijst["runtime"].oplossing
    assert lijst["brain"].status == check_mod.FOUT and "chmod 700" in lijst["brain"].oplossing


def test_over(capsys):
    assert cli.main(["over"]) == 0
    assert "/vœːr/" in capsys.readouterr().out


# ---------------------------------------------------------------- tijdzone


def test_tijdzone_standaard_en_controle(inst):
    assert inst["tijdzone"] == "Europe/Amsterdam"
    assert instellingen.controleer(inst) == []
    assert any(f.startswith("tijdzone") for f in instellingen.controleer({**inst, "tijdzone": "Mars/Olympus"}))
    assert any(f.startswith("tijdzone") for f in instellingen.controleer({**inst, "tijdzone": ""}))


def test_apply_maakt_timer_met_tijdzone(inst):
    inst = {**inst, "tijdzone": "Europe/London"}
    plan = apply_mod.maak_plan(inst, REPO)
    timer = plan.bestanden[Path(inst["paden"]["runtime"]) / "systemd" / "vor-slaapfase.timer"][0]
    assert "OnCalendar=*-*-* 03:00:00 Europe/London" in timer
    assert "{{" not in timer


def test_wizard_vraagt_opnieuw_bij_onbekende_tijdzone(tmp_path, paden, monkeypatch):
    monkeypatch.setattr(instellingen, "STANDAARD", {**instellingen.STANDAARD, "paden": paden})
    v = NepVrager(["1", "Alex", "", "Mars/Olympus", "Europe/Brussels", "n", "j"])
    assert wizard.interactief(tmp_path / "vor.yaml", repo=REPO, zonder_claude=True, v=v) == 0
    assert instellingen.laad(tmp_path / "vor.yaml")["tijdzone"] == "Europe/Brussels"


def test_setup_niet_interactief_met_tijdzone(tmp_path, paden, monkeypatch):
    monkeypatch.setattr(instellingen, "STANDAARD", {**instellingen.STANDAARD, "paden": paden})
    config = tmp_path / "vor.yaml"
    code = cli.main(["--config", str(config), "setup", "--non-interactive", "--naam", "Alex",
                     "--tijdzone", "Europe/Brussels", "--repo", str(REPO)])
    assert code == 0
    assert instellingen.laad(config)["tijdzone"] == "Europe/Brussels"


def test_check_meldt_afwijkende_systeemtijdzone(tmp_path, inst, monkeypatch):
    monkeypatch.setattr(check_mod, "_systeem_tijdzone", lambda: "UTC")
    lijst = check_mod._tijdzone_controles(inst, REPO)
    assert lijst[0].status == check_mod.WAARSCHUWING
    assert "timedatectl set-timezone Europe/Amsterdam" in lijst[0].oplossing
    monkeypatch.setattr(check_mod, "_systeem_tijdzone", lambda: "Europe/Amsterdam")
    assert check_mod._tijdzone_controles(inst, REPO)[0].status == check_mod.OK


# ---------------------------------------------------------------- profielen (ADR 0007)


@pytest.fixture
def met_gezin(inst):
    return {**inst, "profielen": {"gezin": {"naam": "Gezin", "kaders": ["gezin"]}}}


def test_profielen_controle(inst):
    ok = {**inst, "profielen": {"gezin": {"naam": "Gezin", "kaders": ["gezin"]}}}
    assert instellingen.controleer(ok) == []
    for slecht in (
        {"ik": {"naam": "x", "kaders": ["gezin"]}},
        {"Gezin": {"naam": "x", "kaders": ["gezin"]}},
        {"gezin": {"naam": "", "kaders": ["gezin"]}},
        {"gezin": {"naam": "x", "kaders": []}},
        {"gezin": {"naam": "x", "kaders": ["bestaat_niet"]}},
        {"gezin": {"naam": "x", "kaders": ["gezin"], "rechten": "alles"}},
        ["gezin"],
    ):
        assert any(f.startswith("profielen") for f in instellingen.controleer({**inst, "profielen": slecht})), slecht


def test_profielmap_krijgt_alleen_eigen_kaders_en_een_eigen_dagboek(met_gezin):
    plan = apply_mod.maak_plan(met_gezin, REPO)
    map_ = Path(met_gezin["paden"]["profielen"]) / "gezin"
    claude = plan.bestanden[map_ / "CLAUDE.md"][0]
    soul = plan.bestanden[map_ / "SOUL.md"][0]
    assert "`gezin`" in claude and "homelab" not in claude and "huis_sport_hobby" not in claude
    assert "eigen dagboek" in claude and "[[ID]]" not in claude and "onderzoeker" not in claude and "{{" not in claude + soul
    assert "Dit gesprek" in soul and "Proactief" not in soul
    # De eigenaar behoudt alles.
    eigen = plan.bestanden[Path(met_gezin["paden"]["runtime"]) / "CLAUDE.md"][0]
    assert "journal" in eigen and "homelab" in eigen and "Dit gesprek" not in eigen


def test_profiel_settings_en_mcp_zijn_beperkt(met_gezin):
    plan = apply_mod.maak_plan(met_gezin, REPO)
    map_ = Path(met_gezin["paden"]["profielen"]) / "gezin"
    settings = json.loads(plan.bestanden[map_ / ".claude" / "settings.json"][0])
    mcp = json.loads(plan.bestanden[map_ / ".mcp.json"][0])
    assert settings["env"]["VOR_KADERS"] == "gezin"
    assert mcp["mcpServers"]["vor"]["env"]["VOR_KADERS"] == "gezin"
    allow = settings["permissions"]["allow"]
    assert allow and all(r.startswith("mcp__vor__") for r in allow)
    assert "mcp__vor__journal" in allow and settings["permissions"]["ask"] == []
    assert settings["env"]["VOR_PROFIEL"] == mcp["mcpServers"]["vor"]["env"]["VOR_PROFIEL"] == "gezin"
    assert settings["enabledPlugins"] == {"telegram@claude-plugins-official": False}
    deny = settings["permissions"]["deny"]
    assert "Bash(vor profile:*)" in deny and "Bash(vor apply:*)" in deny  # koppelen beslist nooit het model
    assert any(r.startswith("Read(/") and "staat" in r for r in deny)       # koppelingen
    assert any(r.startswith("Read(/") and r.rstrip("*/)").endswith(Path(met_gezin["paden"]["env"]).parent.name)
               for r in deny)                                                # geheimen
    assert any(r.startswith("Read(/") and "brain" in r for r in deny)
    assert not (map_ / "agents").exists() and not any("agents" in str(p) for p in plan.bestanden if map_ in p.parents)
    # De eigenaar heeft het filter niet.
    eigen = json.loads(plan.bestanden[Path(met_gezin["paden"]["runtime"]) / ".claude" / "settings.json"][0])
    assert "VOR_KADERS" not in eigen["env"]
    assert "VOR_KADERS" not in json.loads(plan.bestanden[Path(met_gezin["paden"]["runtime"]) / ".mcp.json"][0])[
        "mcpServers"]["vor"]["env"]


def test_profielmap_mag_niet_in_de_werkmap_van_de_eigenaar(met_gezin, paden):
    fout = {**met_gezin, "paden": {**met_gezin["paden"], "profielen": paden["runtime"] + "/profielen"}}
    with pytest.raises(ValueError, match="werkregels van de eigenaar"):
        apply_mod.maak_plan(fout, REPO)


def test_apply_meldt_profielmap_zonder_profiel(met_gezin):
    res = apply_mod.voer_uit(apply_mod.maak_plan(met_gezin, REPO))
    assert (Path(met_gezin["paden"]["profielen"]) / "gezin" / "CLAUDE.md").exists()
    zonder = {**met_gezin, "profielen": {}}
    droog = apply_mod.voer_uit(apply_mod.maak_plan(zonder, REPO), droog=True)
    assert any("niet meer in vor.yaml" in m for m in droog.meldingen)


def test_cli_profiel_toevoegen_lijst_verwijder(tmp_path, inst, capsys):
    config = tmp_path / "vor.yaml"
    instellingen.opslaan(inst, config)
    basis = ["--config", str(config)]
    assert cli.main([*basis, "profiel", "toevoegen", "gezin", "--naam", "Gezin", "--kaders", "gezin"]) == 0
    assert cli.main([*basis, "profiel", "lijst"]) == 0
    uit = capsys.readouterr().out
    assert "gezin: Gezin (kaders: gezin)" in uit and "ik:" in uit
    assert cli.main([*basis, "profiel", "toevoegen", "slecht", "--naam", "X", "--kaders", "bestaat_niet"]) == 2
    assert cli.main([*basis, "profiel", "verwijder", "gezin"]) == 0
    assert instellingen.laad(config)["profielen"] == {}
    assert cli.main([*basis, "profiel", "verwijder", "gezin"]) == 2


def test_wizard_profielvraag_controleert_kaders_en_naam(paden):
    inst = instellingen.aanvullen({"naam": "Alex", "paden": paden})
    # ja; naam "ik" mag niet; "gezin" mag; aanspreeknaam; onbekend kader; geldig kader; geen tweede profiel
    v = NepVrager(["j", "ik", "gezin", "Gezin", "bestaat_niet", "gezin", "n"])
    uit = wizard.vraag_profielen(v, inst)
    assert uit == {"gezin": {"naam": "Gezin", "kaders": ["gezin"]}}
    gezegd = "\n".join(v.gezegd)
    assert "niet 'ik'" in gezegd and "minstens één kader" in gezegd
    assert instellingen.controleer({**inst, "profielen": uit}) == []


def test_wizard_zonder_extra_profiel_laat_profielen_leeg(paden):
    inst = instellingen.aanvullen({"naam": "Alex", "paden": paden})
    assert wizard.vraag_profielen(NepVrager(["n"]), inst) == {}


def test_apply_zet_de_limietmeter_in_de_runtime_map(inst, paden):
    Path(paden["brain"], ".vor").mkdir(parents=True)
    apply_mod.voer_uit(apply_mod.maak_plan(inst, REPO))
    mod = Path(paden["runtime"]) / "mods" / "vor-meter"
    assert (mod / ".claude-plugin" / "plugin.json").exists() and (mod / "hooks" / "register.ts").exists()
    assert not list(mod.rglob("*.test.ts"))  # tests horen in de repo, niet in de runtime
