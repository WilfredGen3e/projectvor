"""Tests voor vor toets: vragenbestand, zoekmeting, alleen leestools, bewaren en vergelijken."""

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from vor_mcp import toets
from vor_mcp.brug import Resultaat
from vor_mcp.geheugen import Geheugen

REPO = Path(__file__).resolve().parents[2]
FEIT = "De VM-disks van het cluster staan op een NFS-share van een oude pc."


@pytest.fixture
def inst(tmp_path):
    runtime = tmp_path / "runtime"
    (runtime / ".claude").mkdir(parents=True)
    (runtime / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": [
        "mcp__vor__search", "mcp__vor__read", "mcp__vor__remember", "mcp__vor__journal", "mcp__vor__confirm",
        "Bash(vor search:*)", "Bash(vor read:*)", "Bash(vor inbox:*)", "Edit(./workspace/**)", "WebSearch"]}}))
    return {"paden": {"staat": str(tmp_path / "staat"), "runtime": str(runtime), "brain": str(tmp_path / "brain")}}


def schrijf_vragen(inst, tekst):
    pad = toets.toets_map(inst) / "vragen.yaml"
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(tekst)


def test_voorbeeld_wordt_gemaakt_en_overschrijft_niets(inst):
    pad = toets.maak_voorbeeld(inst)
    assert pad.stat().st_mode & 0o777 == 0o600
    assert toets.lees_vragen(inst)[0].nr == 1
    with pytest.raises(toets.ToetsFout, match="bestaat al"):
        toets.maak_voorbeeld(inst)


def test_vragenbestand_wordt_gecontroleerd(inst):
    with pytest.raises(toets.ToetsFout, match="bestaat niet"):
        toets.lees_vragen(inst)
    schrijf_vragen(inst, "- vraag: 'zonder antwoord'\n")
    with pytest.raises(toets.ToetsFout, match="vraag 1 mist"):
        toets.lees_vragen(inst)
    schrijf_vragen(inst, "- vraag: a\n  verwacht: b\n- vraag: c\n  verwacht: d\n")
    assert [v.nr for v in toets.selecteer(toets.lees_vragen(inst), [2])] == [2]
    with pytest.raises(toets.ToetsFout, match="onbekend vraagnummer"):
        toets.selecteer(toets.lees_vragen(inst), [9])


def test_model_krijgt_alleen_leestools_en_een_schone_omgeving(inst):
    cwd, env, toegestaan = toets.omgeving(inst, {"HOME": "/h", "TELEGRAM_BOT_TOKEN": "x", "VOR_KADERS": "gezin"})
    assert sorted(toegestaan) == ["Bash(vor read:*)", "Bash(vor search:*)", "mcp__vor__read", "mcp__vor__search"]
    assert "TELEGRAM_BOT_TOKEN" not in env and "VOR_KADERS" not in env
    assert env["VOR_BRAIN"] == inst["paden"]["brain"] and env["HOME"] == "/h"


def test_vragen_stellen_in_verse_sessie_zonder_verwacht_antwoord(inst):
    aanroepen = []

    class Nep:
        def uitvoeren(self, **kw):
            aanroepen.append(kw)
            return Resultaat(tekst="Met melk.", sessie="s1")

    schrijf_vragen(inst, "- vraag: Hoe drink ik koffie?\n  verwacht: geheim-antwoord\n")
    rijen = toets.stel_vragen(inst, toets.lees_vragen(inst), Nep(), basis_env={})
    assert aanroepen[0]["sessie"] is None
    assert "geheim-antwoord" not in aanroepen[0]["prompt"] and "Hoe drink ik koffie?" in aanroepen[0]["prompt"]
    assert rijen[0]["antwoord"] == "Met melk." and rijen[0]["oordeel"] is None


