"""Tests voor de limietmeter: lezen, oud, check, en dat de mod naar de runtime-map en de sessies gaat."""

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vor_mcp import check, limiet

REPO = Path(__file__).resolve().parents[2]


def schrijf(staat: Path, minuten_geleden: int = 1, **procenten):
    nu = datetime.now(timezone.utc) - timedelta(minutes=minuten_geleden)
    staat.mkdir(parents=True, exist_ok=True)
    (staat / "limiet.json").write_text(json.dumps({
        "bijgewerkt": nu.isoformat().replace("+00:00", "Z"),
        "vensters": [{"soort": k, "procent": v, "reset": "2026-12-14T00:00:00Z"} for k, v in procenten.items()],
    }))


def test_lezen_samenvatten_en_oud(tmp_path):
    assert limiet.lees(tmp_path) is None
    schrijf(tmp_path, five_hour=13, seven_day=38.5)
    m = limiet.lees(tmp_path)
    assert limiet.samenvatting(m) == "vijfuurs 13%, zevendaags 38.5%" and limiet.hoogste(m) == 38.5
    assert not limiet.is_oud(m)
    schrijf(tmp_path, minuten_geleden=200, five_hour=13)
    assert limiet.is_oud(limiet.lees(tmp_path))


def test_half_geschreven_of_kapot_bestand_is_geen_meting(tmp_path):
    (tmp_path / "limiet.json").write_text('{"bijgewerkt": "2026-12-10T1')
    assert limiet.lees(tmp_path) is None
    (tmp_path / "limiet.json").write_text(json.dumps({"bijgewerkt": "x", "vensters": []}))
    assert limiet.lees(tmp_path) is None


def test_check_meldt_ok_waarschuwing_en_niets(tmp_path):
    inst = {"paden": {"staat": str(tmp_path)}}
    assert check._limiet_controles(inst)[0].status == check.OVERGESLAGEN
    schrijf(tmp_path, five_hour=13, seven_day=38)
    assert check._limiet_controles(inst)[0].status == check.OK
    schrijf(tmp_path, five_hour=85, seven_day=38)
    assert check._limiet_controles(inst)[0].status == check.WAARSCHUWING


def test_plugin_env_wijst_naar_de_mod_in_de_runtime_map():
    assert limiet.plugin_env("/home/vor/runtime") == {"CLAUDE_CODE_PLUGIN_DIRS": "/home/vor/runtime/mods/vor-meter"}


def test_de_mod_in_de_repo_heeft_een_manifest_en_een_module():
    mod = REPO / "agent" / "mods" / "vor-meter"
    assert json.loads((mod / ".claude-plugin" / "plugin.json").read_text())["name"] == "vor-meter"
    assert json.loads((mod / "hooks" / "hooks.json").read_text())["modules"] == ["./register.ts"]
    assert "session.measure" in (mod / "hooks" / "register.ts").read_text()
    assert "CLAUDE_CODE_PLUGIN_DIRS" in (REPO / "scripts" / "vor-nacht").read_text()
