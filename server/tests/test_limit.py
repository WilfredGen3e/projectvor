"""Tests for the limit meter: reading, old, check, and that the mod goes to the runtime folder and the sessions."""

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vor_mcp import check, limit

REPO = Path(__file__).resolve().parents[2]


def write(state: Path, minutes_ago: int = 1, **procenten):
    now = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    state.mkdir(parents=True, exist_ok=True)
    (state / "limit.json").write_text(json.dumps({
        "updated": now.isoformat().replace("+00:00", "Z"),
        "windows": [{"kind": k, "percent": v, "reset": "2026-12-14T00:00:00Z"} for k, v in procenten.items()],
    }))


def test_reading_summarize_and_old(tmp_path):
    assert limit.read(tmp_path) is None
    write(tmp_path, five_hour=13, seven_day=38.5)
    m = limit.read(tmp_path)
    assert limit.summary(m) == "five_hour 13%, seven_day 38.5%" and limit.highest(m) == 38.5
    assert not limit.is_old(m)
    write(tmp_path, minutes_ago=200, five_hour=13)
    assert limit.is_old(limit.read(tmp_path))


def test_half_written_of_broken_file_is_no_measurement(tmp_path):
    (tmp_path / "limit.json").write_text('{"bijgewerkt": "2026-12-10T1')
    assert limit.read(tmp_path) is None
    (tmp_path / "limit.json").write_text(json.dumps({"updated": "x", "windows": []}))
    assert limit.read(tmp_path) is None


def test_check_reports_ok_warning_and_nothing(tmp_path):
    inst = {"paths": {"state": str(tmp_path)}}
    assert check._limit_checks(inst)[0].status == check.SKIPPED
    write(tmp_path, five_hour=13, seven_day=38)
    assert check._limit_checks(inst)[0].status == check.OK
    write(tmp_path, five_hour=85, seven_day=38)
    assert check._limit_checks(inst)[0].status == check.WARNING


def test_plugin_env_points_to_the_mod_in_the_runtime_dir():
    assert limit.plugin_env("/home/vor/runtime") == {"CLAUDE_CODE_PLUGIN_DIRS": "/home/vor/runtime/mods/vor-meter"}


def test_the_mod_in_the_repo_has_a_manifest_and_a_module():
    mod = REPO / "agent" / "mods" / "vor-meter"
    assert json.loads((mod / ".claude-plugin" / "plugin.json").read_text())["name"] == "vor-meter"
    assert json.loads((mod / "hooks" / "hooks.json").read_text())["modules"] == ["./register.ts"]
    assert "session.measure" in (mod / "hooks" / "register.ts").read_text()
    assert "CLAUDE_CODE_PLUGIN_DIRS" in (REPO / "scripts" / "vor-night").read_text()