def test_oordelen_bewaren_en_score(inst):
    rijen = [{"nr": 1, "vraag": "a", "verwacht": "b", "antwoord": "c", "fout": None, "duur": 1, "oordeel": None},
             {"nr": 2, "vraag": "d", "verwacht": "e", "antwoord": "f", "fout": None, "duur": 1, "oordeel": None},
             {"nr": 3, "vraag": "g", "verwacht": "h", "antwoord": "i", "fout": None, "duur": 1, "oordeel": None}]
    antwoorden = iter(["x", "j", "n", "s"])
    toets.oordeel_vragen(rijen, invoer=lambda _: next(antwoorden), uit=open("/dev/null", "w"))
    assert [r["oordeel"] for r in rijen] == [True, False, None]
    assert toets.score({"modus": "draai", "vragen": rijen}) == "goed: 1/2 (1 niet beoordeeld)"
    pad = toets.bewaar(inst, "draai", rijen, "abc1234", nu=datetime(2026, 12, 9, 22, 0, tzinfo=timezone.utc))
    assert pad.name == "20261209-220000-draai.json" and pad.stat().st_mode & 0o777 == 0o600
    assert toets.runs(inst)[0]["versie"] == "abc1234"


def test_zoekmeting_in_code(inst, tmp_path):
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    subprocess.run(["git", "-C", str(brain), "init", "-q"], check=True)
    g = Geheugen(brain)
    try:
        id_ = g.onthoud(FEIT, kader="homelab")["id"]
        schrijf_vragen(inst, f"- vraag: Waar staan de VM-disks?\n  verwacht: NFS\n  notitie: {id_}\n"
                             "- vraag: Iets zonder notitie\n  verwacht: x\n"
                             "- vraag: Welke kleur heeft de zon?\n  verwacht: geel\n  notitie: K-9999\n")
        rijen = toets.meet_zoeken(g, toets.lees_vragen(inst))
    finally:
        g.sluit()
    assert rijen[0]["rang"] == 1 and rijen[1]["overgeslagen"] and rijen[2]["rang"] is None
    assert toets.score({"modus": "zoek", "vragen": rijen}) == "beste 1: 1/2, beste 5: 1/2"


def test_verschil_tussen_twee_runs(inst):
    def run(*oordelen):
        return {"modus": "draai", "vragen": [{"nr": i, "vraag": f"v{i}", "oordeel": o} for i, o in enumerate(oordelen, 1)]}

    regels = toets.verschil(run(False, True, None, True), run(True, False, True, True))
    assert regels == ["  vraag 1: fout → goed  (v1)", "  vraag 2: goed → fout  (v2)"]


def test_verbruik_wordt_vastgelegd_en_gemiddeld(inst):
    from vor_mcp.brug import verbruik

    data = {"num_turns": 3, "total_cost_usd": 0.02, "usage": {"input_tokens": 5, "output_tokens": 40,
                                                              "cache_read_input_tokens": 9000}}
    assert verbruik(data) == {"beurten": 3, "invoer": 5, "cache_gelezen": 9000, "cache_gemaakt": None,
                              "uitvoer": 40, "kosten": 0.02}
    assert verbruik({}) == {k: None for k in ("beurten", "invoer", "cache_gelezen", "cache_gemaakt", "uitvoer", "kosten")}

    class Nep:
        def uitvoeren(self, **kw):
            return Resultaat(tekst="x", meta=verbruik(data))

    schrijf_vragen(inst, "- vraag: a\n  verwacht: b\n- vraag: c\n  verwacht: d\n")
    rijen = toets.stel_vragen(inst, toets.lees_vragen(inst), Nep(), basis_env={})
    toets.bewaar(inst, "draai", rijen, "abc", label="hook uit")
    run = toets.runs(inst)[0]
    assert run["label"] == "hook uit" and toets.verbruik_totaal(run)["beurten"] == 3
    assert "beurten 3.0" in toets.verbruik_tekst(run) and "$0.0200" in toets.verbruik_tekst(run)
