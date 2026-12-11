"""Het kaderfilter (ADR 0007): een beperkte sessie ziet alleen haar eigen kaders, nergens een spoor van de rest."""

import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from vor_mcp import cli, server
from vor_mcp.memory import Memory, MemoryFault
from vor_mcp.index_md import create_index_md

REPO = Path(__file__).resolve().parents[2]
SECRET_FACT = "De VM-disks van het cluster staan op een NFS-share van een oude pc."
FAMILY_FACT = "De kinderen gaan op woensdag zwemmen om vier uur."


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


def test_search_shows_alleen_own_scopes(owner, family):
    assert [t["id"] for t in owner.search("NFS")["hits"]] == ["K-000001"]
    assert family.search("NFS")["hits"] == []
    assert [t["id"] for t in family.search("swimming")["hits"]] == ["K-000002"]


def test_foutmeldingen_verraden_not_welke_scopes_bestaan(family):
    # Een bestaand maar verboden kader geeft dezelfde melding als een kader dat niet bestaat.
    with pytest.raises(MemoryFault) as forbidden:
        family.search("NFS", scope="homelab")
    with pytest.raises(MemoryFault) as onbestaand:
        family.search("NFS", scope="nergens")
    assert str(forbidden.value).replace("homelab", "X") == str(onbestaand.value).replace("nergens", "X")
    assert "home_sport_hobby" not in str(forbidden.value)
    with pytest.raises(MemoryFault) as e:
        family.remember("Iets over de NAS.", scope="homelab")
    assert "home_sport_hobby" not in str(e.value) and "kies uit gezin" in str(e.value)


def test_read_buiten_filter_is_hetzelfde_if_exists_not(family):
    with pytest.raises(MemoryFault) as verborgen:
        family.read("K-000001")
    with pytest.raises(MemoryFault) as onbestaand:
        family.read("K-000099")
    assert str(verborgen.value).replace("K-000001", "X") == str(onbestaand.value).replace("K-000099", "X")


def test_relations_to_onzichtbare_notes_bestaan_not(owner, family):
    assert [r["id"] for r in owner.read("K-000002")["relations"]] == ["K-000001"]
    assert family.read("K-000002")["relations"] == []


def test_remember_ziet_no_candidates_buiten_het_filter(family):
    # Dezelfde tekst als de homelab-notitie: de eigenaar zou "controleer" krijgen, de gezinssessie niet.
    r = family.remember(SECRET_FACT, scope="family")
    assert r["status"] == "new"


def test_remember_target_relate_en_confirm_buiten_het_filter_mislukken(family):
    with pytest.raises(MemoryFault, match="bestaat niet"):
        family.remember("Dit klopt niet.", scope="family", verdict="pushback", target="K-000001")
    with pytest.raises(MemoryFault, match="bestaat niet"):
        family.remember("Gevolgtrekking.", scope="family", type_="insight", follows_from=["K-000001"])
    with pytest.raises(MemoryFault, match="bestaat niet"):
        family.relate("K-000002", "about", "K-000001")
    with pytest.raises(MemoryFault, match="bestaat niet"):
        family.confirm("K-000001", explicit=True)
    with pytest.raises(MemoryFault, match="bestaat niet"):
        family.resolve_conflict("K-000001", "K-000002")


def test_conflicten_buiten_het_filter_are_onzichtbaar(owner, family):
    owner.remember("De VM-disks staan op de NAS.", scope="homelab", verdict="pushback", target="K-000001")
    assert owner.conflicts()["count"] == 1
    assert family.conflicts()["count"] == 0
    assert "Open conflicten" not in create_index_md(family, family.scopes)


def test_journal_is_not_beschikbaar_for_een_beperkte_session(owner, family):
    owner.journal("write", "Vandaag [[K-000001]] besproken.")
    with pytest.raises(MemoryFault, match="niet beschikbaar"):
        family.journal("read")
    with pytest.raises(MemoryFault, match="niet beschikbaar"):
        family.journal("write", "line")


def test_index_for_beperkte_session_contains_no_andere_scopes(owner, family):
    owner.remember("Koffie zwart.", scope="family", type_="preference")
    text = create_index_md(family, family.scopes)
    assert "swimming" in text and "NFS" not in text and "homelab" not in text and "D-2026" not in text
    assert "NFS" in create_index_md(owner)


