"""Specialists on proposal: fixed tool list, only the owner activates, nothing is deleted."""

from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import specialists as sp
from vor_mcp.specialists import SpecialistError

TEXT = "You thoroughly find out which bike suits someone. You compare three options and name the drawbacks honestly. " * 2


@pytest.fixture
def inst(tmp_path):
    return {"autonomy": "trial", "paths": {"state": str(tmp_path / "state"), "runtime": str(tmp_path / "rt")}}


def proposal(inst, name="bike-advisor", **kw):
    arg = dict(description="Advises on bikes and parts", text=TEXT, tools=["mcp__vor__search", "WebSearch"])
    arg.update(kw)
    return sp.proposal(inst, name, **arg)


def test_proposal_is_not_active_and_names_the_risk(inst, tmp_path):
    r = proposal(inst)
    assert r["risk"] == ["WebSearch"] and r["model"] == "haiku"
    assert sp.items(inst) == ["bike-advisor"] and not (tmp_path / "rt/.claude/agents/bike-advisor.md").exists()


def test_only_approval_makes_hem_active_and_archiving_lets_nothing_vanish(inst, tmp_path):
    proposal(inst)
    sp.approve(inst, "bike-advisor")
    target = tmp_path / "rt/.claude/agents/bike-advisor.md"
    assert "name: bike-advisor" in target.read_text() and sp.items(inst) == [] and sp.items(inst, "active") == ["bike-advisor"]
    with pytest.raises(SpecialistError, match="already exists"):
        proposal(inst)
    sp.archive(inst, "bike-advisor")
    assert not target.exists() and sp.items(inst, "archive") == ["bike-advisor"]


@pytest.mark.parametrize("change, word", [
    ({"tools": ["Bash"]}, "not allowed"), ({"tools": ["Edit", "mcp__vor__remember"]}, "not allowed"),
    ({"tools": []}, "at least one"), ({"model": "opus"}, "model"), ({"text": "short"}, "instructions"),
    ({"text": TEXT + " password: hunter2hunter2"}, "secret"), ({"description": "x"}, "description"),
])
def test_what_not_may_becomes_refused(inst, change, word):
    with pytest.raises(SpecialistError, match=word):
        proposal(inst, **change)
    assert sp.items(inst) == []


def test_limits_autonomy_out_and_five_proposals(inst):
    inst["autonomy"] = "off"
    with pytest.raises(SpecialistError, match="autonomy"):
        proposal(inst)
    inst["autonomy"] = "trial"
    for i in range(5):
        proposal(inst, f"agent-number-{i}")
    with pytest.raises(SpecialistError, match="already 5"):
        proposal(inst, "too-many")


def test_a_proposal_expires_after_14_days_to_the_archive(inst):
    proposal(inst)
    assert sp.decay(inst, datetime.now(timezone.utc) + timedelta(days=15)) == ["bike-advisor"]
    assert sp.items(inst) == [] and sp.items(inst, "archive") == ["bike-advisor"]
