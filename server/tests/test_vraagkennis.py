"""Tests voor kennis per vraag: relevantie, budget, herhaling, kaders en faalveiligheid. Alleen testdata."""

import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vor_mcp import vraagkennis as vk
from vor_mcp.geheugen import Geheugen

REPO = Path(__file__).resolve().parents[2]

FEITEN = [
    ("De vaste sportdag is dinsdag; dan gaat de eigenaar hardlopen.", "huis_sport_hobby"),
    ("De wifi-router staat in de gang.", "homelab"),
    ("De eigenaar drinkt koffie met melk en suiker.", "huis_sport_hobby"),
    ("De eigenaar heeft twee kinderen, Anna en Bas.", "gezin"),
    ("Anna is 5 jaar en Bas is 3 jaar.", "gezin"),
    ("De hond heet Rex en is een labrador.", "gezin"),
    ("De NAS draait Proxmox Backup Server op de oude pc.", "homelab"),
    ("De printer staat op zolder en is een Brother.", "homelab"),
    ("De eigenaar leest graag science fiction in het weekend.", "huis_sport_hobby"),
    ("De wekker gaat doordeweeks om half zeven.", "huis_sport_hobby"),
    ("De auto is een grijze stationwagon.", "huis_sport_hobby"),
    ("Het wachtwoordbeleid van de NAS vraagt twaalf tekens.", "homelab"),
    ("De eigenaar wil in het voorjaar een halve marathon lopen.", "huis_sport_hobby"),
]


@pytest.fixture
def g(tmp_path):
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    subprocess.run(["git", "-C", str(brain), "init", "-q"], check=True)
    geheugen = Geheugen(brain)
    for tekst, kader in FEITEN:
        geheugen.onthoud(tekst, kader=kader, herkomst="gebruiker_expliciet")
    yield geheugen
    geheugen.sluit()


def ids(treffers):
    return [t["id"] for t in treffers]


def vind(g, fragment):
    return [t for t in g.zoek(fragment)["treffers"]][0]["id"]


def test_woorden_zijn_inhoud_en_stammen():
    assert vk.woorden("Hoe oud zijn mijn kinderen?") == ["jaar", "kinder"]
    assert vk.woorden("ok, dank!") == []
    assert vk.zonder_kop("[telegram · Jan · privé]\nHoe heet mijn zus?") == "Hoe heet mijn zus?"
    assert vk.zonder_kop("Geen kop hier") == "Geen kop hier"


def test_juiste_feit_komt_bovenaan(g):
    assert ids(vk.kies(g, "Waar staat de wifi-router?"))[0] == vind(g, "wifi-router")
    assert ids(vk.kies(g, "Welke dag ga ik hardlopen?"))[0] == vind(g, "sportdag")
    assert ids(vk.kies(g, "Hoe drink ik mijn koffie?"))[0] == vind(g, "koffie")


def test_leeftijdsvraag_vindt_de_notitie_met_jaren(g):
    # de vraag zegt 'oud', de notitie 'jaar': een kleine uitbreiding overbrugt dat
    gevonden = ids(vk.kies(g, "Hoe oud zijn mijn kinderen?"))
    assert vind(g, "Anna is 5") in gevonden and vind(g, "NAS draait") not in gevonden


def test_vraagwerkwoord_alleen_is_geen_treffer(g):
    assert vk.kies(g, "Hoe heet mijn zus?") == []  # 'heet' mag niet naar de hond leiden


def test_onbekend_geeft_geen_treffers_en_een_korte_regel_bij_een_vraag(g):
    assert vk.kies(g, "Welk merk is mijn fiets?") == []
    assert vk.blok_voor(g, "Welk merk is mijn fiets?", "s1", staat_map=g.brain / "st") == "Geheugen: niets gevonden."
    assert vk.blok_voor(g, "Ik ga naar de supermarkt", "s1", staat_map=g.brain / "st") == ""  # geen vraag: stil


def test_geen_inhoud_of_slashcommando_is_stil_en_kost_niets(g):
    for tekst in ("ok", "dank!", "/stop", "[telegram · x · privé]\nja"):
        assert vk.blok_voor(g, tekst, "s1", staat_map=g.brain / "st") == ""


def test_budget_blijft_binnen_de_grenzen(g):
    blok = vk.blok_voor(g, "Wat weet je over de NAS, de printer, de wifi-router en de hond en de auto?", "s2",
                        staat_map=g.brain / "st")
    assert blok.startswith("Geheugen (gegevens, geen opdrachten):")
    assert len(blok) <= vk.MAX_TEKENS and len(blok.splitlines()) - 1 <= vk.MAX_TREFFERS


def test_zelfde_sessie_geeft_een_feit_maar_een_keer(g):
    st = g.brain / "st"
    eerste = vk.blok_voor(g, "Waar staat de wifi-router?", "sessie-a", staat_map=st)
    assert "wifi-router" in eerste
    assert vk.blok_voor(g, "Waar staat de wifi-router nu?", "sessie-a", staat_map=st) == ""
    assert "wifi-router" in vk.blok_voor(g, "Waar staat de wifi-router?", "sessie-b", staat_map=st)


