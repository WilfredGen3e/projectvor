"""Tests for inbox, sleep phase, merging, export, admin page and the night script."""

import json
import os
import shutil
import subprocess
import tarfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from vor_mcp import admin, cli, export, maintenance
from vor_mcp.memory import Memory, MemoryFault
from vor_mcp.note import Note

REPO = Path(__file__).resolve().parents[2]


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


# ---------------------------------------------------------------- inbox


def test_inbox_writing_items_and_processed(g, brain):
    r = maintenance.inbox_write(g, "idea: dashboard for the charging post")
    assert r["status"] == "in_inbox"
    assert maintenance.inbox_items(g) == [{"file": r["file"], "text": "idea: dashboard for the charging post"}]
    maintenance.inbox_processed(g, r["file"], ["K-000001"])
    assert maintenance.inbox_items(g) == []
    assert (brain / "inbox" / "processed" / "2026-12" / r["file"]).exists()
    with pytest.raises(MemoryFault):
        maintenance.inbox_processed(g, "../INDEX.md")
    with pytest.raises(MemoryFault, match="never stores"):
        maintenance.inbox_write(g, "password=SuperGeheim123")


def test_inbox_twee_messages_in_same_seconde(g):
    a = maintenance.inbox_write(g, "one")["file"]
    b = maintenance.inbox_write(g, "twee")["file"]
    assert a != b and len(maintenance.inbox_items(g)) == 2


# ---------------------------------------------------------------- sleep phase


def test_sleep_phase_archives_faded_and_unused(g, clock, brain):
    clock.day = date(2024, 1, 1)
    g.remember("An old printer was in the attic.", scope="homelab")          # fades and is not used
    g.remember("The cluster has three nodes.", scope="homelab", verdict="new")  # fades but is used
    g.remember("Decision: no Docker in the LXC.", type_="decision", scope="homelab", verdict="new")
    clock.day = date(2026, 12, 9)
    g.read("K-000002")
    r = maintenance.sleep_phase(g)
    assert r["archived"] == ["K-000001"]
    assert list((brain / "archive").glob("K-000001-*.md"))
    assert g.search("printer")["count"] == 0 and g.search("printer", also_archive=True)["count"] == 1
    status = json.loads((brain / ".vor" / "sleep-phase.json").read_text())
    assert status["date"] == "2026-12-09" and status["work"] == {"inbox": 0, "duplicates": 0, "conflicts": 0}
    # usage was written back into the front matter
    assert Note.read(next((brain / "knowledge").glob("K-000002-*.md"))).last_used == date.today()


def test_restore_out_archive_update_confirmation(g, clock):
    clock.day = date(2024, 1, 1)
    g.remember("An old printer was in the attic.", scope="homelab")
    clock.day = date(2026, 12, 9)
    maintenance.sleep_phase(g)
    r = g.confirm("K-000001", "https://bron.example/printer")
    assert r["restored_out_archive"] is True
    assert g.search("printer")["count"] == 1


def test_sleep_phase_gives_worklist(g):
    g.remember("The daughter has swimming lessons on Monday afternoon at the pool.", scope="family")
    g.remember("The daughter has swimming lessons on Monday afternoon at the pool!", scope="family", verdict="new")
    maintenance.inbox_write(g, "don't forget: swim bag")
    r = maintenance.sleep_phase(g)
    assert r["work"]["duplicates"] == 1 and r["work"]["inbox"] == 1
    paar = r["worklist"]["duplicates"][0]
    assert (paar["keep"], paar["drop"]) == ("K-000001", "K-000002")


# ---------------------------------------------------------------- samenvoegen


