"""Tests voor de geheugenkern: de vier uitkomsten van onthoud, zekerheid, verval, conflicten en index."""

import asyncio
import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from vor_mcp import server
from vor_mcp.geheugen import Geheugen, GeheugenFout, gelijkenis, lijkt_geheim
from vor_mcp.notitie import Notitie

REPO = Path(__file__).resolve().parents[2]
FEIT = "De VM-disks van het cluster staan op een NFS-share van een oude pc."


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


def commits(brain):
    uit = subprocess.run(["git", "-C", str(brain), "log", "--format=%s"], capture_output=True, text=True)
    return uit.stdout.split("\n")[:-1]


# ---------------------------------------------------------------- de vier uitkomsten (spec §8)


def test_nieuw(g, brain):
    r = g.onthoud(FEIT, kader="homelab", onderwerpen=["proxmox"], synoniemen=["NAS"])
    assert r == {"status": "nieuw", "id": "K-000001", "zekerheid": 0.5}
    pad = next((brain / "kennis").glob("K-000001-*.md"))
    n = Notitie.lees(pad)
    assert n.titel == FEIT and n.herkomst == "gebruiker_terloops" and n.bronnen == ["gesprek:2026-12-09"]
    assert commits(brain) == ["vor: nieuw K-000001"]
    assert "K-000001" in (brain / "INDEX.md").read_text()


def test_lijkt_erop_vraagt_eerst_een_oordeel(g):
    g.onthoud(FEIT, kader="homelab")
    r = g.onthoud("VM-disks van het cluster staan op een NFS-share op de oude pc.", kader="homelab")
    assert r["status"] == "controleer"
    assert r["kandidaten"][0]["id"] == "K-000001"
    assert len(g.index.alle(type="kennis")) == 1  # nog niets aangemaakt


def test_iets_anders_wordt_direct_nieuw(g):
    g.onthoud(FEIT, kader="homelab")
    r = g.onthoud("De dochter heeft zwemles op maandag.", kader="gezin")
    assert r["status"] == "nieuw"


def test_zelfde_bevestigt_maar_dezelfde_dag_telt_een_keer(g, klok):
    g.onthoud(FEIT, kader="homelab")
    r = g.onthoud(FEIT, kader="homelab", oordeel="zelfde", doel="K-000001")
    assert r["status"] == "al_geteld"
    klok.dag += timedelta(days=3)
    r = g.onthoud(FEIT, kader="homelab", oordeel="zelfde", doel="K-000001")
    assert r["status"] == "bevestigd" and r["zekerheid_na"] == 0.65


def test_versterking_volgt_de_formule(g):
    g.onthoud(FEIT, kader="homelab")
    waarden = [g.bevestig("K-000001", f"https://bron.example/{i}")["zekerheid_na"] for i in range(3)]
    assert waarden == [0.65, 0.755, 0.8285]  # 0,50 → 0,65 → 0,76 → 0,83 (spec §7)
    assert g.bevestig("K-000001", "https://bron.example/0")["status"] == "al_geteld"


def test_expliciet_minstens_095(g):
    g.onthoud(FEIT, kader="homelab")
    assert g.bevestig("K-000001", expliciet=True)["zekerheid_na"] == 0.95
    assert g.onthoud("Iets nieuws over Home Assistant.", kader="homelab",
                     herkomst="gebruiker_expliciet")["zekerheid"] == 0.9


def test_aanvulling(g):
    g.onthoud(FEIT, kader="homelab")
    r = g.onthoud("De NFS-share draait op een schijf uit 2009.", kader="homelab", oordeel="aanvulling",
                  doel="K-000001")
    assert r["status"] == "aanvulling" and r["vult_aan"] == "K-000001"
    assert {"soort": "aangevuld_door", "id": r["id"], "titel": "De NFS-share draait op een schijf uit 2009."} in \
        g.lees("K-000001")["relaties"]