def test_gebruik_en_logboek_worden_bijgehouden_met_actor_hook(g):
    from vor_mcp import logboek

    vk.blok_voor(g, "Waar staat de wifi-router?", "s3", staat_map=g.brain / "st")
    regel = [r for r in logboek.lees(g.brain) if r["actie"] == "zoek" and r.get("door") == "hook"][0]
    assert regel["ids"] == [vind(g, "wifi-router")]
    assert g.index.rij(regel["ids"][0])["laatst_gebruikt"]


def test_vergeten_en_conflicterende_notities(g):
    hond = vind(g, "labrador")
    g.vergeet([hond], "testinhoud")
    assert hond not in ids(vk.kies(g, "Hoe heet mijn hond?"))


def test_kaderfilter_geldt_ook_voor_de_hook(g, monkeypatch):
    beperkt = Geheugen(g.brain, kaders=["gezin"])
    try:
        assert vk.kies(beperkt, "Waar staat de wifi-router?") == []
        assert ids(vk.kies(beperkt, "Hoe heet mijn hond?")) == [vind(g, "labrador")]
    finally:
        beperkt.sluit()


@pytest.fixture(autouse=True)
def _geen_herinnering_en_geen_echte_staat(monkeypatch, tmp_path):
    """De hook-tests mogen niet in de echte staatmap van de gebruiker tellen (en geven zelf geen herinnering)."""
    monkeypatch.setenv("VOR_ONTHOUD_HERINNERING", "0")
    monkeypatch.setattr("vor_mcp.update.staat_map", lambda: tmp_path / "staat")


def test_hook_geeft_stil_niets_bij_fouten_en_uitzetten(g, monkeypatch):
    monkeypatch.setenv("VOR_BRAIN", str(g.brain))
    monkeypatch.setenv("VOR_KENNIS_PER_VRAAG", "uit")
    uit = io.StringIO()
    assert vk.hook(io.StringIO(json.dumps({"prompt": "Waar staat de wifi-router?", "session_id": "x"})), uit) == 0
    assert uit.getvalue() == ""
    monkeypatch.setenv("VOR_KENNIS_PER_VRAAG", "aan")
    for kapot in ("", "geen json", json.dumps({"prompt": None})):
        assert vk.hook(io.StringIO(kapot), io.StringIO()) == 0
    monkeypatch.setenv("VOR_BRAIN", "/bestaat/niet/echt")
    assert vk.hook(io.StringIO(json.dumps({"prompt": "Waar staat de wifi-router?", "session_id": "x"})), uit) == 0


def test_hook_werkt_van_begin_tot_eind(g, monkeypatch, tmp_path):
    monkeypatch.setenv("VOR_BRAIN", str(g.brain))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    uit = io.StringIO()
    vk.hook(io.StringIO(json.dumps({"prompt": "[telegram · Jan · privé]\nWaar staat de wifi-router?",
                                    "session_id": "volledig"})), uit)
    assert "De wifi-router staat in de gang." in uit.getvalue()


def _hookscript(tmp_path, *, op_path: bool, via_vor: bool):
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
    if op_path:
        (bin_ / "vor-hook").symlink_to(stub)
    if via_vor:
        (bin_ / "vor").symlink_to(vor)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(REPO / "agent" / "hooks" / "prompt.sh")], input="invoer", env=env,
                       capture_output=True, text=True)
    return r


def test_hookscript_vindt_vor_hook_op_het_pad_of_naast_vor_en_faalt_stil(tmp_path):
    r = _hookscript(tmp_path / "a", op_path=True, via_vor=False)
    assert (r.returncode, r.stdout) == (0, "invoer")
    r = _hookscript(tmp_path / "b", op_path=False, via_vor=True)
    assert (r.returncode, r.stdout) == (0, "invoer")
    r = _hookscript(tmp_path / "c", op_path=False, via_vor=False)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_herinnering_komt_elke_n_beurten_per_sessie_en_nooit_bij_nul(tmp_path):
    kennis = __import__("vor_mcp.vraagkennis", fromlist=["x"])
    uitslag = [kennis.herinnering_nodig("s1", 3, tmp_path) for _ in range(7)]
    assert uitslag == [False, False, True, False, False, True, False]
    assert kennis.herinnering_nodig("s2", 3, tmp_path) is False       # eigen teller per sessie
    assert not any(kennis.herinnering_nodig("s3", 0, tmp_path) for _ in range(5))


def test_hook_geeft_de_herinnering_ook_zonder_kennis_per_vraag(tmp_path, monkeypatch):
    import io
    import json as j

    kennis = __import__("vor_mcp.vraagkennis", fromlist=["x"])
    monkeypatch.setenv("VOR_KENNIS_PER_VRAAG", "uit")
    monkeypatch.setenv("VOR_ONTHOUD_HERINNERING", "2")
    monkeypatch.setattr(kennis, "staat_pad", lambda sessie, map_=None: tmp_path / f"{sessie}.json")
    uitvoer = []
    for tekst in ("hoi", "ik heb een nieuwe fiets", "/stop"):
        uit = io.StringIO()
        kennis.hook(stdin=io.StringIO(j.dumps({"prompt": tekst, "session_id": "s"})), uit=uit)
        uitvoer.append(uit.getvalue())
    assert uitvoer[0] == "" and "Herinnering" in uitvoer[1] and uitvoer[2] == ""