def test_merge_keeps_oldest_id_and_set_relations_to(g, brain):
    g.remember("SwimClass", title="SwimClass", type_="project", scope="family")
    g.remember("Zwemles is op maandag.", scope="family", source="https://bron.example/a")
    g.remember("Zwemles is op maandagmiddag.", scope="family", verdict="new", source="https://bron.example/b")
    g.relate("K-000002", "belongs_to", "J-000001")
    g.remember("Pack bag for swimming lessons.", scope="family", verdict="new")
    g.relate("K-000003", "complements", "K-000002")
    r = maintenance.add_together(g, "K-000002", "K-000001")  # order does not matter
    assert r == {"status": "merged", "keep": "K-000001", "drop": "K-000002", "certainty": 0.65}
    keep = g.read("K-000001")
    assert "maandagmiddag" in keep["text"]
    assert {"kind": "belongs_to", "id": "J-000001", "title": "SwimClass"} in keep["relations"]
    assert {"kind": "supplemented_by", "id": "K-000003", "title": "Pack bag for swimming lessons."} in keep["relations"]
    drop = g.read("K-000002")
    assert drop["status"] == "merged" and drop["superseded_by"] == "K-000001"
    assert list((brain / "archive").glob("K-000002-*.md"))
    with pytest.raises(MemoryFault, match="same type"):
        maintenance.add_together(g, "K-000001", "J-000001")


# ---------------------------------------------------------------- export


def test_export_without_git_and_index_and_keeps_seven(g, brain, tmp_path):
    g.remember("The cluster has three nodes.", scope="homelab")
    target = tmp_path / "www" / "export"
    for i in range(9):
        path = export.create_export(brain, target, now=datetime(2026, 12, 1) + timedelta(days=i))
    assert len(export.exports(target)) == 7
    assert export.exports(target)[0] == path
    with tarfile.open(path) as tar:
        names = tar.getnames()
    assert "vor-brain/INDEX.md" in names
    assert any(n.startswith("vor-brain/knowledge/K-000001") for n in names)
    assert not any(".git" in Path(n).parts or n.endswith("index.db") for n in names)
    assert oct(path.stat().st_mode & 0o777) == "0o640"


# ---------------------------------------------------------------- beheerpagina


def test_admin_measurements(g, clock):
    g.remember("The cluster has three nodes.", scope="homelab", origin="user_explicit")
    g.remember("Zwemles is op maandag.", scope="family")
    g.remember("Proxmox runs on three small PCs with 16 GB each.", scope="homelab", verdict="pushback",
              target="K-000001", origin="user_explicit")
    g.search("cluster")
    g.read("K-000001")
    g.search("christmas_tree")
    m = admin.measurements(g)
    assert m["total"] == 3
    assert m["per_type_scope"]["knowledge"] == {"homelab": 2, "family": 1}
    assert m["bands"]["> 0,8"] == 2 and m["bands"]["0,3–0,6"] == 1
    assert m["hit_rate_pct"] == 50 and m["knowledge_gaps"] == ["christmas_tree"]
    assert m["outcomes"] == {"new": 2, "pushback": 1}
    assert len(m["conflicts"]) == 1
    assert m["usage_active_pct"] == 33


def test_admin_page_is_safe_html(g, tmp_path):
    g.remember("<script>alert(1)</script> is in the title", scope="homelab")
    g.read("K-000001")
    path = admin.write_admin(g, tmp_path / "www")
    text = path.read_text()
    assert text.startswith("<!DOCTYPE html>")
    assert "<script>" not in text and "&lt;script&gt;" in text
    for header in ("Overview", "Attention", "Usage", "Finding", "Inflow", "Health", "Configuration"):
        assert f"<h2>{header}" in text
    assert oct(path.stat().st_mode & 0o777) == "0o640"


# ---------------------------------------------------------------- CLI en nachtscript


