"""Tests voor inbox, slaapfase, samenvoegen, export, beheerpagina en het nachtscript."""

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


def test_inbox_writing_items_en_processed(g, brain):
    r = maintenance.inbox_write(g, "idee: dashboard voor de laadpaal")
    assert r["status"] == "in_inbox"
    assert maintenance.inbox_items(g) == [{"file": r["file"], "text": "idee: dashboard voor de laadpaal"}]
    maintenance.inbox_processed(g, r["file"], ["K-000001"])
    assert maintenance.inbox_items(g) == []
    assert (brain / "inbox" / "processed" / "2026-12" / r["file"]).exists()
    with pytest.raises(MemoryFault):
        maintenance.inbox_processed(g, "../INDEX.md")
    with pytest.raises(MemoryFault, match="nooit op"):
        maintenance.inbox_write(g, "password=SuperGeheim123")


def test_inbox_twee_messages_in_same_seconde(g):
    a = maintenance.inbox_write(g, "een")["file"]
    b = maintenance.inbox_write(g, "twee")["file"]
    assert a != b and len(maintenance.inbox_items(g)) == 2


# ---------------------------------------------------------------- slaapfase


def test_sleep_phase_archiveert_vervaagd_en_ongebruikt(g, clock, brain):
    clock.day = date(2024, 1, 1)
    g.remember("Een oude printer stond op zolder.", scope="homelab")          # vervaagt en wordt niet gebruikt
    g.remember("Het cluster heeft drie nodes.", scope="homelab", verdict="new")  # vervaagt maar wordt gebruikt
    g.remember("Beslissing: geen Docker in de LXC.", type_="decision", scope="homelab", verdict="new")
    clock.day = date(2026, 12, 9)
    g.read("K-000002")
    r = maintenance.sleep_phase(g)
    assert r["archived"] == ["K-000001"]
    assert list((brain / "archive").glob("K-000001-*.md"))
    assert g.search("printer")["count"] == 0 and g.search("printer", also_archive=True)["count"] == 1
    status = json.loads((brain / ".vor" / "sleep-phase.json").read_text())
    assert status["date"] == "2026-12-09" and status["work"] == {"inbox": 0, "duplicates": 0, "conflicts": 0}
    # gebruik is teruggeschreven in de frontmatter
    assert Note.read(next((brain / "knowledge").glob("K-000002-*.md"))).last_used == date.today()


def test_restore_out_archive_update_bevestiging(g, clock):
    clock.day = date(2024, 1, 1)
    g.remember("Een oude printer stond op zolder.", scope="homelab")
    clock.day = date(2026, 12, 9)
    maintenance.sleep_phase(g)
    r = g.confirm("K-000001", "https://bron.example/printer")
    assert r["restored_out_archive"] is True
    assert g.search("printer")["count"] == 1


def test_sleep_phase_gives_worklist(g):
    g.remember("De dochter heeft zwemles op maandagmiddag in het zwembad.", scope="family")
    g.remember("De dochter heeft zwemles op maandagmiddag in het zwembad!", scope="family", verdict="new")
    maintenance.inbox_write(g, "niet vergeten: zwemtas")
    r = maintenance.sleep_phase(g)
    assert r["work"]["duplicates"] == 1 and r["work"]["inbox"] == 1
    paar = r["worklist"]["duplicates"][0]
    assert (paar["keep"], paar["drop"]) == ("K-000001", "K-000002")


# ---------------------------------------------------------------- samenvoegen


def test_merge_houdt_oudste_id_en_set_relations_om(g, brain):
    g.remember("SwimClass", title="SwimClass", type_="project", scope="family")
    g.remember("Zwemles is op maandag.", scope="family", source="https://bron.example/a")
    g.remember("Zwemles is op maandagmiddag.", scope="family", verdict="new", source="https://bron.example/b")
    g.relate("K-000002", "belongs_to", "J-000001")
    g.remember("Tas inpakken voor zwemles.", scope="family", verdict="new")
    g.relate("K-000003", "complements", "K-000002")
    r = maintenance.add_together(g, "K-000002", "K-000001")  # volgorde maakt niet uit
    assert r == {"status": "merged", "keep": "K-000001", "drop": "K-000002", "certainty": 0.65}
    keep = g.read("K-000001")
    assert "maandagmiddag" in keep["text"]
    assert {"kind": "belongs_to", "id": "J-000001", "title": "SwimClass"} in keep["relations"]
    assert {"kind": "supplemented_by", "id": "K-000003", "title": "Tas inpakken voor zwemles."} in keep["relations"]
    drop = g.read("K-000002")
    assert drop["status"] == "merged" and drop["superseded_by"] == "K-000001"
    assert list((brain / "archive").glob("K-000002-*.md"))
    with pytest.raises(MemoryFault, match="hetzelfde type"):
        maintenance.add_together(g, "K-000001", "J-000001")


# ---------------------------------------------------------------- export


