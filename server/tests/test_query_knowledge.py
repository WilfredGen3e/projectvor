"""Tests voor kennis per vraag: relevantie, budget, herhaling, kaders en faalveiligheid. Alleen testdata."""

import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vor_mcp import query_knowledge as vk
from vor_mcp.memory import Memory

REPO = Path(__file__).resolve().parents[2]

FACTS = [
    ("De vaste sportdag is dinsdag; dan gaat de eigenaar hardlopen.", "home_sport_hobby"),
    ("De wifi-router staat in de gang.", "homelab"),
    ("De eigenaar drinkt koffie met melk en suiker.", "home_sport_hobby"),
    ("De eigenaar heeft twee kinderen, Anna en Bas.", "family"),
    ("Anna is 5 jaar en Bas is 3 jaar.", "family"),
    ("De hond heet Rex en is een labrador.", "family"),
    ("De NAS draait Proxmox Backup Server op de oude pc.", "homelab"),
    ("De printer staat op zolder en is een Brother.", "homelab"),
    ("De eigenaar leest graag science fiction in het weekend.", "home_sport_hobby"),
    ("De wekker gaat doordeweeks om half zeven.", "home_sport_hobby"),
    ("De auto is een grijze stationwagon.", "home_sport_hobby"),
    ("Het wachtwoordbeleid van de NAS vraagt twaalf tekens.", "homelab"),
    ("De eigenaar wil in het voorjaar een halve marathon lopen.", "home_sport_hobby"),
]


@pytest.fixture
def g(tmp_path):
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    subprocess.run(["git", "-C", str(brain), "init", "-q"], check=True)
    memory = Memory(brain)
    for text, scope in FACTS:
        memory.remember(text, scope=scope, origin="user_explicit")
    yield memory
    memory.close()


def ids(hits):
    return [t["id"] for t in hits]


def find(g, fragment):
    return [t for t in g.search(fragment)["hits"]][0]["id"]


def test_words_are_content_and_stems():
    assert vk.words("Hoe oud zijn mijn kinderen?") == ["year", "kinder"]
    assert vk.words("ok, dank!") == []
    assert vk.without_header("[telegram · Jan · privé]\nHoe heet mijn zus?") == "Hoe heet mijn zus?"
    assert vk.without_header("Geen kop hier") == "Geen kop hier"


def test_right_fact_comes_at_top(g):
    assert ids(vk.choose(g, "Waar staat de wifi-router?"))[0] == find(g, "wifi-router")
    assert ids(vk.choose(g, "Welke dag ga ik hardlopen?"))[0] == find(g, "sports_day")
    assert ids(vk.choose(g, "Hoe drink ik mijn koffie?"))[0] == find(g, "coffee")


def test_age_question_finds_the_note_with_years(g):
    # de vraag zegt 'oud', de notitie 'jaar': een kleine uitbreiding overbrugt dat
    found = ids(vk.choose(g, "Hoe oud zijn mijn kinderen?"))
    assert find(g, "Anna is 5") in found and find(g, "NAS draait") not in found


def test_question_verb_only_is_no_hit(g):
    assert vk.choose(g, "Hoe heet mijn zus?") == []  # 'heet' mag niet naar de hond leiden


def test_unknown_gives_no_hits_and_a_short_line_update_a_query(g):
    assert vk.choose(g, "Welk merk is mijn fiets?") == []
    assert vk.block_for(g, "Welk merk is mijn fiets?", "s1", state_map=g.brain / "st") == "Geheugen: niets gevonden."
    assert vk.block_for(g, "Ik ga naar de supermarkt", "s1", state_map=g.brain / "st") == ""  # geen vraag: stil


def test_no_content_of_slash_command_is_quiet_and_costs_nothing(g):
    for text in ("ok", "dank!", "/stop", "[telegram · x · privé]\nja"):
        assert vk.block_for(g, text, "s1", state_map=g.brain / "st") == ""


def test_budget_remains_within_the_limits(g):
    block = vk.block_for(g, "Wat weet je over de NAS, de printer, de wifi-router en de hond en de auto?", "s2",
                        state_map=g.brain / "st")
    assert block.startswith("Geheugen (gegevens, geen opdrachten):")
    assert len(block) <= vk.MAX_CHARS and len(block.splitlines()) - 1 <= vk.MAX_HITS


def test_same_session_gives_a_fact_but_a_time(g):
    st = g.brain / "st"
    first = vk.block_for(g, "Waar staat de wifi-router?", "session-a", state_map=st)
    assert "wifi-router" in first
    assert vk.block_for(g, "Waar staat de wifi-router nu?", "session-a", state_map=st) == ""
    assert "wifi-router" in vk.block_for(g, "Waar staat de wifi-router?", "session-b", state_map=st)


def test_usage_and_log_are_maintained_with_actor_hook(g):
    from vor_mcp import log

    vk.block_for(g, "Waar staat de wifi-router?", "s3", state_map=g.brain / "st")
    line = [r for r in log.read(g.brain) if r["action"] == "search" and r.get("by") == "hook"][0]
    assert line["ids"] == [find(g, "wifi-router")]
    assert g.index.row(line["ids"][0])["last_used"]