def test_tegenspraak_geeft_conflict_en_gebruiker_beslist(g, brain):
    g.onthoud(FEIT, kader="homelab")
    r = g.onthoud("De VM-disks staan op de NAS.", kader="homelab", oordeel="tegenspraak", doel="K-000001")
    assert r["status"] == "conflict" and r["oud"]["id"] == "K-000001"
    c = g.conflicten()
    assert c["aantal"] == 1 and c["conflicten"][0]["oud"]["id"] == "K-000001"
    assert "Open conflicten" in (brain / "INDEX.md").read_text()

    uit = g.los_conflict("K-000002", "K-000001")
    assert uit == {"status": "opgelost", "winnaar": "K-000002", "zekerheid": 0.95, "vervangen": "K-000001"}
    assert g.conflicten()["aantal"] == 0
    assert list((brain / "archief").glob("K-000001-*.md"))
    assert not list((brain / "kennis").glob("K-000001-*.md"))
    assert g.lees("K-000001")["vervangen_door"] == "K-000002"
    assert [t["id"] for t in g.zoek("VM-disks")["treffers"]] == ["K-000002"]


def test_tegenspraak_tegen_sterke_kennis_telt_eerst_als_tegenbewijs(g):
    g.onthoud(FEIT, kader="homelab")
    g.bevestig("K-000001", expliciet=True)  # 0,95
    r = g.onthoud("De VM-disks staan op de NAS.", kader="homelab", oordeel="tegenspraak", doel="K-000001")
    assert r["status"] == "tegenbewijs" and r["tegenbewijs"] == 1
    assert g.conflicten()["aantal"] == 0
    r = g.onthoud("De VM-disks staan echt op de NAS, zag ik vandaag.", kader="homelab", oordeel="tegenspraak",
                  doel="K-000001")
    assert r["status"] == "conflict"


def test_gebruiker_expliciet_spreekt_sterke_kennis_direct_tegen(g):
    g.onthoud(FEIT, kader="homelab")
    g.bevestig("K-000001", expliciet=True)
    r = g.onthoud("De VM-disks staan op de NAS.", kader="homelab", herkomst="gebruiker_expliciet",
                  oordeel="tegenspraak", doel="K-000001")
    assert r["status"] == "conflict"


def test_los_conflict_met_tekst_bevestigt_alleen_wat_de_gebruiker_zei(g, brain):
    g.onthoud("Koffie zwart, zonder suiker.", kader="gezin", type_="voorkeur")
    g.onthoud("Koffie met melk en twee suikers.", kader="gezin", type_="voorkeur", oordeel="tegenspraak",
              doel="V-000001")
    uit = g.los_conflict("V-000002", "V-000001", tekst="Koffie met melk en suiker.")
    assert uit["status"] == "opgelost" and uit["zekerheid"] == 0.95
    n = g.lees("V-000002")
    assert "twee" not in n["tekst"] and n["tekst"].startswith("Koffie met melk en suiker")
    assert "twee" not in n["titel"]
    assert g.lees("V-000001")["vervangen_door"] == "V-000002"
    assert "tekst_aangepast" in (brain / ".vor" / "log").glob("*.jsonl").__next__().read_text()


def test_los_conflict_weigert_lege_of_geheime_tekst(g):
    g.onthoud(FEIT, kader="homelab")
    g.onthoud("De VM-disks staan op de NAS.", kader="homelab", oordeel="tegenspraak", doel="K-000001")
    with pytest.raises(GeheugenFout):
        g.los_conflict("K-000002", "K-000001", tekst="  ")
    with pytest.raises(GeheugenFout):
        g.los_conflict("K-000002", "K-000001", tekst="wachtwoord=hunter2hunter2")
    assert g.conflicten()["aantal"] == 1


def test_los_conflict_weigert_zonder_tegenspraak(g):
    g.onthoud(FEIT, kader="homelab")
    g.onthoud("Iets heel anders over het gezin.", kader="gezin")
    with pytest.raises(GeheugenFout, match="weerspreken elkaar niet"):
        g.los_conflict("K-000002", "K-000001")


# ---------------------------------------------------------------- zekerheid en verval


def test_verval_halveert_in_een_jaar_en_bevestigen_herstelt(g, klok):
    g.onthoud(FEIT, kader="homelab", herkomst="gebruiker_expliciet")
    klok.dag += timedelta(days=365)
    assert g.zoek("NFS")["treffers"][0]["zekerheid"] == 0.45
    g.bevestig("K-000001", "https://bron.example/x")
    assert g.zoek("NFS")["treffers"][0]["zekerheid"] == 0.93