def test_export_without_git_en_index_en_bewaart_seven(g, brain, tmp_path):
    g.remember("Het cluster heeft drie nodes.", scope="homelab")
    target = tmp_path / "www" / "export"
    for i in range(9):
        path = export.create_export(brain, target, now=datetime(2026, 12, 1) + timedelta(days=i))
    assert len(export.exports(target)) == 7
    assert export.exports(target)[0] == path
    with tarfile.open(path) as tar:
        names = tar.getnames()
    assert "vor-brain/INDEX.md" in names
    assert any(n.startswith("vor-brain/kennis/K-000001") for n in names)
    assert not any(".git" in Path(n).parts or n.endswith("index.db") for n in names)
    assert oct(path.stat().st_mode & 0o777) == "0o640"


# ---------------------------------------------------------------- beheerpagina


def test_admin_measurements(g, clock):
    g.remember("Het cluster heeft drie nodes.", scope="homelab", origin="user_explicit")
    g.remember("Zwemles is op maandag.", scope="family")
    g.remember("Proxmox draait op drie kleine pc's met elk 16 GB.", scope="homelab", verdict="pushback",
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


def test_admin_page_is_veilige_html(g, tmp_path):
    g.remember("<script>alert(1)</script> staat in de titel", scope="homelab")
    g.read("K-000001")
    path = admin.write_admin(g, tmp_path / "www")
    text = path.read_text()
    assert text.startswith("<!DOCTYPE html>")
    assert "<script>" not in text and "&lt;script&gt;" in text
    for header in ("Overview", "Aandacht", "Usage", "Vinden", "Inflow", "Gezondheid", "Configuratie"):
        assert f"<h2>{header}" in text
    assert oct(path.stat().st_mode & 0o777) == "0o640"


# ---------------------------------------------------------------- CLI en nachtscript


def test_cli_sleep_phase_export_admin_inbox(brain, tmp_path, capsys):
    www = tmp_path / "www"
    assert cli.main(["--brain", str(brain), "inbox", "write", "idee:", "iets"]) == 0
    capsys.readouterr()
    assert cli.main(["--brain", str(brain), "sleep_phase", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["work"]["inbox"] == 1
    assert cli.main(["--brain", str(brain), "export", "--uit", str(www)]) == 0
    assert cli.main(["--brain", str(brain), "admin", "--uit", str(www)]) == 0
    assert (www / "index.html").exists() and export.exports(www / "export")
    assert cli.main(["--brain", str(brain), "inbox"]) == 0
    assert "idee: iets" in capsys.readouterr().out


def test_vor_night_roept_archivist_alleen_on_update_work(tmp_path):
    nep = tmp_path / "bin"
    nep.mkdir()
    log = tmp_path / "calls.log"
    (nep / "vor").write_text(
        f"#!/usr/bin/env bash\necho \"vor $*\" >> {log}\n"
        "if [[ $1 == sleep ]]; then echo \"$VOR_NEP_WORK\"; fi\n"
        "if [[ $1 == watch && ${VOR_NEP_MAY:-ja} == nee ]]; then echo 'zevendaags 75%'; exit 1; fi\n"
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
        "vor sleep --json", "vor watch --allow-background", "vor learn-budget start --task archivaris --kind onderhoud",
        "claude -p --model haiku", "vor learn-budget stop", "vor learn", "vor update --check", "vor export", "vor admin"]

    # Boven de budgetgrens slaat de nacht de archivaris over; de rest (export, beheerpagina) gaat gewoon door.
    log.unlink()
    r = subprocess.run([REPO / "scripts" / "vor-night"], env={**environment, "VOR_NEP_WORK": work, "VOR_NEP_MAY": "no"},
                       capture_output=True, text=True)
    assert r.returncode == 0 and "archivaris overgeslagen: zevendaags 75%" in r.stdout
    assert log.read_text().splitlines() == [
        "vor sleep --json", "vor watch --allow-background", "vor learn", "vor update --check", "vor export", "vor admin"]


def test_admin_page_shows_update(g, tmp_path, monkeypatch):
    from vor_mcp import update

    monkeypatch.setattr(update, "status_path", lambda: tmp_path / "update.json")
    (tmp_path / "update.json").write_text(json.dumps(
        {"version": "0.1.0 (abc1234, 09-12-2026)", "behind": 2, "new": ["Fase 2: Telegram"], "error": None}))
    learning = {"skills": {"active": [{"name": "agreements", "trial_until": "2026-12-24T03:00:00+00:00", "used": 2}],
                        "drafts": [], "archive": []},
             "learn_budget": "leerbudget: 1 van 5 punten gebruikt", "limits": "zevendaags 38%",
             "evals": "11/12 goed (2026-12-10)", "autonomy": "trial"}
    text = admin.write_admin(g, tmp_path / "www", learning=learning).read_text()
    assert "<h2>Leren</h2>" in text and "agreements" in text and "2× gebruikt" in text and "11/12 goed" in text
    assert "update beschikbaar" in text and "Fase 2: Telegram" in text and "abc1234" in text
