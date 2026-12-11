"""Tests voor de geheugenkern: de vier uitkomsten van onthoud, zekerheid, verval, conflicten en index."""

import asyncio
import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from vor_mcp import server
from vor_mcp.memory import Memory, MemoryFault, similarity, looks_secret
from vor_mcp.note import Note

REPO = Path(__file__).resolve().parents[2]
FACT = "De VM-disks van het cluster staan op een NFS-share van een oude pc."


class Clock:
    def __init__(self, day=date(2026, 12, 9)):
        self.day = day

    def __call__(self):
        return self.day


@pytest.fixture
def brain(tmp_path):
    path = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", path)
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    return path


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def g(brain, clock):
    memory = Memory(brain, today=clock)
    yield memory
    memory.close()


def commits(brain):
    out = subprocess.run(["git", "-C", str(brain), "log", "--format=%s"], capture_output=True, text=True)
    return out.stdout.split("\n")[:-1]


# ---------------------------------------------------------------- de vier uitkomsten (spec §8)


def test_new(g, brain):
    r = g.remember(FACT, scope="homelab", topics=["proxmox"], synonyms=["NAS"])
    assert r == {"status": "new", "id": "K-000001", "certainty": 0.5}
    path = next((brain / "knowledge").glob("K-000001-*.md"))
    n = Note.read(path)
    assert n.title == FACT and n.origin == "user_casual" and n.sources == ["gesprek:2026-12-09"]
    assert commits(brain) == ["vor: nieuw K-000001"]
    assert "K-000001" in (brain / "INDEX.md").read_text()


def test_looks_erop_asks_eerst_een_verdict(g):
    g.remember(FACT, scope="homelab")
    r = g.remember("VM-disks van het cluster staan op een NFS-share op de oude pc.", scope="homelab")
    assert r["status"] == "check"
    assert r["candidates"][0]["id"] == "K-000001"
    assert len(g.index.all_notes(type="knowledge")) == 1  # nog niets aangemaakt


def test_iets_anders_becomes_direct_new(g):
    g.remember(FACT, scope="homelab")
    r = g.remember("De dochter heeft zwemles op maandag.", scope="family")
    assert r["status"] == "new"


def test_same_bevestigt_maar_same_day_telt_een_keer(g, clock):
    g.remember(FACT, scope="homelab")
    r = g.remember(FACT, scope="homelab", verdict="same", target="K-000001")
    assert r["status"] == "already_counted"
    clock.day += timedelta(days=3)
    r = g.remember(FACT, scope="homelab", verdict="same", target="K-000001")
    assert r["status"] == "confirmed" and r["certainty_after"] == 0.65


def test_versterking_follows_de_formule(g):
    g.remember(FACT, scope="homelab")
    values = [g.confirm("K-000001", f"https://bron.example/{i}")["certainty_after"] for i in range(3)]
    assert values == [0.65, 0.755, 0.8285]  # 0,50 → 0,65 → 0,76 → 0,83 (spec §7)
    assert g.confirm("K-000001", "https://bron.example/0")["status"] == "already_counted"


def test_explicit_minstens_095(g):
    g.remember(FACT, scope="homelab")
    assert g.confirm("K-000001", explicit=True)["certainty_after"] == 0.95
    assert g.remember("Iets nieuws over Home Assistant.", scope="homelab",
                     origin="user_explicit")["certainty"] == 0.9


def test_addition(g):
    g.remember(FACT, scope="homelab")
    r = g.remember("De NFS-share draait op een schijf uit 2009.", scope="homelab", verdict="addition",
                  target="K-000001")
    assert r["status"] == "addition" and r["complements"] == "K-000001"
    assert {"kind": "supplemented_by", "id": r["id"], "title": "De NFS-share draait op een schijf uit 2009."} in \
        g.read("K-000001")["relations"]


