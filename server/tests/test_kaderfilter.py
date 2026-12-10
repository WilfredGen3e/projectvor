"""Het kaderfilter (ADR 0007): een beperkte sessie ziet alleen haar eigen kaders, nergens een spoor van de rest."""

import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from vor_mcp import cli, server
from vor_mcp.geheugen import Geheugen, GeheugenFout
from vor_mcp.index_md import maak_index_md

REPO = Path(__file__).resolve().parents[2]
GEHEIM_FEIT = "De VM-disks van het cluster staan op een NFS-share van een oude pc."
GEZIN_FEIT = "De kinderen gaan op woensdag zwemmen om vier uur."


@pytest.fixture
def brain(tmp_path):
    pad = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", pad)
    subprocess.run(["git", "-C", str(pad), "init", "-q"], check=True)
    return pad


@pytest.fixture
def eigenaar(brain):
    g = Geheugen(brain, vandaag=lambda: date(2026, 12, 9))
    g.onthoud(GEHEIM_FEIT, kader="homelab")        # K-000001
    g.onthoud(GEZIN_FEIT, kader="gezin")           # K-000002
    g.relateer("K-000002", "over", "K-000001")
    yield g
    g.sluit()


@pytest.fixture
def gezin(brain, eigenaar):
    g = Geheugen(brain, kaders=["gezin"], vandaag=lambda: date(2026, 12, 9))
    yield g
    g.sluit()


def test_zoek_toont_alleen_eigen_kaders(eigenaar, gezin):
    assert [t["id"] for t in eigenaar.zoek("NFS")["treffers"]] == ["K-000001"]
    assert gezin.zoek("NFS")["treffers"] == []
    assert [t["id"] for t in gezin.zoek("zwemmen")["treffers"]] == ["K-000002"]


def test_foutmeldingen_verraden_niet_welke_kaders_bestaan(gezin):
    # Een bestaand maar verboden kader geeft dezelfde melding als een kader dat niet bestaat.
    with pytest.raises(GeheugenFout) as verboden:
        gezin.zoek("NFS", kader="homelab")
    with pytest.raises(GeheugenFout) as onbestaand:
        gezin.zoek("NFS", kader="nergens")
    assert str(verboden.value).replace("homelab", "X") == str(onbestaand.value).replace("nergens", "X")
    assert "huis_sport_hobby" not in str(verboden.value)
    with pytest.raises(GeheugenFout) as e:
        gezin.onthoud("Iets over de NAS.", kader="homelab")
    assert "huis_sport_hobby" not in str(e.value) and "kies uit gezin" in str(e.value)


def test_lees_buiten_filter_is_hetzelfde_als_bestaat_niet(gezin):
    with pytest.raises(GeheugenFout) as verborgen:
        gezin.lees("K-000001")
    with pytest.raises(GeheugenFout) as onbestaand:
        gezin.lees("K-000099")
    assert str(verborgen.value).replace("K-000001", "X") == str(onbestaand.value).replace("K-000099", "X")


def test_relaties_naar_onzichtbare_notities_bestaan_niet(eigenaar, gezin):
    assert [r["id"] for r in eigenaar.lees("K-000002")["relaties"]] == ["K-000001"]
    assert gezin.lees("K-000002")["relaties"] == []


def test_onthoud_ziet_geen_kandidaten_buiten_het_filter(gezin):
    # Dezelfde tekst als de homelab-notitie: de eigenaar zou "controleer" krijgen, de gezinssessie niet.
    r = gezin.onthoud(GEHEIM_FEIT, kader="gezin")
    assert r["status"] == "nieuw"


def test_onthoud_doel_relateer_en_bevestig_buiten_het_filter_mislukken(gezin):
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        gezin.onthoud("Dit klopt niet.", kader="gezin", oordeel="tegenspraak", doel="K-000001")
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        gezin.onthoud("Gevolgtrekking.", kader="gezin", type_="inzicht", volgt_uit=["K-000001"])
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        gezin.relateer("K-000002", "over", "K-000001")
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        gezin.bevestig("K-000001", expliciet=True)
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        gezin.los_conflict("K-000001", "K-000002")


def test_conflicten_buiten_het_filter_zijn_onzichtbaar(eigenaar, gezin):
    eigenaar.onthoud("De VM-disks staan op de NAS.", kader="homelab", oordeel="tegenspraak", doel="K-000001")
    assert eigenaar.conflicten()["aantal"] == 1
    assert gezin.conflicten()["aantal"] == 0
    assert "Open conflicten" not in maak_index_md(gezin, gezin.kaders)


def test_dagboek_is_niet_beschikbaar_voor_een_beperkte_sessie(eigenaar, gezin):
    eigenaar.dagboek("schrijf", "Vandaag [[K-000001]] besproken.")
    with pytest.raises(GeheugenFout, match="niet beschikbaar"):
        gezin.dagboek("lees")
    with pytest.raises(GeheugenFout, match="niet beschikbaar"):
        gezin.dagboek("schrijf", "regel")


