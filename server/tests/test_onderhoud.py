"""Tests voor inbox, slaapfase, samenvoegen, export, beheerpagina en het nachtscript."""

import json
import os
import shutil
import subprocess
import tarfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from vor_mcp import beheer, cli, export, onderhoud
from vor_mcp.geheugen import Geheugen, GeheugenFout
from vor_mcp.notitie import Notitie

REPO = Path(__file__).resolve().parents[2]


class Klok:
    def __init__(self, dag=date(2026, 12, 9)):
        self.dag = dag

    def __call__(self):
        return self.dag


@pytest.fixture
def brain(tmp_path):
    pad = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", pad)
    subprocess.run(["git", "-C", str(pad), "init", "-q"], check=True)
    return pad


@pytest.fixture
def klok():
    return Klok()


@pytest.fixture
def g(brain, klok):
    geheugen = Geheugen(brain, vandaag=klok)
    yield geheugen
    geheugen.sluit()


# ---------------------------------------------------------------- inbox


def test_inbox_schrijven_lijst_en_verwerkt(g, brain):
    r = onderhoud.inbox_schrijf(g, "idee: dashboard voor de laadpaal")
    assert r["status"] == "in_inbox"
    assert onderhoud.inbox_lijst(g) == [{"bestand": r["bestand"], "tekst": "idee: dashboard voor de laadpaal"}]
    onderhoud.inbox_verwerkt(g, r["bestand"], ["K-000001"])
    assert onderhoud.inbox_lijst(g) == []
    assert (brain / "inbox" / "verwerkt" / "2026-12" / r["bestand"]).exists()
    with pytest.raises(GeheugenFout):
        onderhoud.inbox_verwerkt(g, "../INDEX.md")
    with pytest.raises(GeheugenFout, match="nooit op"):
        onderhoud.inbox_schrijf(g, "password=SuperGeheim123")


def test_inbox_twee_berichten_in_dezelfde_seconde(g):
    a = onderhoud.inbox_schrijf(g, "een")["bestand"]
    b = onderhoud.inbox_schrijf(g, "twee")["bestand"]
    assert a != b and len(onderhoud.inbox_lijst(g)) == 2


# ---------------------------------------------------------------- slaapfase


def test_slaapfase_archiveert_vervaagd_en_ongebruikt(g, klok, brain):
    klok.dag = date(2024, 1, 1)
    g.onthoud("Een oude printer stond op zolder.", kader="homelab")          # vervaagt en wordt niet gebruikt
    g.onthoud("Het cluster heeft drie nodes.", kader="homelab", oordeel="nieuw")  # vervaagt maar wordt gebruikt
    g.onthoud("Beslissing: geen Docker in de LXC.", type_="beslissing", kader="homelab", oordeel="nieuw")
    klok.dag = date(2026, 12, 9)
    g.lees("K-000002")
    r = onderhoud.slaapfase(g)
    assert r["gearchiveerd"] == ["K-000001"]
    assert list((brain / "archief").glob("K-000001-*.md"))
    assert g.zoek("printer")["aantal"] == 0 and g.zoek("printer", ook_archief=True)["aantal"] == 1
    status = json.loads((brain / ".vor" / "slaapfase.json").read_text())
    assert status["datum"] == "2026-12-09" and status["werk"] == {"inbox": 0, "dubbelen": 0, "conflicten": 0}
    # gebruik is teruggeschreven in de frontmatter
    assert Notitie.lees(next((brain / "kennis").glob("K-000002-*.md"))).laatst_gebruikt == date.today()


def test_herstel_uit_archief_bij_bevestiging(g, klok):
    klok.dag = date(2024, 1, 1)
    g.onthoud("Een oude printer stond op zolder.", kader="homelab")
    klok.dag = date(2026, 12, 9)
    onderhoud.slaapfase(g)
    r = g.bevestig("K-000001", "https://bron.example/printer")
    assert r["hersteld_uit_archief"] is True
    assert g.zoek("printer")["aantal"] == 1


def test_slaapfase_geeft_werklijst(g):
    g.onthoud("De dochter heeft zwemles op maandagmiddag in het zwembad.", kader="gezin")
    g.onthoud("De dochter heeft zwemles op maandagmiddag in het zwembad!", kader="gezin", oordeel="nieuw")
    onderhoud.inbox_schrijf(g, "niet vergeten: zwemtas")
    r = onderhoud.slaapfase(g)
    assert r["werk"]["dubbelen"] == 1 and r["werk"]["inbox"] == 1
    paar = r["werklijst"]["dubbelen"][0]
    assert (paar["behoud"], paar["weg"]) == ("K-000001", "K-000002")


