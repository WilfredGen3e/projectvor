"""The scope filter (ADR 0007): a restricted session sees only its own scopes, nowhere a trace of the rest."""

import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from vor_mcp import cli, server
from vor_mcp.memory import Memory, MemoryFault
from vor_mcp.index_md import create_index_md

REPO = Path(__file__).resolve().parents[2]
SECRET_FACT = "The VM disks of the cluster are on an NFS share on an old PC."
FAMILY_FACT = "The children go swimming on Wednesday at four o'clock."


@pytest.fixture
def brain(tmp_path):
    path = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", path)
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    return path


@pytest.fixture
def owner(brain):
    g = Memory(brain, today=lambda: date(2026, 12, 9))
    g.remember(SECRET_FACT, scope="homelab")        # K-000001
    g.remember(FAMILY_FACT, scope="family")           # K-000002
    g.relate("K-000002", "about", "K-000001")
    yield g
    g.close()


@pytest.fixture
def family(brain, owner):
    g = Memory(brain, scopes=["family"], today=lambda: date(2026, 12, 9))
    yield g
    g.close()


def test_search_shows_only_own_scopes(owner, family):
    assert [t["id"] for t in owner.search("NFS")["hits"]] == ["K-000001"]
    assert family.search("NFS")["hits"] == []
    assert [t["id"] for t in family.search("swimming")["hits"]] == ["K-000002"]


def test_error_messages_betray_not_which_scopes_exist(family):
    # An existing but forbidden scope gives the same message as a scope that does not exist.
    with pytest.raises(MemoryFault) as forbidden:
        family.search("NFS", scope="homelab")
    with pytest.raises(MemoryFault) as nonexistent:
        family.search("NFS", scope="nowhere")
    assert str(forbidden.value).replace("homelab", "X") == str(nonexistent.value).replace("nowhere", "X")
    assert "home_sport_hobby" not in str(forbidden.value)
    with pytest.raises(MemoryFault) as e:
        family.remember("Something about the NAS.", scope="homelab")
    assert "home_sport_hobby" not in str(e.value) and "choose from family" in str(e.value)


def test_read_outside_filter_is_same_if_exists_not(family):
    with pytest.raises(MemoryFault) as hidden:
        family.read("K-000001")
    with pytest.raises(MemoryFault) as nonexistent:
        family.read("K-000099")
    assert str(hidden.value).replace("K-000001", "X") == str(nonexistent.value).replace("K-000099", "X")


def test_relations_to_invisible_notes_exist_not(owner, family):
    assert [r["id"] for r in owner.read("K-000002")["relations"]] == ["K-000001"]
    assert family.read("K-000002")["relations"] == []


def test_remember_sees_no_candidates_outside_the_filter(family):
    # The same text as the homelab note: the owner would get "check", the family session would not.
    r = family.remember(SECRET_FACT, scope="family")
    assert r["status"] == "new"


def test_remember_target_relate_and_confirm_outside_the_filter_fail(family):
    with pytest.raises(MemoryFault, match="does not exist"):
        family.remember("This is not right.", scope="family", verdict="pushback", target="K-000001")
    with pytest.raises(MemoryFault, match="does not exist"):
        family.remember("Gevolgtrekking.", scope="family", type_="insight", follows_from=["K-000001"])
    with pytest.raises(MemoryFault, match="does not exist"):
        family.relate("K-000002", "about", "K-000001")
    with pytest.raises(MemoryFault, match="does not exist"):
        family.confirm("K-000001", explicit=True)
    with pytest.raises(MemoryFault, match="does not exist"):
        family.resolve_conflict("K-000001", "K-000002")


def test_conflicts_outside_the_filter_are_invisible(owner, family):
    owner.remember("The VM disks are on the NAS.", scope="homelab", verdict="pushback", target="K-000001")
    assert owner.conflicts()["count"] == 1
    assert family.conflicts()["count"] == 0
    assert "Open conflicten" not in create_index_md(family, family.scopes)


def test_journal_is_not_available_for_a_restricted_session(owner, family):
    owner.journal("write", "Discussed [[K-000001]] today.")
    with pytest.raises(MemoryFault, match="not available"):
        family.journal("read")
    with pytest.raises(MemoryFault, match="not available"):
        family.journal("write", "line")


