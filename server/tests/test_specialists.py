"""Specialisten op voorstel: vaste toollijst, alleen de eigenaar activeert, niets wordt verwijderd."""

from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import specialists as sp
from vor_mcp.specialists import SpecialistError

TEXT = "Je zoekt grondig uit welke fiets bij iemand past. Je vergelijkt drie opties en noemt de nadelen eerlijk. " * 2


@pytest.fixture
def inst(tmp_path):
    return {"autonomy": "trial", "paths": {"state": str(tmp_path / "state"), "runtime": str(tmp_path / "rt")}}


def proposal(inst, name="bike_advisor", **kw):
    arg = dict(description="Adviseert over fietsen en onderdelen", text=TEXT, tools=["mcp__vor__search", "WebSearch"])
    arg.update(kw)
    return sp.proposal(inst, name, **arg)


def test_proposal_is_not_active_en_noemt_het_risk(inst, tmp_path):
    r = proposal(inst)
    assert r["risk"] == ["WebSearch"] and r["model"] == "haiku"
    assert sp.items(inst) == ["bike_advisor"] and not (tmp_path / "rt/.claude/agents/fietsadviseur.md").exists()


def test_alleen_goedkeuring_makes_hem_active_en_archiveren_laat_nothing_verdwijnen(inst, tmp_path):
    proposal(inst)
    sp.approve(inst, "bike_advisor")
    target = tmp_path / "rt/.claude/agents/fietsadviseur.md"
    assert "name: fietsadviseur" in target.read_text() and sp.items(inst) == [] and sp.items(inst, "active") == ["bike_advisor"]
    with pytest.raises(SpecialistError, match="bestaat al"):
        proposal(inst)
    sp.archive(inst, "bike_advisor")
    assert not target.exists() and sp.items(inst, "archive") == ["bike_advisor"]


@pytest.mark.parametrize("change, word", [
    ({"tools": ["Bash"]}, "niet toegestaan"), ({"tools": ["Edit", "mcp__vor__remember"]}, "niet toegestaan"),
    ({"tools": []}, "minstens"), ({"model": "opus"}, "model"), ({"text": "short"}, "instructies"),
    ({"text": TEXT + " password: hunter2hunter2"}, "secret"), ({"description": "x"}, "description"),
])
def test_what_not_may_becomes_refused(inst, change, word):
    with pytest.raises(SpecialistError, match=word):
        proposal(inst, **change)
    assert sp.items(inst) == []


def test_grenzen_autonomy_out_en_vijf_voorstellen(inst):
    inst["autonomy"] = "out"
    with pytest.raises(SpecialistError, match="autonomy"):
        proposal(inst)
    inst["autonomy"] = "trial"
    for i in range(5):
        proposal(inst, f"agent-nummer-{i}")
    with pytest.raises(SpecialistError, match="al 5"):
        proposal(inst, "too-veel")


def test_een_proposal_verloopt_after_14_days_to_het_archive(inst):
    proposal(inst)
    assert sp.decay(inst, datetime.now(timezone.utc) + timedelta(days=15)) == ["bike_advisor"]
    assert sp.items(inst) == [] and sp.items(inst, "archive") == ["bike_advisor"]