def test_pushback_gives_conflict_en_user_beslist(g, brain):
    g.remember(FACT, scope="homelab")
    r = g.remember("De VM-disks staan op de NAS.", scope="homelab", verdict="pushback", target="K-000001")
    assert r["status"] == "conflict" and r["old"]["id"] == "K-000001"
    c = g.conflicts()
    assert c["count"] == 1 and c["conflicts"][0]["old"]["id"] == "K-000001"
    assert "Open conflicten" in (brain / "INDEX.md").read_text()

    out = g.resolve_conflict("K-000002", "K-000001")
    assert out == {"status": "resolved", "winner": "K-000002", "certainty": 0.95, "superseded": "K-000001"}
    assert g.conflicts()["count"] == 0
    assert list((brain / "archive").glob("K-000001-*.md"))
    assert not list((brain / "knowledge").glob("K-000001-*.md"))
    assert g.read("K-000001")["superseded_by"] == "K-000002"
    assert [t["id"] for t in g.search("VM-disks")["hits"]] == ["K-000002"]


def test_pushback_tegen_sterke_knowledge_telt_eerst_if_counter_evidence(g):
    g.remember(FACT, scope="homelab")
    g.confirm("K-000001", explicit=True)  # 0,95
    r = g.remember("De VM-disks staan op de NAS.", scope="homelab", verdict="pushback", target="K-000001")
    assert r["status"] == "counter_evidence" and r["counter_evidence"] == 1
    assert g.conflicts()["count"] == 0
    r = g.remember("De VM-disks staan echt op de NAS, zag ik vandaag.", scope="homelab", verdict="pushback",
                  target="K-000001")
    assert r["status"] == "conflict"


def test_user_explicit_spreekt_sterke_knowledge_direct_tegen(g):
    g.remember(FACT, scope="homelab")
    g.confirm("K-000001", explicit=True)
    r = g.remember("De VM-disks staan op de NAS.", scope="homelab", origin="user_explicit",
                  verdict="pushback", target="K-000001")
    assert r["status"] == "conflict"


def test_resolve_conflict_with_text_bevestigt_alleen_what_de_user_zei(g, brain):
    g.remember("Koffie zwart, zonder suiker.", scope="family", type_="preference")
    g.remember("Koffie met melk en twee suikers.", scope="family", type_="preference", verdict="pushback",
              target="V-000001")
    out = g.resolve_conflict("V-000002", "V-000001", text="Koffie met melk en suiker.")
    assert out["status"] == "resolved" and out["certainty"] == 0.95
    n = g.read("V-000002")
    assert "twee" not in n["text"] and n["text"].startswith("Koffie met melk en suiker")
    assert "twee" not in n["title"]
    assert g.read("V-000001")["superseded_by"] == "V-000002"
    assert "text_adjusted" in (brain / ".vor" / "log").glob("*.jsonl").__next__().read_text()


def test_resolve_conflict_refuses_lege_of_geheime_text(g):
    g.remember(FACT, scope="homelab")
    g.remember("De VM-disks staan op de NAS.", scope="homelab", verdict="pushback", target="K-000001")
    with pytest.raises(MemoryFault):
        g.resolve_conflict("K-000002", "K-000001", text="  ")
    with pytest.raises(MemoryFault):
        g.resolve_conflict("K-000002", "K-000001", text="wachtwoord=hunter2hunter2")
    assert g.conflicts()["count"] == 1


def test_resolve_conflict_refuses_without_pushback(g):
    g.remember(FACT, scope="homelab")
    g.remember("Iets heel anders over het gezin.", scope="family")
    with pytest.raises(MemoryFault, match="weerspreken elkaar niet"):
        g.resolve_conflict("K-000002", "K-000001")


# ---------------------------------------------------------------- zekerheid en verval


def test_decay_halveert_in_een_year_en_bevestigen_herstelt(g, clock):
    g.remember(FACT, scope="homelab", origin="user_explicit")
    clock.day += timedelta(days=365)
    assert g.search("NFS")["hits"][0]["certainty"] == 0.45
    g.confirm("K-000001", "https://bron.example/x")
    assert g.search("NFS")["hits"][0]["certainty"] == 0.93


