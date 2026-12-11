"""The look in the terminal: welcome screen and status line. Best effort, without colour when there is no terminal."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import apply as apply_mod
from vor_mcp import terminal

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def inst(tmp_path):
    brain, state = tmp_path / "brain", tmp_path / "state"
    (brain / ".vor" / "log").mkdir(parents=True)
    state.mkdir()
    con = sqlite3.connect(brain / ".vor" / "index.db")
    con.execute("CREATE TABLE notes (id TEXT, type TEXT, status TEXT)")
    con.executemany("INSERT INTO notes VALUES (?,?,?)", [
        ("K-000001", "knowledge", "active"), ("K-000002", "knowledge", "active"), ("K-000003", "knowledge", "conflict"),
        ("K-000004", "knowledge", "archived"), ("S-000001", "source", "active"), ("D-2026-12-11", "journal", "active")])
    con.commit()
    con.close()
    (brain / ".vor" / "log" / "2026-12.jsonl").write_text(
        json.dumps({"t": (NOW - timedelta(hours=9)).isoformat(), "action": "sleep_phase"}) + "\n")
    (state / "limit.json").write_text(json.dumps({"updated": NOW.isoformat(), "windows": [
        {"kind": "seven_day", "percent": 48, "reset": (NOW + timedelta(days=3)).isoformat()}]}))
    return {"name": "Alex", "timezone": "Europe/Amsterdam", "paths": {"brain": str(brain), "state": str(state)},
            "budget": {"background_stops_at": {"seven_day": 70, "five_hour": 80}}}


def test_collect_counts_notes_conflicts_and_last_night(inst):
    d = terminal.collect(inst, NOW)
    assert d["notes"] == 3 and d["conflicts"] == 1 and d["limits"] == {"seven_day": 48}
    assert d["sleep"] == NOW - timedelta(hours=9)


def test_status_line_has_the_numbers_and_no_colour_without_a_terminal(inst):
    line = terminal.status_line(inst, NOW)
    assert "🧠 3" in line and "⚠️ 1" in line and "⚡ week 48%" in line and "🌙 9 h ago" in line
    assert "\033" not in line
    assert "\033" in terminal.status_line(inst, NOW, colour=True)


def test_the_status_line_turns_red_near_the_budget(inst):
    (__import__("pathlib").Path(inst["paths"]["state"]) / "limit.json").write_text(json.dumps({"updated": NOW.isoformat(), "windows": [
        {"kind": "seven_day", "percent": 75, "reset": (NOW + timedelta(days=1)).isoformat()}]}))
    assert terminal._RED in terminal.status_line(inst, NOW, colour=True)


def test_banner_shows_the_eye_the_name_and_the_facts(inst):
    text = terminal.banner(inst, NOW, colour=False)
    assert "V Ö R  ·  Alex" in text and "3 notes" in text and "1 open conflict" in text
    assert "48% of your subscription" in text and "\033" not in text and any(c.isdigit() for c in text.splitlines()[3])


def test_without_a_brain_or_measurement_it_does_not_break(tmp_path):
    inst = {"paths": {"brain": str(tmp_path / "none"), "state": str(tmp_path / "none2")}}
    assert "Vör" in terminal.status_line(inst, NOW)
    assert "no open conflicts" in terminal.banner(inst, NOW, colour=False)


def test_no_colour_when_asked_not_to(monkeypatch):
    class Tty:
        def isatty(self):
            return True

    assert terminal.use_colour(Tty()) is True
    monkeypatch.setenv("NO_COLOR", "1")
    assert terminal.use_colour(Tty()) is False


def test_apply_gives_the_owner_a_status_line_and_spinner_texts_but_not_a_profile(tmp_path):
    from pathlib import Path

    from vor_mcp import settings

    repo = Path(__file__).resolve().parents[2]
    inst = settings.supplement({"name": "Alex", "paths": {
        "brain": str(tmp_path / "b"), "runtime": str(tmp_path / "r"), "env": str(tmp_path / "e"),
        "profiles": str(tmp_path / "p"), "state": str(tmp_path / "s")}})
    w = apply_mod.values(inst)
    owner = json.loads(apply_mod._settings(repo, w))
    assert owner["statusLine"]["command"] == "vor statusline"
    assert owner["spinnerVerbs"]["verbs"] == terminal.SPINNER_VERBS
    profile = json.loads(apply_mod._settings(repo, w, scopes=["family"], profile="family"))
    assert "statusLine" not in profile


def test_the_brain_is_made_of_digits_has_a_fixed_size_and_turns():
    a, b = terminal.brain_frame(0.6, colour=False), terminal.brain_frame(2.0, colour=False)
    assert len(a) == terminal.BRAIN_HEIGHT and all(len(line) == terminal.BRAIN_WIDTH for line in a)
    assert set("".join(a)) <= set("0123456789ABCDEF ") and a != b and a == terminal.brain_frame(0.6, colour=False)
    assert "\033[38;5;" in "".join(terminal.brain_frame(0.6, colour=True))


def test_the_intro_plays_frames_and_always_restores_the_cursor():
    class Tty(__import__("io").StringIO):
        def isatty(self):
            return True

    out, naps = Tty(), []
    terminal.intro(out, frames=5, delay=0.01, sleep=naps.append)
    text = out.getvalue()
    assert len(naps) == 5 and text.startswith("\033[?25l") and text.endswith("\033[?25h")
    assert text.count("\033[11A") == 5      # 4 frames move back up, plus the final clear


def test_the_intro_stays_silent_without_a_terminal_or_when_switched_off(monkeypatch):
    import io

    out = io.StringIO()
    terminal.intro(out, frames=3, sleep=lambda s: None)
    assert out.getvalue() == ""

    class Tty(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setenv("VOR_NO_INTRO", "1")
    out = Tty()
    terminal.intro(out, frames=3, sleep=lambda s: None)
    assert out.getvalue() == ""
