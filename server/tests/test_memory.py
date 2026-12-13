"""Tests for the memory core: the four outcomes of remember, certainty, decay, conflicts and index."""

import asyncio
import json
import shutil
import subprocess
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest

from vor_mcp import server
from vor_mcp.memory import Memory, MemoryFault, similarity, looks_secret
from vor_mcp.note import Note

REPO = Path(__file__).resolve().parents[2]
FACT = "The VM disks of the cluster are on an NFS share on an old PC."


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


# ---------------------------------------------------------------- the four outcomes (spec §8)


def test_new(g, brain):
    r = g.remember(FACT, scope="homelab", topics=["proxmox"], synonyms=["NAS"])
    assert r == {"status": "new", "id": "K-000001", "certainty": 0.5}
    path = next((brain / "knowledge").glob("K-000001-*.md"))
    n = Note.read(path)
    assert n.title == FACT and n.origin == "user_casual" and n.sources == ["conversation:2026-12-09"]
    assert commits(brain) == ["vor: new K-000001"]
    assert "K-000001" in (brain / "INDEX.md").read_text()


def test_looks_on_it_asks_first_a_verdict(g):
    g.remember(FACT, scope="homelab")
    r = g.remember("VM disks of the cluster are on an NFS share on the old PC.", scope="homelab")
    assert r["status"] == "check"
    assert r["candidates"][0]["id"] == "K-000001"
    assert len(g.index.all_notes(type="knowledge")) == 1  # nothing created yet


def test_something_anders_becomes_direct_new(g):
    g.remember(FACT, scope="homelab")
    r = g.remember("The daughter has swimming lessons on Monday.", scope="family")
    assert r["status"] == "new"


def test_same_confirms_but_same_day_counts_a_time(g, clock):
    g.remember(FACT, scope="homelab")
    r = g.remember(FACT, scope="homelab", verdict="same", target="K-000001")
    assert r["status"] == "already_counted"
    clock.day += timedelta(days=3)
    r = g.remember(FACT, scope="homelab", verdict="same", target="K-000001")
    assert r["status"] == "confirmed" and r["certainty_after"] == 0.65


def test_reinforcement_follows_the_formule(g):
    g.remember(FACT, scope="homelab")
    values = [g.confirm("K-000001", f"https://bron.example/{i}")["certainty_after"] for i in range(3)]
    assert values == [0.65, 0.755, 0.8285]  # 0,50 → 0,65 → 0,76 → 0,83 (spec §7)
    assert g.confirm("K-000001", "https://bron.example/0")["status"] == "already_counted"


def test_explicit_at_least_095(g):
    g.remember(FACT, scope="homelab")
    assert g.confirm("K-000001", explicit=True)["certainty_after"] == 0.95
    assert g.remember("Something new about Home Assistant.", scope="homelab",
                     origin="user_explicit")["certainty"] == 0.9


def test_addition(g):
    g.remember(FACT, scope="homelab")
    r = g.remember("The NFS share runs on a disk from 2009.", scope="homelab", verdict="addition",
                  target="K-000001")
    assert r["status"] == "addition" and r["complements"] == "K-000001"
    assert {"kind": "supplemented_by", "id": r["id"], "title": "The NFS share runs on a disk from 2009."} in \
        g.read("K-000001")["relations"]


def test_pushback_gives_conflict_and_user_decides(g, brain):
    g.remember(FACT, scope="homelab")
    r = g.remember("The VM disks are on the NAS.", scope="homelab", verdict="pushback", target="K-000001")
    assert r["status"] == "conflict" and r["old"]["id"] == "K-000001"
    c = g.conflicts()
    assert c["count"] == 1 and c["conflicts"][0]["old"]["id"] == "K-000001"
    assert "Open conflicts" in (brain / "INDEX.md").read_text()

    out = g.resolve_conflict("K-000002", "K-000001")
    assert out == {"status": "resolved", "winner": "K-000002", "certainty": 0.95, "superseded": "K-000001"}
    assert g.conflicts()["count"] == 0
    assert list((brain / "archive").glob("K-000001-*.md"))
    assert not list((brain / "knowledge").glob("K-000001-*.md"))
    assert g.read("K-000001")["superseded_by"] == "K-000002"
    assert [t["id"] for t in g.search("VM-disks")["hits"]] == ["K-000002"]