def test_personen_vervallen_niet_en_hebben_geen_zekerheid(g, klok, brain):
    r = g.onthoud("Buurman, helpt met klussen.", titel="Buurman", type_="persoon", kader="huis_sport_hobby")
    assert r["zekerheid"] is None
    tekst = next((brain / "mensen").glob("P-000001-*.md")).read_text()
    assert "zekerheid" not in tekst
    klok.dag += timedelta(days=2000)
    assert "zekerheid" not in g.zoek("Buurman")["treffers"][0]


def test_inzicht_vraagt_volgt_uit_en_is_niet_zekerder_dan_bron(g):
    g.onthoud(FEIT, kader="homelab")
    with pytest.raises(GeheugenFout, match="volgt_uit"):
        g.onthoud("De opslag is een risico.", type_="inzicht", herkomst="afgeleid", kader="homelab")
    g.onthoud("Oude schijven gaan vaak na tien jaar stuk.", kader="homelab", herkomst="extern",
              bron="https://bron.example/schijven")
    r = g.onthoud("De opslag van het cluster is een risico.", type_="inzicht", herkomst="afgeleid", kader="homelab",
                  volgt_uit=["K-000001", "K-000002"])
    assert r["zekerheid"] == 0.3
    for i in range(5):
        g.bevestig(r["id"], f"https://bron.example/{i}")
    assert g.lees(r["id"])["zekerheid"] == 0.4  # plafond: de zwakste bron (extern, 0,40)


def test_extern_vraagt_een_bron(g):
    with pytest.raises(GeheugenFout, match="bron"):
        g.onthoud("Proxmox 9 is uit.", kader="homelab", herkomst="extern")


# ---------------------------------------------------------------- invoercontrole


def test_geheimen_worden_geweigerd(g):
    for tekst in ["wachtwoord: Zomer2026!!", "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789",
                  "123456789:AAH-abcdefghijklmnopqrstuvwxyz012345"]:
        with pytest.raises(GeheugenFout, match="nooit op"):
            g.onthoud(tekst, kader="homelab")
    assert not lijkt_geheim("Het wachtwoordbeleid vraagt 14 tekens.")


def test_onbekend_kader_type_en_onderwerp(g, brain):
    with pytest.raises(GeheugenFout, match="kader"):
        g.onthoud(FEIT, kader="werk")
    with pytest.raises(GeheugenFout, match="type"):
        g.onthoud(FEIT, kader="homelab", type_="mening")
    g.inst["onderwerpen"] = ["proxmox"]
    with pytest.raises(GeheugenFout, match="vaste lijst"):
        g.onthoud(FEIT, kader="homelab", onderwerpen=["opslag"])


def test_ongeldig_id(g):
    with pytest.raises(GeheugenFout, match="geen geldig ID"):
        g.lees("../etc/passwd")
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        g.lees("K-999999")


# ---------------------------------------------------------------- relaties, dagboek, index


def test_relateer_en_omgekeerde_richting(g):
    g.onthoud("Homelab", titel="Homelab", type_="project", kader="homelab")
    g.onthoud(FEIT, kader="homelab")
    assert g.relateer("K-000001", "hoort_bij", "J-000001")["status"] == "gerelateerd"
    assert g.relateer("K-000001", "hoort_bij", "J-000001")["status"] == "bestond_al"
    assert {"soort": "bevat", "id": "K-000001", "titel": FEIT} in g.lees("J-000001")["relaties"]
    with pytest.raises(GeheugenFout, match="onbekende relatie"):
        g.relateer("K-000001", "houdt_van", "J-000001")


def test_dagboek(g, brain):
    assert g.dagboek("lees")["status"] == "leeg"
    g.onthoud(FEIT, kader="homelab")
    g.dagboek("schrijf", "Opslag besproken, zie [[K-000001]].")
    g.dagboek("schrijf", "Plan: NAS bekijken.")
    r = g.dagboek("lees")
    assert r["tekst"].count("\n- ") == 1 and "[[K-000001]]" in r["tekst"]
    assert r["relaties"] == [{"soort": "over", "id": "K-000001"}]
    with pytest.raises(GeheugenFout, match="toekomst"):
        g.dagboek("schrijf", "x", "2099-01-01")


def test_handmatige_wijziging_wordt_ingelezen(g, brain):
    g.onthoud(FEIT, kader="homelab")
    pad = next((brain / "kennis").glob("K-000001-*.md"))
    pad.write_text(pad.read_text().replace("oude pc", "Raspberry Pi"))
    assert g.zoek("Raspberry")["aantal"] == 1


