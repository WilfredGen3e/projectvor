"""Koppelen van chats aan profielen met akkoord van de eigenaar (ADR 0007)."""

import json
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from vor_mcp import check as check_mod
from vor_mcp import cli, instellingen
from vor_mcp.koppelen import KoppelFout, Koppelingen


class Klok:
    def __init__(self):
        self.t = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def plus(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def klok():
    return Klok()


@pytest.fixture
def k(tmp_path, klok):
    return Koppelingen(tmp_path / "staat", ["gezin", "haar"], nu=klok)


def test_zonder_venster_krijgt_een_onbekende_chat_niets(k):
    assert k.aanmelding("telegram", 555, "iemand") == {"status": "onbekend"}
    assert k.profiel_van("telegram", 555) is None
    assert k.overzicht()["wachtend"] is None


def test_volledige_koppelflow_met_akkoord(k):
    k.open_venster("gezin")
    a = k.aanmelding("telegram", -1001234, "groep Thuis")
    assert a["status"] == "wacht" and a["nieuw"] and len(a["code"]) == 6 and a["profiel"] == "gezin"
    assert k.profiel_van("telegram", -1001234) is None  # nog niet gekoppeld: wacht op akkoord
    # Dezelfde chat nogmaals: dezelfde code, geen nieuwe.
    b = k.aanmelding("telegram", -1001234, "groep Thuis")
    assert b["code"] == a["code"] and b["nieuw"] is False
    # Een tweede chat tijdens het wachten wordt genegeerd.
    assert k.aanmelding("telegram", 777, "indringer") == {"status": "onbekend"}
    with pytest.raises(KoppelFout, match="klopt niet"):
        k.akkoord("AAAAAA")
    assert k.profiel_van("telegram", -1001234) is None
    r = k.akkoord(a["code"].lower())  # hoofdletters maken niet uit
    assert r["profiel"] == "gezin" and r["sleutel"] == "telegram:-1001234"
    assert k.profiel_van("telegram", -1001234) == "gezin"
    o = k.overzicht()
    assert o["venster"] is None and o["wachtend"] is None
    assert k.aanmelding("telegram", 777, "indringer") == {"status": "onbekend"}  # venster is dicht
    assert k.aanmelding("telegram", -1001234, "groep")["status"] == "gekoppeld"


def test_afwijzen_sluit_het_venster(k):
    k.open_venster("gezin")
    code = k.aanmelding("telegram", 5, "x")["code"]
    assert k.afwijzen()["sleutel"] == "telegram:5"
    assert k.profiel_van("telegram", 5) is None
    with pytest.raises(KoppelFout, match="wacht geen chat"):
        k.akkoord(code)
    assert k.aanmelding("telegram", 5, "x") == {"status": "onbekend"}


def test_venster_verloopt_na_tien_minuten(k, klok):
    k.open_venster("gezin")
    code = k.aanmelding("telegram", 5, "x")["code"]
    klok.plus(minutes=11)
    assert k.aanmelding("telegram", 6, "y") == {"status": "onbekend"}
    with pytest.raises(KoppelFout, match="wacht geen chat"):
        k.akkoord(code)
    assert k.overzicht()["venster"] is None


def test_alleen_bestaande_andere_profielen_hebben_een_venster(k):
    with pytest.raises(KoppelFout, match="bestaat niet"):
        k.open_venster("onbekend")
    with pytest.raises(KoppelFout, match="koppel-direct"):
        k.open_venster("ik")


def test_ongeldige_chat_wordt_geweigerd(k):
    for slecht in ("telegram;rm -rf", "", "Telegram", "x" * 80):
        with pytest.raises(KoppelFout):
            k.koppel_direct("gezin", slecht, "1")
    with pytest.raises(KoppelFout):
        k.koppel_direct("gezin", "telegram", "1 2")


def test_bestand_is_prive_en_beschadiging_wordt_gemeld(k):
    k.koppel_direct("ik", "telegram", 1)
    assert stat.S_IMODE(k.pad.stat().st_mode) == 0o600
    k.pad.write_text("{kapot")
    with pytest.raises(KoppelFout, match="beschadigd"):
        k.profiel_van("telegram", 1)


def test_eigenaar_wordt_eenmalig_gekoppeld(k):
    assert k.zorg_eigenaar("telegram", 42) is True
    assert k.zorg_eigenaar("telegram", 99) is False  # `ik` heeft al een chat: geen tweede stilletjes
    assert k.profiel_van("telegram", 42) == "ik" and k.profiel_van("telegram", 99) is None
    assert k.chats_van("ik") == ["telegram:42"]


def test_loskoppelen_en_de_laatste_eigen_chat_blijft(k):
    k.koppel_direct("ik", "telegram", 1)
    k.koppel_direct("gezin", "telegram", 2)
    k.koppel_direct("gezin", "telegram", 3)
    with pytest.raises(KoppelFout, match="buitensluiten"):
        k.loskoppelen("ik")
    with pytest.raises(KoppelFout, match="buitensluiten"):
        k.loskoppelen("telegram:1")
    assert sorted(k.loskoppelen("gezin")) == ["telegram:2", "telegram:3"]
    k.koppel_direct("ik", "telegram", 9)
    assert k.loskoppelen("telegram:1") == ["telegram:1"]
    with pytest.raises(KoppelFout, match="niets gevonden"):
        k.loskoppelen("telegram:404")


def test_chat_van_verwijderd_profiel_heeft_geen_toegang(tmp_path, klok):
    k = Koppelingen(tmp_path / "s", ["gezin"], nu=klok)
    k.koppel_direct("gezin", "telegram", 2)
    zonder = Koppelingen(tmp_path / "s", [], nu=klok)  # profiel staat niet meer in vor.yaml
    assert zonder.profiel_van("telegram", 2) is None


# ---------------------------------------------------------------- opdrachtregel en check


@pytest.fixture
def config(tmp_path):
    inst = instellingen.aanvullen({
        "naam": "Alex", "profielen": {"gezin": {"naam": "Gezin", "kaders": ["gezin"]}},
        "paden": {"brain": str(tmp_path / "brain"), "runtime": str(tmp_path / "rt"), "env": str(tmp_path / "env"),
                  "profielen": str(tmp_path / "pf"), "staat": str(tmp_path / "staat")},
    })
    pad = tmp_path / "vor.yaml"
    instellingen.opslaan(inst, pad)
    return pad


def test_cli_koppelflow(config, tmp_path, capsys):
    basis = ["--config", str(config)]
    assert cli.main([*basis, "profiel", "koppel-direct", "ik", "telegram:1", "--label", "ik"]) == 0
    assert cli.main([*basis, "profiel", "koppel", "gezin"]) == 0
    k = Koppelingen(tmp_path / "staat", ["gezin"])
    code = k.aanmelding("telegram", -100, "groep Thuis")["code"]
    capsys.readouterr()
    assert cli.main([*basis, "profiel", "koppelingen"]) == 0
    uit = capsys.readouterr().out
    assert f"code {code}" in uit and "ik: telegram:1" in uit
    assert cli.main([*basis, "profiel", "akkoord", "FOUT00"]) == 2
    assert cli.main([*basis, "profiel", "akkoord", code]) == 0
    assert k.profiel_van("telegram", -100) == "gezin"
    assert cli.main([*basis, "profiel", "loskoppel", "gezin"]) == 0
    assert cli.main([*basis, "profiel", "koppel", "bestaat-niet"]) == 2


def test_check_toont_koppelingen_en_wachtende_chat(config, tmp_path):
    inst = instellingen.laad(config)
    inst["proactief"]["telegram"] = True
    zonder = {c.naam + c.status: c for c in check_mod._koppel_controles(inst)}
    assert any("koppel-direct" in c.oplossing for c in zonder.values())
    k = Koppelingen(tmp_path / "staat", ["gezin"])
    k.koppel_direct("ik", "telegram", 1)
    k.open_venster("gezin")
    code = k.aanmelding("telegram", 2, "x")["code"]
    lijst = check_mod._koppel_controles(inst)
    assert any(c.naam == "koppelingen" and c.status == check_mod.OK for c in lijst)
    assert any(c.naam == "koppelen" and code in c.oplossing for c in lijst)


def test_check_maakt_geen_mappen_aan(config, tmp_path):
    inst = instellingen.laad(config)
    check_mod._koppel_controles(inst)
    assert not (tmp_path / "staat").exists()