def test_cli_sleep_phase_export_admin_inbox(brain, tmp_path, capsys):
    www = tmp_path / "www"
    assert cli.main(["--brain", str(brain), "inbox", "write", "idea:", "something"]) == 0
    capsys.readouterr()
    assert cli.main(["--brain", str(brain), "sleep", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["work"]["inbox"] == 1
    assert cli.main(["--brain", str(brain), "export", "--out", str(www)]) == 0
    assert cli.main(["--brain", str(brain), "admin", "--out", str(www)]) == 0
    assert (www / "index.html").exists() and export.exports(www / "export")
    assert cli.main(["--brain", str(brain), "inbox"]) == 0
    assert "idea: something" in capsys.readouterr().out


def test_vor_night_calls_archivist_only_on_update_work(tmp_path):
    nep = tmp_path / "bin"
    nep.mkdir()
    log = tmp_path / "calls.log"
    (nep / "vor").write_text(
        f"#!/usr/bin/env bash\necho \"vor $*\" >> {log}\n"
        "if [[ $1 == sleep ]]; then echo \"$VOR_NEP_WORK\"; fi\n"
        "if [[ $1 == watch && ${VOR_NEP_MAY:-yes} == no ]]; then echo 'seven-day limit at 75%'; exit 1; fi\n"
    )
    (nep / "claude").write_text(f"#!/usr/bin/env bash\necho \"claude $1 $2 $3\" >> {log}\n")
    for f in nep.iterdir():
        f.chmod(0o755)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    environment = {**os.environ, "VOR_BIN": str(nep / "vor"), "CLAUDE_BIN": str(nep / "claude"),
                "VOR_RUNTIME": str(runtime)}

    no_work = json.dumps({"work": {"inbox": 0, "duplicates": 0}, "worklist": {}})
    r = subprocess.run([REPO / "scripts" / "vor-night"], env={**environment, "VOR_NEP_WORK": no_work})
    assert r.returncode == 0
    assert log.read_text().splitlines() == [
        "vor sleep --json", "vor learn", "vor update --check", "vor export", "vor admin"]

    log.unlink()
    work = json.dumps({"work": {"inbox": 2, "duplicates": 0}, "worklist": {"inbox": [{"file": "a.md"}]}})
    r = subprocess.run([REPO / "scripts" / "vor-night"], env={**environment, "VOR_NEP_WORK": work})
    assert r.returncode == 0
    assert log.read_text().splitlines() == [
        "vor sleep --json", "vor watch --allow-background", "vor learn-budget start --task archivist --kind maintenance",
        "claude -p --model haiku", "vor learn-budget stop", "vor learn", "vor update --check", "vor export", "vor admin"]

    # Above the budget limit the night skips the archivist; the rest (export, admin page) just goes on.
    log.unlink()
    r = subprocess.run([REPO / "scripts" / "vor-night"], env={**environment, "VOR_NEP_WORK": work, "VOR_NEP_MAY": "no"},
                       capture_output=True, text=True)
    assert r.returncode == 0 and "archivist skipped: seven-day limit at 75%" in r.stdout
    assert log.read_text().splitlines() == [
        "vor sleep --json", "vor watch --allow-background", "vor learn", "vor update --check", "vor export", "vor admin"]


def test_admin_page_shows_update(g, tmp_path, monkeypatch):
    from vor_mcp import update

    monkeypatch.setattr(update, "status_path", lambda: tmp_path / "update.json")
    (tmp_path / "update.json").write_text(json.dumps(
        {"version": "0.1.0 (abc1234, 09-12-2026)", "behind": 2, "new": ["Phase 2: Telegram"], "error": None}))
    learning = {"skills": {"active": [{"name": "agreements", "trial_until": "2026-12-24T03:00:00+00:00", "used": 2}],
                        "drafts": [], "archive": []},
             "learn_budget": "learning budget: 1 of 5 points used", "limits": "seven_day 38%",
             "evals": "11/12 right (2026-12-10)", "autonomy": "trial"}
    text = admin.write_admin(g, tmp_path / "www", learning=learning).read_text()
    assert "<h2>Learning</h2>" in text and "agreements" in text and "2× used" in text and "11/12 right" in text
    assert "update available" in text and "Phase 2: Telegram" in text and "abc1234" in text