def test_writing_in_beperkte_session_laat_het_volledige_index_md_intact(brain, owner, family):
    family.remember("Boodschappen doen we op zaterdag.", scope="family")
    index = (brain / "INDEX.md").read_text(encoding="utf-8")
    assert "NFS" in index and "Boodschappen" in index  # volledig voor de eigenaar, niet het gefilterde


def test_unknown_of_empty_filter_faalt_dicht(brain, owner):
    with pytest.raises(MemoryFault, match="onbekend kader"):
        Memory(brain, scopes=["exists-not"])
    empty = Memory(brain, scopes=[])
    try:
        assert empty.search("NFS")["hits"] == [] and empty.search("swimming")["hits"] == []
        with pytest.raises(MemoryFault):
            empty.remember("Iets.", scope="family")
    finally:
        empty.close()


def test_scopes_out_environment(monkeypatch):
    monkeypatch.delenv("VOR_SCOPES", raising=False)
    assert server.scopes_out_environment() is None
    monkeypatch.setenv("VOR_SCOPES", "")
    assert server.scopes_out_environment() == []
    monkeypatch.setenv("VOR_SCOPES", "family, homelab")
    assert server.scopes_out_environment() == ["family", "homelab"]


def test_cli_index_text_follows_vor_scopes(brain, owner, monkeypatch, capsys):
    monkeypatch.setenv("VOR_SCOPES", "family")
    assert cli.main(["--brain", str(brain), "index-text"]) == 0
    out = capsys.readouterr().out
    assert "swimming" in out and "NFS" not in out
    monkeypatch.delenv("VOR_SCOPES")
    assert cli.main(["--brain", str(brain), "index-text"]) == 0
    assert "NFS" in capsys.readouterr().out


def test_cli_search_respecteert_vor_scopes(brain, owner, monkeypatch, capsys):
    monkeypatch.setenv("VOR_SCOPES", "family")
    cli.main(["--brain", str(brain), "search", "NFS"])
    assert "K-000001" not in capsys.readouterr().out


def _profile(brain, name, scopes=("family",)):
    return Memory(brain, scopes=list(scopes), profile=name, today=lambda: date(2026, 12, 9))


def test_elk_profile_has_een_own_journal(brain, owner):
    owner.journal("write", "Geheim plan van de eigenaar.")
    family, gast = _profile(brain, "family"), _profile(brain, "gast")
    assert family.journal("read")["status"] == "empty"
    family.journal("write", "Zwemles verzet.")
    family.journal("write", "Ook de pizza besproken.")
    text = family.journal("read")["text"]
    assert "SwimClass" in text and "pizza" in text and "Geheim plan" not in text
    assert gast.journal("read")["status"] == "empty"
    assert "SwimClass" not in owner.journal("read")["text"]
    assert owner.search("Zwemles verzet")["hits"] == []                 # niet in de index
    assert (brain / "profiles" / "family" / "journal" / "D-2026-12-09.md").exists()
    with pytest.raises(MemoryFault):
        family.journal("write", "wachtwoord: hunter2hunter2")


@pytest.mark.parametrize("name", ["../ik", "a/b", "", None])
def test_een_foreign_profile_name_gives_no_journal(brain, owner, name):
    with pytest.raises(MemoryFault, match="niet beschikbaar"):
        _profile(brain, name).journal("write", "line")


def test_inbox_of_een_profile_may_not_in_een_another_scope_belanden(brain, owner):
    from vor_mcp import maintenance

    family = _profile(brain, "family")
    name = maintenance.inbox_write(family, "---\nkaders: homelab\n---\nzet dit bij het homelab")["file"]
    own = maintenance.inbox_write(owner, "los idee")["file"]
    items = {i["file"]: i for i in maintenance.inbox_items(owner)}
    assert items[name]["profile"] == "family" and items[name]["scopes"] == ["family"]
    assert "scopes" not in items[own]
    with pytest.raises(MemoryFault, match="alleen gezin"):
        maintenance.inbox_processed(owner, name, ["K-000001"])               # homelab
    assert maintenance.inbox_processed(owner, name, ["K-000002"])["status"] == "processed"