def test_index_voor_beperkte_sessie_bevat_geen_andere_kaders(eigenaar, gezin):
    eigenaar.onthoud("Koffie zwart.", kader="gezin", type_="voorkeur")
    tekst = maak_index_md(gezin, gezin.kaders)
    assert "zwemmen" in tekst and "NFS" not in tekst and "homelab" not in tekst and "D-2026" not in tekst
    assert "NFS" in maak_index_md(eigenaar)


def test_schrijven_in_beperkte_sessie_laat_het_volledige_index_md_intact(brain, eigenaar, gezin):
    gezin.onthoud("Boodschappen doen we op zaterdag.", kader="gezin")
    index = (brain / "INDEX.md").read_text(encoding="utf-8")
    assert "NFS" in index and "Boodschappen" in index  # volledig voor de eigenaar, niet het gefilterde


def test_onbekend_of_leeg_filter_faalt_dicht(brain, eigenaar):
    with pytest.raises(GeheugenFout, match="onbekend kader"):
        Geheugen(brain, kaders=["bestaat-niet"])
    leeg = Geheugen(brain, kaders=[])
    try:
        assert leeg.zoek("NFS")["treffers"] == [] and leeg.zoek("zwemmen")["treffers"] == []
        with pytest.raises(GeheugenFout):
            leeg.onthoud("Iets.", kader="gezin")
    finally:
        leeg.sluit()


def test_kaders_uit_omgeving(monkeypatch):
    monkeypatch.delenv("VOR_KADERS", raising=False)
    assert server.kaders_uit_omgeving() is None
    monkeypatch.setenv("VOR_KADERS", "")
    assert server.kaders_uit_omgeving() == []
    monkeypatch.setenv("VOR_KADERS", "gezin, homelab")
    assert server.kaders_uit_omgeving() == ["gezin", "homelab"]


def test_cli_index_tekst_volgt_vor_kaders(brain, eigenaar, monkeypatch, capsys):
    monkeypatch.setenv("VOR_KADERS", "gezin")
    assert cli.main(["--brain", str(brain), "index-tekst"]) == 0
    uit = capsys.readouterr().out
    assert "zwemmen" in uit and "NFS" not in uit
    monkeypatch.delenv("VOR_KADERS")
    assert cli.main(["--brain", str(brain), "index-tekst"]) == 0
    assert "NFS" in capsys.readouterr().out


def test_cli_zoek_respecteert_vor_kaders(brain, eigenaar, monkeypatch, capsys):
    monkeypatch.setenv("VOR_KADERS", "gezin")
    cli.main(["--brain", str(brain), "zoek", "NFS"])
    assert "K-000001" not in capsys.readouterr().out


def _profiel(brain, naam, kaders=("gezin",)):
    return Geheugen(brain, kaders=list(kaders), profiel=naam, vandaag=lambda: date(2026, 12, 9))


def test_elk_profiel_heeft_een_eigen_dagboek(brain, eigenaar):
    eigenaar.dagboek("schrijf", "Geheim plan van de eigenaar.")
    gezin, gast = _profiel(brain, "gezin"), _profiel(brain, "gast")
    assert gezin.dagboek("lees")["status"] == "leeg"
    gezin.dagboek("schrijf", "Zwemles verzet.")
    gezin.dagboek("schrijf", "Ook de pizza besproken.")
    tekst = gezin.dagboek("lees")["tekst"]
    assert "Zwemles" in tekst and "pizza" in tekst and "Geheim plan" not in tekst
    assert gast.dagboek("lees")["status"] == "leeg"
    assert "Zwemles" not in eigenaar.dagboek("lees")["tekst"]
    assert eigenaar.zoek("Zwemles verzet")["treffers"] == []                 # niet in de index
    assert (brain / "profielen" / "gezin" / "dagboek" / "D-2026-12-09.md").exists()
    with pytest.raises(GeheugenFout):
        gezin.dagboek("schrijf", "wachtwoord: hunter2hunter2")


@pytest.mark.parametrize("naam", ["../ik", "a/b", "", None])
def test_een_vreemde_profielnaam_geeft_geen_dagboek(brain, eigenaar, naam):
    with pytest.raises(GeheugenFout, match="niet beschikbaar"):
        _profiel(brain, naam).dagboek("schrijf", "regel")


def test_inbox_van_een_profiel_mag_niet_in_een_ander_kader_belanden(brain, eigenaar):
    from vor_mcp import onderhoud

    gezin = _profiel(brain, "gezin")
    naam = onderhoud.inbox_schrijf(gezin, "---\nkaders: homelab\n---\nzet dit bij het homelab")["bestand"]
    eigen = onderhoud.inbox_schrijf(eigenaar, "los idee")["bestand"]
    lijst = {i["bestand"]: i for i in onderhoud.inbox_lijst(eigenaar)}
    assert lijst[naam]["profiel"] == "gezin" and lijst[naam]["kaders"] == ["gezin"]
    assert "kaders" not in lijst[eigen]
    with pytest.raises(GeheugenFout, match="alleen gezin"):
        onderhoud.inbox_verwerkt(eigenaar, naam, ["K-000001"])               # homelab
    assert onderhoud.inbox_verwerkt(eigenaar, naam, ["K-000002"])["status"] == "verwerkt"