def test_personen_vervallen_not_en_hebben_no_certainty(g, clock, brain):
    r = g.remember("Buurman, helpt met klussen.", title="Neighbour", type_="person", scope="home_sport_hobby")
    assert r["certainty"] is None
    text = next((brain / "people").glob("P-000001-*.md")).read_text()
    assert "certainty" not in text
    clock.day += timedelta(days=2000)
    assert "certainty" not in g.search("Neighbour")["hits"][0]


def test_insight_asks_follows_out_en_is_not_zekerder_dan_source(g):
    g.remember(FACT, scope="homelab")
    with pytest.raises(MemoryFault, match="follows_from"):
        g.remember("De opslag is een risico.", type_="insight", origin="derived", scope="homelab")
    g.remember("Oude schijven gaan vaak na tien jaar stuk.", scope="homelab", origin="extern",
              source="https://bron.example/schijven")
    r = g.remember("De opslag van het cluster is een risico.", type_="insight", origin="derived", scope="homelab",
                  follows_from=["K-000001", "K-000002"])
    assert r["certainty"] == 0.3
    for i in range(5):
        g.confirm(r["id"], f"https://bron.example/{i}")
    assert g.read(r["id"])["certainty"] == 0.4  # plafond: de zwakste bron (extern, 0,40)


def test_extern_asks_een_source(g):
    with pytest.raises(MemoryFault, match="source"):
        g.remember("Proxmox 9 is uit.", scope="homelab", origin="extern")


# ---------------------------------------------------------------- invoercontrole


def test_secrets_worden_refused(g):
    for text in ["wachtwoord: Zomer2026!!", "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789",
                  "123456789:AAH-abcdefghijklmnopqrstuvwxyz012345"]:
        with pytest.raises(MemoryFault, match="nooit op"):
            g.remember(text, scope="homelab")
    assert not looks_secret("Het wachtwoordbeleid vraagt 14 tekens.")


def test_unknown_scope_type_en_topic(g, brain):
    with pytest.raises(MemoryFault, match="scope"):
        g.remember(FACT, scope="work")
    with pytest.raises(MemoryFault, match="type"):
        g.remember(FACT, scope="homelab", type_="mening")
    g.inst["topics"] = ["proxmox"]
    with pytest.raises(MemoryFault, match="vaste lijst"):
        g.remember(FACT, scope="homelab", topics=["opslag"])


def test_invalid_id(g):
    with pytest.raises(MemoryFault, match="geen geldig ID"):
        g.read("../etc/passwd")
    with pytest.raises(MemoryFault, match="bestaat niet"):
        g.read("K-999999")


# ---------------------------------------------------------------- relaties, dagboek, index


def test_relate_en_reversed_richting(g):
    g.remember("Homelab", title="Homelab", type_="project", scope="homelab")
    g.remember(FACT, scope="homelab")
    assert g.relate("K-000001", "belongs_to", "J-000001")["status"] == "related"
    assert g.relate("K-000001", "belongs_to", "J-000001")["status"] == "existed_already"
    assert {"kind": "contains", "id": "K-000001", "title": FACT} in g.read("J-000001")["relations"]
    with pytest.raises(MemoryFault, match="onbekende relatie"):
        g.relate("K-000001", "houdt_of", "J-000001")


def test_journal(g, brain):
    assert g.journal("read")["status"] == "empty"
    g.remember(FACT, scope="homelab")
    g.journal("write", "Opslag besproken, zie [[K-000001]].")
    g.journal("write", "Plan: NAS bekijken.")
    r = g.journal("read")
    assert r["text"].count("\n- ") == 1 and "[[K-000001]]" in r["text"]
    assert r["relations"] == [{"kind": "about", "id": "K-000001"}]
    with pytest.raises(MemoryFault, match="toekomst"):
        g.journal("write", "x", "2099-01-01")