# ---------------------------------------------------------------- samenvoegen


def test_samenvoegen_houdt_oudste_id_en_zet_relaties_om(g, brain):
    g.onthoud("Zwemles", titel="Zwemles", type_="project", kader="gezin")
    g.onthoud("Zwemles is op maandag.", kader="gezin", bron="https://bron.example/a")
    g.onthoud("Zwemles is op maandagmiddag.", kader="gezin", oordeel="nieuw", bron="https://bron.example/b")
    g.relateer("K-000002", "hoort_bij", "J-000001")
    g.onthoud("Tas inpakken voor zwemles.", kader="gezin", oordeel="nieuw")
    g.relateer("K-000003", "vult_aan", "K-000002")
    r = onderhoud.voeg_samen(g, "K-000002", "K-000001")  # volgorde maakt niet uit
    assert r == {"status": "samengevoegd", "behoud": "K-000001", "weg": "K-000002", "zekerheid": 0.65}
    behoud = g.lees("K-000001")
    assert "maandagmiddag" in behoud["tekst"]
    assert {"soort": "hoort_bij", "id": "J-000001", "titel": "Zwemles"} in behoud["relaties"]
    assert {"soort": "aangevuld_door", "id": "K-000003", "titel": "Tas inpakken voor zwemles."} in behoud["relaties"]
    weg = g.lees("K-000002")
    assert weg["status"] == "samengevoegd" and weg["vervangen_door"] == "K-000001"
    assert list((brain / "archief").glob("K-000002-*.md"))
    with pytest.raises(GeheugenFout, match="hetzelfde type"):
        onderhoud.voeg_samen(g, "K-000001", "J-000001")


# ---------------------------------------------------------------- export


def test_export_zonder_git_en_index_en_bewaart_zeven(g, brain, tmp_path):
    g.onthoud("Het cluster heeft drie nodes.", kader="homelab")
    doel = tmp_path / "www" / "export"
    for i in range(9):
        pad = export.maak_export(brain, doel, nu=datetime(2026, 12, 1) + timedelta(days=i))
    assert len(export.exports(doel)) == 7
    assert export.exports(doel)[0] == pad
    with tarfile.open(pad) as tar:
        namen = tar.getnames()
    assert "vor-brain/INDEX.md" in namen
    assert any(n.startswith("vor-brain/kennis/K-000001") for n in namen)
    assert not any(".git" in Path(n).parts or n.endswith("index.db") for n in namen)
    assert oct(pad.stat().st_mode & 0o777) == "0o640"


# ---------------------------------------------------------------- beheerpagina


def test_beheer_metingen(g, klok):
    g.onthoud("Het cluster heeft drie nodes.", kader="homelab", herkomst="gebruiker_expliciet")
    g.onthoud("Zwemles is op maandag.", kader="gezin")
    g.onthoud("Proxmox draait op drie kleine pc's met elk 16 GB.", kader="homelab", oordeel="tegenspraak",
              doel="K-000001", herkomst="gebruiker_expliciet")
    g.zoek("cluster")
    g.lees("K-000001")
    g.zoek("kerstboom")
    m = beheer.metingen(g)
    assert m["totaal"] == 3
    assert m["per_type_kader"]["kennis"] == {"homelab": 2, "gezin": 1}
    assert m["banden"]["> 0,8"] == 2 and m["banden"]["0,3–0,6"] == 1
    assert m["trefkans_pct"] == 50 and m["kennisgaten"] == ["kerstboom"]
    assert m["uitkomsten"] == {"nieuw": 2, "tegenspraak": 1}
    assert len(m["conflicten"]) == 1
    assert m["gebruik_actief_pct"] == 33


def test_beheerpagina_is_veilige_html(g, tmp_path):
    g.onthoud("<script>alert(1)</script> staat in de titel", kader="homelab")
    g.lees("K-000001")
    pad = beheer.schrijf_beheer(g, tmp_path / "www")
    tekst = pad.read_text()
    assert tekst.startswith("<!DOCTYPE html>")
    assert "<script>" not in tekst and "&lt;script&gt;" in tekst
    for kop in ("Overzicht", "Aandacht", "Gebruik", "Vinden", "Instroom", "Gezondheid", "Configuratie"):
        assert f"<h2>{kop}" in tekst
    assert oct(pad.stat().st_mode & 0o777) == "0o640"


# ---------------------------------------------------------------- CLI en nachtscript