def test_pushback_against_strong_knowledge_counts_first_if_counter_evidence(g):
    g.remember(FACT, scope="homelab")
    g.confirm("K-000001", explicit=True)  # 0,95
    r = g.remember("The VM disks are on the NAS.", scope="homelab", verdict="pushback", target="K-000001")
    assert r["status"] == "counter_evidence" and r["counter_evidence"] == 1
    assert g.conflicts()["count"] == 0
    r = g.remember("The VM disks really are on the NAS, I saw today.", scope="homelab", verdict="pushback",
                  target="K-000001")
    assert r["status"] == "conflict"


def test_user_explicit_speaks_strong_knowledge_direct_against(g):
    g.remember(FACT, scope="homelab")
    g.confirm("K-000001", explicit=True)
    r = g.remember("The VM disks are on the NAS.", scope="homelab", origin="user_explicit",
                  verdict="pushback", target="K-000001")
    assert r["status"] == "conflict"


def test_resolve_conflict_with_text_confirms_only_what_the_user_said(g, brain):
    g.remember("Coffee black, without sugar.", scope="family", type_="preference")
    g.remember("Coffee with milk and two sugars.", scope="family", type_="preference", verdict="pushback",
              target="V-000001")
    out = g.resolve_conflict("V-000002", "V-000001", text="Coffee with milk and sugar.")
    assert out["status"] == "resolved" and out["certainty"] == 0.95
    n = g.read("V-000002")
    assert "twee" not in n["text"] and n["text"].startswith("Coffee with milk and sugar")
    assert "twee" not in n["title"]
    assert g.read("V-000001")["superseded_by"] == "V-000002"
    assert "text_adjusted" in (brain / ".vor" / "log").glob("*.jsonl").__next__().read_text()


def test_resolve_conflict_refuses_empty_of_secret_text(g):
    g.remember(FACT, scope="homelab")
    g.remember("The VM disks are on the NAS.", scope="homelab", verdict="pushback", target="K-000001")
    with pytest.raises(MemoryFault):
        g.resolve_conflict("K-000002", "K-000001", text="  ")
    with pytest.raises(MemoryFault):
        g.resolve_conflict("K-000002", "K-000001", text="wachtwoord=hunter2hunter2")
    assert g.conflicts()["count"] == 1


def test_resolve_conflict_refuses_without_pushback(g):
    g.remember(FACT, scope="homelab")
    g.remember("Something completely different about the family.", scope="family")
    with pytest.raises(MemoryFault, match="do not contradict each other"):
        g.resolve_conflict("K-000002", "K-000001")


# ---------------------------------------------------------------- zekerheid en verval


def test_decay_halves_in_a_year_and_confirm_restores(g, clock):
    g.remember(FACT, scope="homelab", origin="user_explicit")
    clock.day += timedelta(days=365)
    assert g.search("NFS")["hits"][0]["certainty"] == 0.45
    g.confirm("K-000001", "https://bron.example/x")
    assert g.search("NFS")["hits"][0]["certainty"] == 0.93


def test_persons_expired_not_and_have_no_certainty(g, clock, brain):
    r = g.remember("Neighbour, helps with odd jobs.", title="Neighbour", type_="person", scope="home_sport_hobby")
    assert r["certainty"] is None
    text = next((brain / "people").glob("P-000001-*.md")).read_text()
    assert "certainty" not in text
    clock.day += timedelta(days=2000)
    assert "certainty" not in g.search("Neighbour")["hits"][0]


def test_insight_asks_follows_out_and_is_not_more_certain_then_source(g):
    g.remember(FACT, scope="homelab")
    with pytest.raises(MemoryFault, match="follows_from"):
        g.remember("The storage is a risk.", type_="insight", origin="derived", scope="homelab")
    g.remember("Old disks often fail after ten years.", scope="homelab", origin="external",
              source="https://bron.example/schijven")
    r = g.remember("The storage of the cluster is a risk.", type_="insight", origin="derived", scope="homelab",
                  follows_from=["K-000001", "K-000002"])
    assert r["certainty"] == 0.3
    for i in range(5):
        g.confirm(r["id"], f"https://bron.example/{i}")
    assert g.read(r["id"])["certainty"] == 0.4  # ceiling: the weakest source (external, 0.40)