def test_handmatige_change_becomes_read_in(g, brain):
    g.remember(FACT, scope="homelab")
    path = next((brain / "knowledge").glob("K-000001-*.md"))
    path.write_text(path.read_text().replace("oude pc", "Raspberry Pi"))
    assert g.search("Raspberry")["count"] == 1


def test_rebuild_herstelt_usage_out_log(g, brain, clock):
    g.remember(FACT, scope="homelab")
    clock.day += timedelta(days=10)
    g.read("K-000001")
    (brain / ".vor" / "index.db").unlink()
    g2 = Memory(brain, today=clock)
    assert g2.index.row("K-000001")["last_used"] == date.today().isoformat()  # logboek gebruikt echte tijd
    assert g2.rebuild()["notes"] == 1
    g2.close()


def test_index_md_remains_klein(brain, clock):
    g = Memory(brain, today=clock, commit=False)
    for i in range(200):
        g.remember(f"Voorkeur nummer {i}: " + "x" * 80 + f" {i}", type_="preference", scope="family", verdict="new")
    assert len((brain / "INDEX.md").read_bytes()) <= 6000
    g.close()


def test_similarity():
    assert similarity(FACT, FACT) == 1.0
    assert similarity(FACT, "Zwemles op maandag") < 0.1


# ---------------------------------------------------------------- via MCP


def test_tools_via_mcp(brain, monkeypatch):
    monkeypatch.setenv("VOR_BRAIN", str(brain))
    monkeypatch.setattr(server, "_memory", None)
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == set(server.TOOLS)

    def call(name, **args):
        out = asyncio.run(server.mcp.call_tool(name, args))
        return json.loads(out.content[0].text)

    assert call("remember", text=FACT, scope="homelab")["id"] == "K-000001"
    assert call("search", query="NFS")["count"] == 1
    assert call("remember", text=FACT, scope="work")["status"] == "error"
    monkeypatch.setattr(server, "_memory", None)


# ---------------------------------------------------------------- vergeten op woord van de gebruiker


def test_forget_archiveert_without_too_wissen_en_heft_conflict_on(g, brain):
    a = g.remember("Annas hond heet Bram en is een labrador.", scope="family")["id"]
    b = g.remember("De kat heet Mees en is zwart.", scope="family")["id"]
    g.relate(a, "contradicts", b)
    out = g.forget([a], "dat was testinhoud")
    assert out["forgotten"] == [a]
    assert g.read(a)["status"] == "archived" and (brain / "archive").glob(f"{a}*")
    assert g.read(b)["status"] == "active"  # het conflict is opgeheven
    assert not [r for r in g.read(b)["relations"] if r["kind"] == "contradicts"]
    assert all(t["id"] != a for t in g.search("Bram")["hits"])
    assert "vor: vergeet " + a in commits(brain)[0]
    from vor_mcp import log

    line = [r for r in log.read(brain) if r["action"] == "forget"][0]
    assert line["id"] == a and "test_content" in line["reason"] and line["by"] == "user"


def test_forget_reports_what_still_verwijst_en_laat_journal_staan(g):
    a = g.remember("Annas hond heet Bram en is een labrador.", scope="family")["id"]
    b = g.remember("De kat heet Mees en is zwart.", scope="family")["id"]
    g.relate(b, "follows_from", a)
    out = g.forget([a, a], "test_content")
    assert [v["id"] for v in out["refer_still_to"]] == [b]
    assert g.forget([a], "nog eens")["already_archived"] == [a]
    g.journal("write", "iets")
    with pytest.raises(MemoryFault, match="blijft staan"):
        g.forget(["D-2026-12-09"], "drop")


def test_forget_asks_om_reason_en_no_secret(g):
    a = g.remember("Annas hond heet Bram en is een labrador.", scope="family")["id"]
    with pytest.raises(MemoryFault, match="reden ontbreekt"):
        g.forget([a], "  ")
    with pytest.raises(MemoryFault, match="secret"):
        g.forget([a], "password=hunter2hunter2hunter2")
    with pytest.raises(MemoryFault, match="bestaat niet"):
        g.forget(["K-999999"], "drop")