def test_cli_slaapfase_export_beheer_inbox(brain, tmp_path, capsys):
    www = tmp_path / "www"
    assert cli.main(["--brain", str(brain), "inbox", "schrijf", "idee:", "iets"]) == 0
    capsys.readouterr()
    assert cli.main(["--brain", str(brain), "slaapfase", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["werk"]["inbox"] == 1
    assert cli.main(["--brain", str(brain), "export", "--uit", str(www)]) == 0
    assert cli.main(["--brain", str(brain), "beheer", "--uit", str(www)]) == 0
    assert (www / "index.html").exists() and export.exports(www / "export")
    assert cli.main(["--brain", str(brain), "inbox"]) == 0
    assert "idee: iets" in capsys.readouterr().out


def test_vor_nacht_roept_archivaris_alleen_aan_bij_werk(tmp_path):
    nep = tmp_path / "bin"
    nep.mkdir()
    log = tmp_path / "aanroepen.log"
    (nep / "vor").write_text(
        f"#!/usr/bin/env bash\necho \"vor $*\" >> {log}\n"
        "if [[ $1 == slaapfase ]]; then echo \"$VOR_NEP_WERK\"; fi\n"
        "if [[ $1 == waak && ${VOR_NEP_MAG:-ja} == nee ]]; then echo 'zevendaags 75%'; exit 1; fi\n"
    )
    (nep / "claude").write_text(f"#!/usr/bin/env bash\necho \"claude $1 $2 $3\" >> {log}\n")
    for f in nep.iterdir():
        f.chmod(0o755)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    omgeving = {**os.environ, "VOR_BIN": str(nep / "vor"), "CLAUDE_BIN": str(nep / "claude"),
                "VOR_RUNTIME": str(runtime)}

    geen_werk = json.dumps({"werk": {"inbox": 0, "dubbelen": 0}, "werklijst": {}})
    r = subprocess.run([REPO / "scripts" / "vor-nacht"], env={**omgeving, "VOR_NEP_WERK": geen_werk})
    assert r.returncode == 0
    assert log.read_text().splitlines() == [
        "vor slaapfase --json", "vor leer", "vor update --controleer", "vor export", "vor beheer"]

    log.unlink()
    werk = json.dumps({"werk": {"inbox": 2, "dubbelen": 0}, "werklijst": {"inbox": [{"bestand": "a.md"}]}})
    r = subprocess.run([REPO / "scripts" / "vor-nacht"], env={**omgeving, "VOR_NEP_WERK": werk})
    assert r.returncode == 0
    assert log.read_text().splitlines() == [
        "vor slaapfase --json", "vor waak --mag-achtergrond", "vor leerbudget start --taak archivaris --soort onderhoud",
        "claude -p --model haiku", "vor leerbudget stop", "vor leer", "vor update --controleer", "vor export", "vor beheer"]

    # Boven de budgetgrens slaat de nacht de archivaris over; de rest (export, beheerpagina) gaat gewoon door.
    log.unlink()
    r = subprocess.run([REPO / "scripts" / "vor-nacht"], env={**omgeving, "VOR_NEP_WERK": werk, "VOR_NEP_MAG": "nee"},
                       capture_output=True, text=True)
    assert r.returncode == 0 and "archivaris overgeslagen: zevendaags 75%" in r.stdout
    assert log.read_text().splitlines() == [
        "vor slaapfase --json", "vor waak --mag-achtergrond", "vor leer", "vor update --controleer", "vor export", "vor beheer"]


def test_beheerpagina_toont_update(g, tmp_path, monkeypatch):
    from vor_mcp import update

    monkeypatch.setattr(update, "status_pad", lambda: tmp_path / "update.json")
    (tmp_path / "update.json").write_text(json.dumps(
        {"versie": "0.1.0 (abc1234, 09-12-2026)", "achter": 2, "nieuw": ["Fase 2: Telegram"], "fout": None}))
    leren = {"skills": {"actief": [{"naam": "afspraken", "proef_tot": "2026-12-24T03:00:00+00:00", "gebruikt": 2}],
                        "concepten": [], "archief": []},
             "leerbudget": "leerbudget: 1 van 5 punten gebruikt", "limieten": "zevendaags 38%",
             "toets": "11/12 goed (2026-12-10)", "autonomie": "proef"}
    tekst = beheer.schrijf_beheer(g, tmp_path / "www", leren=leren).read_text()
    assert "<h2>Leren</h2>" in tekst and "afspraken" in tekst and "2× gebruikt" in tekst and "11/12 goed" in tekst
    assert "update beschikbaar" in tekst and "Fase 2: Telegram" in tekst and "abc1234" in tekst