def test_extern_asks_a_source(g):
    with pytest.raises(MemoryFault, match="source"):
        g.remember("Proxmox 9 is uit.", scope="homelab", origin="external")


# ---------------------------------------------------------------- invoercontrole


def test_secrets_are_refused(g):
    for text in ["wachtwoord: Zomer2026!!", "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789",
                  "123456789:AAH-abcdefghijklmnopqrstuvwxyz012345"]:
        with pytest.raises(MemoryFault, match="never stores"):
            g.remember(text, scope="homelab")
    assert not looks_secret("The password policy asks for 14 characters.")


def test_unknown_scope_type_and_topic(g, brain):
    with pytest.raises(MemoryFault, match="scope"):
        g.remember(FACT, scope="work")
    with pytest.raises(MemoryFault, match="type"):
        g.remember(FACT, scope="homelab", type_="mening")
    g.inst["topics"] = ["proxmox"]
    with pytest.raises(MemoryFault, match="fixed list"):
        g.remember(FACT, scope="homelab", topics=["opslag"])


def test_invalid_id(g):
    with pytest.raises(MemoryFault, match="not a valid ID"):
        g.read("../etc/passwd")
    with pytest.raises(MemoryFault, match="does not exist"):
        g.read("K-999999")


# ---------------------------------------------------------------- relaties, dagboek, index


def test_relate_and_reversed_richting(g):
    g.remember("Homelab", title="Homelab", type_="project", scope="homelab")
    g.remember(FACT, scope="homelab")
    assert g.relate("K-000001", "belongs_to", "J-000001")["status"] == "related"
    assert g.relate("K-000001", "belongs_to", "J-000001")["status"] == "existed_already"
    assert {"kind": "contains", "id": "K-000001", "title": FACT} in g.read("J-000001")["relations"]
    with pytest.raises(MemoryFault, match="unknown relation"):
        g.relate("K-000001", "houdt_of", "J-000001")


def test_journal(g, brain):
    assert g.journal("read")["status"] == "empty"
    g.remember(FACT, scope="homelab")
    g.journal("write", "Opslag besproken, zie [[K-000001]].")
    g.journal("write", "Plan: NAS bekijken.")
    r = g.journal("read")
    assert r["text"].count("\n- ") == 1 and "[[K-000001]]" in r["text"]
    assert r["relations"] == [{"kind": "about", "id": "K-000001"}]
    with pytest.raises(MemoryFault, match="future"):
        g.journal("write", "x", "2099-01-01")


def test_manual_change_becomes_read_in(g, brain):
    g.remember(FACT, scope="homelab")
    path = next((brain / "knowledge").glob("K-000001-*.md"))
    path.write_text(path.read_text().replace("old PC", "Raspberry Pi"))
    assert g.search("Raspberry")["count"] == 1


def test_rebuild_restores_usage_from_log(g, brain, clock):
    g.remember(FACT, scope="homelab")
    clock.day += timedelta(days=10)
    g.read("K-000001")
    (brain / ".vor" / "index.db").unlink()
    g2 = Memory(brain, today=clock)
    assert g2.index.row("K-000001")["last_used"] == date.today().isoformat()  # log uses real time
    assert g2.rebuild()["notes"] == 1
    g2.close()


def test_index_md_remains_small(brain, clock):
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


# ---------------------------------------------------------------- forgetting on the user's word


def test_forget_archives_without_too_erase_and_heft_conflict_on(g, brain):
    a = g.remember("Anna's dog is called Bram and is a labrador.", scope="family")["id"]
    b = g.remember("The cat is called Mees and is black.", scope="family")["id"]
    g.relate(a, "contradicts", b)
    out = g.forget([a], "that was test content")
    assert out["forgotten"] == [a]
    assert g.read(a)["status"] == "archived" and (brain / "archive").glob(f"{a}*")
    assert g.read(b)["status"] == "active"  # the conflict is lifted
    assert not [r for r in g.read(b)["relations"] if r["kind"] == "contradicts"]
    assert all(t["id"] != a for t in g.search("Bram")["hits"])
    assert "vor: forget " + a in commits(brain)[0]
    from vor_mcp import log

    line = [r for r in log.read(brain) if r["action"] == "forget"][0]
    assert line["id"] == a and "test content" in line["reason"] and line["by"] == "user"