def test_herbouw_herstelt_gebruik_uit_logboek(g, brain, klok):
    g.onthoud(FEIT, kader="homelab")
    klok.dag += timedelta(days=10)
    g.lees("K-000001")
    (brain / ".vor" / "index.db").unlink()
    g2 = Geheugen(brain, vandaag=klok)
    assert g2.index.rij("K-000001")["laatst_gebruikt"] == date.today().isoformat()  # logboek gebruikt echte tijd
    assert g2.herbouw()["notities"] == 1
    g2.sluit()


def test_index_md_blijft_klein(brain, klok):
    g = Geheugen(brain, vandaag=klok, commit=False)
    for i in range(200):
        g.onthoud(f"Voorkeur nummer {i}: " + "x" * 80 + f" {i}", type_="voorkeur", kader="gezin", oordeel="nieuw")
    assert len((brain / "INDEX.md").read_bytes()) <= 6000
    g.sluit()


def test_gelijkenis():
    assert gelijkenis(FEIT, FEIT) == 1.0
    assert gelijkenis(FEIT, "Zwemles op maandag") < 0.1


# ---------------------------------------------------------------- via MCP


def test_tools_via_mcp(brain, monkeypatch):
    monkeypatch.setenv("VOR_BRAIN", str(brain))
    monkeypatch.setattr(server, "_geheugen", None)
    namen = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert namen == set(server.TOOLS)

    def roep(naam, **args):
        uit = asyncio.run(server.mcp.call_tool(naam, args))
        return json.loads(uit.content[0].text)

    assert roep("onthoud", tekst=FEIT, kader="homelab")["id"] == "K-000001"
    assert roep("zoek", vraag="NFS")["aantal"] == 1
    assert roep("onthoud", tekst=FEIT, kader="werk")["status"] == "fout"
    monkeypatch.setattr(server, "_geheugen", None)


# ---------------------------------------------------------------- vergeten op woord van de gebruiker


def test_vergeet_archiveert_zonder_te_wissen_en_heft_conflict_op(g, brain):
    a = g.onthoud("Stefans hond heet Bram en is een labrador.", kader="gezin")["id"]
    b = g.onthoud("De kat heet Mees en is zwart.", kader="gezin")["id"]
    g.relateer(a, "weerspreekt", b)
    uit = g.vergeet([a], "dat was testinhoud")
    assert uit["vergeten"] == [a]
    assert g.lees(a)["status"] == "gearchiveerd" and (brain / "archief").glob(f"{a}*")
    assert g.lees(b)["status"] == "actief"  # het conflict is opgeheven
    assert not [r for r in g.lees(b)["relaties"] if r["soort"] == "weerspreekt"]
    assert all(t["id"] != a for t in g.zoek("Bram")["treffers"])
    assert "vor: vergeet " + a in commits(brain)[0]
    from vor_mcp import logboek

    regel = [r for r in logboek.lees(brain) if r["actie"] == "vergeet"][0]
    assert regel["id"] == a and "testinhoud" in regel["reden"] and regel["door"] == "gebruiker"


def test_vergeet_meldt_wat_nog_verwijst_en_laat_dagboek_staan(g):
    a = g.onthoud("Stefans hond heet Bram en is een labrador.", kader="gezin")["id"]
    b = g.onthoud("De kat heet Mees en is zwart.", kader="gezin")["id"]
    g.relateer(b, "volgt_uit", a)
    uit = g.vergeet([a, a], "testinhoud")
    assert [v["id"] for v in uit["verwijzen_nog_naar"]] == [b]
    assert g.vergeet([a], "nog eens")["al_gearchiveerd"] == [a]
    g.dagboek("schrijf", "iets")
    with pytest.raises(GeheugenFout, match="blijft staan"):
        g.vergeet(["D-2026-12-09"], "weg")


def test_vergeet_vraagt_om_reden_en_geen_geheim(g):
    a = g.onthoud("Stefans hond heet Bram en is een labrador.", kader="gezin")["id"]
    with pytest.raises(GeheugenFout, match="reden ontbreekt"):
        g.vergeet([a], "  ")
    with pytest.raises(GeheugenFout, match="geheim"):
        g.vergeet([a], "password=hunter2hunter2hunter2")
    with pytest.raises(GeheugenFout, match="bestaat niet"):
        g.vergeet(["K-999999"], "weg")