def test_index_for_restricted_session_contains_no_other_scopes(owner, family):
    owner.remember("Koffie zwart.", scope="family", type_="preference")
    text = create_index_md(family, family.scopes)
    assert "swimming" in text and "NFS" not in text and "homelab" not in text and "D-2026" not in text
    assert "NFS" in create_index_md(owner)


def test_writing_in_restricted_session_lets_the_full_index_md_intact(brain, owner, family):
    family.remember("Groceries we do on Saturday.", scope="family")
    index = (brain / "INDEX.md").read_text(encoding="utf-8")
    assert "NFS" in index and "Groceries" in index  # complete for the owner, not the filtered one


def test_unknown_of_empty_filter_fails_closed(brain, owner):
    with pytest.raises(MemoryFault, match="unknown scope"):
        Memory(brain, scopes=["exists-not"])
    empty = Memory(brain, scopes=[])
    try:
        assert empty.search("NFS")["hits"] == [] and empty.search("swimming")["hits"] == []
        with pytest.raises(MemoryFault):
            empty.remember("Something.", scope="family")
    finally:
        empty.close()


def test_scopes_from_environment(monkeypatch):
    monkeypatch.delenv("VOR_SCOPES", raising=False)
    assert server.scopes_from_environment() is None
    monkeypatch.setenv("VOR_SCOPES", "")
    assert server.scopes_from_environment() == []
    monkeypatch.setenv("VOR_SCOPES", "family, homelab")
    assert server.scopes_from_environment() == ["family", "homelab"]


def test_cli_index_text_follows_vor_scopes(brain, owner, monkeypatch, capsys):
    monkeypatch.setenv("VOR_SCOPES", "family")
    assert cli.main(["--brain", str(brain), "index-text"]) == 0
    out = capsys.readouterr().out
    assert "swimming" in out and "NFS" not in out
    monkeypatch.delenv("VOR_SCOPES")
    assert cli.main(["--brain", str(brain), "index-text"]) == 0
    assert "NFS" in capsys.readouterr().out


def test_cli_search_respects_vor_scopes(brain, owner, monkeypatch, capsys):
    monkeypatch.setenv("VOR_SCOPES", "family")
    cli.main(["--brain", str(brain), "search", "NFS"])
    assert "K-000001" not in capsys.readouterr().out


def _profile(brain, name, scopes=("family",)):
    return Memory(brain, scopes=list(scopes), profile=name, today=lambda: date(2026, 12, 9))


def test_elk_profile_has_a_own_journal(brain, owner):
    owner.journal("write", "Secret plan of the owner.")
    family, guest = _profile(brain, "family"), _profile(brain, "guest")
    assert family.journal("read")["status"] == "empty"
    family.journal("write", "Swimming lesson moved.")
    family.journal("write", "Also discussed the pizza.")
    text = family.journal("read")["text"]
    assert "Swimming lesson" in text and "pizza" in text and "Secret plan" not in text
    assert guest.journal("read")["status"] == "empty"
    assert "Swimming lesson" not in owner.journal("read")["text"]
    assert owner.search("lesson moved")["hits"] == []                 # not in the index
    assert (brain / "profiles" / "family" / "journal" / "D-2026-12-09.md").exists()
    with pytest.raises(MemoryFault):
        family.journal("write", "wachtwoord: hunter2hunter2")


@pytest.mark.parametrize("name", ["../me", "a/b", "", None])
def test_a_foreign_profile_name_gives_no_journal(brain, owner, name):
    with pytest.raises(MemoryFault, match="not available"):
        _profile(brain, name).journal("write", "line")


def test_inbox_of_a_profile_may_not_in_a_another_scope_end_up(brain, owner):
    from vor_mcp import maintenance

    family = _profile(brain, "family")
    name = maintenance.inbox_write(family, "---\nscopes: homelab\n---\nput this in the homelab")["file"]
    own = maintenance.inbox_write(owner, "loose idea")["file"]
    items = {i["file"]: i for i in maintenance.inbox_items(owner)}
    assert items[name]["profile"] == "family" and items[name]["scopes"] == ["family"]
    assert "scopes" not in items[own]
    with pytest.raises(MemoryFault, match="may only use"):
        maintenance.inbox_processed(owner, name, ["K-000001"])               # homelab
    assert maintenance.inbox_processed(owner, name, ["K-000002"])["status"] == "processed"