def test_forget_reports_what_still_refers_and_lets_journal_stand(g):
    a = g.remember("Anna's dog is called Bram and is a labrador.", scope="family")["id"]
    b = g.remember("The cat is called Mees and is black.", scope="family")["id"]
    g.relate(b, "follows_from", a)
    out = g.forget([a, a], "test_content")
    assert [v["id"] for v in out["refer_still_to"]] == [b]
    assert g.forget([a], "nog eens")["already_archived"] == [a]
    g.journal("write", "something")
    with pytest.raises(MemoryFault, match="stays"):
        g.forget(["D-2026-12-09"], "drop")


def test_forget_asks_to_reason_and_no_secret(g):
    a = g.remember("Anna's dog is called Bram and is a labrador.", scope="family")["id"]
    with pytest.raises(MemoryFault, match="reason is missing"):
        g.forget([a], "  ")
    with pytest.raises(MemoryFault, match="secret"):
        g.forget([a], "password=hunter2hunter2hunter2")
    with pytest.raises(MemoryFault, match="does not exist"):
        g.forget(["K-999999"], "drop")


def test_tools_work_from_another_thread(brain, monkeypatch):
    """The MCP server runs every tool call on a worker thread, not always the one that opened the index."""
    monkeypatch.setenv("VOR_BRAIN", str(brain))
    monkeypatch.setattr(server, "_memory", None)
    assert server.remember(text=FACT, scope="homelab")["id"] == "K-000001"
    out = []
    thread = threading.Thread(target=lambda: out.append(server.search(query="NFS")))
    thread.start()
    thread.join()
    assert out and out[0]["count"] == 1
    monkeypatch.setattr(server, "_memory", None)


def _trip(m, **kw):
    return m.remember(kw.pop("text", "Robin goes to the fair in Leiden."), type_="project",
                      scope=kw.pop("scope", "homelab"), **kw)


def test_an_update_keeps_one_note_with_the_same_id(g):
    first = _trip(g, synonyms=["outing"])
    out = _trip(g, text="Robin goes to the fair in Leiden by train.", verdict="update", target=first["id"],
                synonyms=["travel"])
    assert out == {"status": "updated", "id": first["id"], "certainty": None}
    note = g.read(first["id"])
    assert "by train" in note["text"]
    assert note["title"] == "Robin goes to the fair in Leiden by train."
    assert [r["id"] for r in g.index.all_notes() if r["type"] == "project"] == [first["id"]]
    assert {"outing", "travel"} <= set(g._get(first["id"]).synonyms)


def test_an_update_never_lowers_certainty_and_only_takes_the_users_word(g):
    first = g.remember("The router is in the hall.", origin="user_explicit", scope="homelab")
    out = g.remember("The router is in the attic.", scope="homelab", verdict="update", target=first["id"])
    assert out["certainty"] == pytest.approx(0.9)
    with pytest.raises(MemoryFault, match="only what the user says"):
        g.remember("The router is outside.", origin="derived", scope="homelab", verdict="update",
                        target=first["id"])


def test_an_update_needs_a_live_note_of_the_same_type(g):
    first = _trip(g)
    with pytest.raises(MemoryFault, match="needs a target"):
        _trip(g, verdict="update")
    with pytest.raises(MemoryFault, match="is of type project"):
        g.remember("x y z", scope="homelab", verdict="update", target=first["id"])
    g.forget([first["id"]], "test")
    with pytest.raises(MemoryFault, match="archived"):
        _trip(g, verdict="update", target=first["id"])


def test_a_long_title_is_cut_at_a_word(g):
    out = _trip(g, text="Robin " + "walks " * 40 + "home.")
    title = g.read(out["id"])["title"]
    assert len(title) <= 120 and title.endswith("walks…")