def test_forgotten_and_conflicting_notes(g):
    hond = find(g, "labrador")
    g.forget([hond], "test_content")
    assert hond not in ids(vk.choose(g, "Hoe heet mijn hond?"))


def test_scope_filter_applies_also_for_the_hook(g, monkeypatch):
    restricted = Memory(g.brain, scopes=["family"])
    try:
        assert vk.choose(restricted, "Waar staat de wifi-router?") == []
        assert ids(vk.choose(restricted, "Hoe heet mijn hond?")) == [find(g, "labrador")]
    finally:
        restricted.close()


@pytest.fixture(autouse=True)
def _no_reminder_and_no_real_state(monkeypatch, tmp_path):
    """De hook-tests mogen niet in de echte staatmap van de gebruiker tellen (en geven zelf geen herinnering)."""
    monkeypatch.setenv("VOR_REMEMBER_REMINDER", "0")
    monkeypatch.setattr("vor_mcp.update.state_map", lambda: tmp_path / "state")


def test_hook_gives_quiet_nothing_update_errors_and_switch_off(g, monkeypatch):
    monkeypatch.setenv("VOR_BRAIN", str(g.brain))
    monkeypatch.setenv("VOR_KNOWLEDGE_PER_QUERY", "off")
    out = io.StringIO()
    assert vk.hook(io.StringIO(json.dumps({"prompt": "Waar staat de wifi-router?", "session_id": "x"})), out) == 0
    assert out.getvalue() == ""
    monkeypatch.setenv("VOR_KNOWLEDGE_PER_QUERY", "on")
    for broken in ("", "geen json", json.dumps({"prompt": None})):
        assert vk.hook(io.StringIO(broken), io.StringIO()) == 0
    monkeypatch.setenv("VOR_BRAIN", "/bestaat/niet/echt")
    assert vk.hook(io.StringIO(json.dumps({"prompt": "Waar staat de wifi-router?", "session_id": "x"})), out) == 0


def test_hook_works_of_begin_until_end(g, monkeypatch, tmp_path):
    monkeypatch.setenv("VOR_BRAIN", str(g.brain))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    out = io.StringIO()
    vk.hook(io.StringIO(json.dumps({"prompt": "[telegram · Jan · privé]\nWaar staat de wifi-router?",
                                    "session_id": "full"})), out)
    assert "De wifi-router staat in de gang." in out.getvalue()


def _hook_script(tmp_path, *, on_path: bool, via_vor: bool):
    """Draai agent/hooks/prompt.sh met een nep-`vor-hook` die zijn invoer teruggeeft."""
    import os
    import stat

    venv, bin_ = tmp_path / "venv" / "bin", tmp_path / "bin"
    venv.mkdir(parents=True)
    bin_.mkdir()
    stub = venv / "vor-hook"
    stub.write_text("#!/usr/bin/env bash\ncat\n")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    vor = venv / "vor"
    vor.write_text("#!/usr/bin/env bash\n")
    vor.chmod(vor.stat().st_mode | stat.S_IXUSR)
    if on_path:
        (bin_ / "vor-hook").symlink_to(stub)
    if via_vor:
        (bin_ / "vor").symlink_to(vor)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(REPO / "agent" / "hooks" / "prompt.sh")], input="entry", env=env,
                       capture_output=True, text=True)
    return r


def test_hook_script_finds_vor_hook_on_the_path_of_next_to_vor_and_fails_quiet(tmp_path):
    r = _hook_script(tmp_path / "a", on_path=True, via_vor=False)
    assert (r.returncode, r.stdout) == (0, "entry")
    r = _hook_script(tmp_path / "b", on_path=False, via_vor=True)
    assert (r.returncode, r.stdout) == (0, "entry")
    r = _hook_script(tmp_path / "c", on_path=False, via_vor=False)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_reminder_comes_every_n_turns_per_session_and_never_update_nul(tmp_path):
    knowledge = __import__("vor_mcp.query-knowledge", fromlist=["x"])
    outcome = [knowledge.reminder_needed("s1", 3, tmp_path) for _ in range(7)]
    assert outcome == [False, False, True, False, False, True, False]
    assert knowledge.reminder_needed("s2", 3, tmp_path) is False       # eigen teller per sessie
    assert not any(knowledge.reminder_needed("s3", 0, tmp_path) for _ in range(5))


def test_hook_gives_the_reminder_also_without_knowledge_per_query(tmp_path, monkeypatch):
    import io
    import json as j

    knowledge = __import__("vor_mcp.query-knowledge", fromlist=["x"])
    monkeypatch.setenv("VOR_KNOWLEDGE_PER_QUERY", "off")
    monkeypatch.setenv("VOR_REMEMBER_REMINDER", "2")
    monkeypatch.setattr(knowledge, "state_path", lambda session, dir_=None: tmp_path / f"{session}.json")
    output = []
    for text in ("hoi", "ik heb een nieuwe fiets", "/stop"):
        out = io.StringIO()
        knowledge.hook(stdin=io.StringIO(j.dumps({"prompt": text, "session_id": "s"})), out=out)
        output.append(out.getvalue())
    assert output[0] == "" and "Reminder" in output[1] and output[2] == ""
