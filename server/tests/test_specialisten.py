"""Specialisten op voorstel: vaste toollijst, alleen de eigenaar activeert, niets wordt verwijderd."""

from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import specialisten as sp
from vor_mcp.specialisten import SpecialistFout

TEKST = "Je zoekt grondig uit welke fiets bij iemand past. Je vergelijkt drie opties en noemt de nadelen eerlijk. " * 2


@pytest.fixture
def inst(tmp_path):
    return {"autonomie": "proef", "paden": {"staat": str(tmp_path / "staat"), "runtime": str(tmp_path / "rt")}}


def voorstel(inst, naam="fietsadviseur", **kw):
    arg = dict(beschrijving="Adviseert over fietsen en onderdelen", tekst=TEKST, tools=["mcp__vor__search", "WebSearch"])
    arg.update(kw)
    return sp.voorstel(inst, naam, **arg)


def test_voorstel_is_niet_actief_en_noemt_het_risico(inst, tmp_path):
    r = voorstel(inst)
    assert r["risico"] == ["WebSearch"] and r["model"] == "haiku"
    assert sp.lijst(inst) == ["fietsadviseur"] and not (tmp_path / "rt/.claude/agents/fietsadviseur.md").exists()


def test_alleen_goedkeuring_maakt_hem_actief_en_archiveren_laat_niets_verdwijnen(inst, tmp_path):
    voorstel(inst)
    sp.goedkeur(inst, "fietsadviseur")
    doel = tmp_path / "rt/.claude/agents/fietsadviseur.md"
    assert "name: fietsadviseur" in doel.read_text() and sp.lijst(inst) == [] and sp.lijst(inst, "actief") == ["fietsadviseur"]
    with pytest.raises(SpecialistFout, match="bestaat al"):
        voorstel(inst)
    sp.archiveer(inst, "fietsadviseur")
    assert not doel.exists() and sp.lijst(inst, "archief") == ["fietsadviseur"]


@pytest.mark.parametrize("wijziging, woord", [
    ({"tools": ["Bash"]}, "niet toegestaan"), ({"tools": ["Edit", "mcp__vor__remember"]}, "niet toegestaan"),
    ({"tools": []}, "minstens"), ({"model": "opus"}, "model"), ({"tekst": "kort"}, "instructies"),
    ({"tekst": TEKST + " password: hunter2hunter2"}, "geheim"), ({"beschrijving": "x"}, "beschrijving"),
])
def test_wat_niet_mag_wordt_geweigerd(inst, wijziging, woord):
    with pytest.raises(SpecialistFout, match=woord):
        voorstel(inst, **wijziging)
    assert sp.lijst(inst) == []


def test_grenzen_autonomie_uit_en_vijf_voorstellen(inst):
    inst["autonomie"] = "uit"
    with pytest.raises(SpecialistFout, match="autonomie"):
        voorstel(inst)
    inst["autonomie"] = "proef"
    for i in range(5):
        voorstel(inst, f"agent-nummer-{i}")
    with pytest.raises(SpecialistFout, match="al 5"):
        voorstel(inst, "te-veel")


def test_een_voorstel_verloopt_na_14_dagen_naar_het_archief(inst):
    voorstel(inst)
    assert sp.verval(inst, datetime.now(timezone.utc) + timedelta(days=15)) == ["fietsadviseur"]
    assert sp.lijst(inst) == [] and sp.lijst(inst, "archief") == ["fietsadviseur"]
