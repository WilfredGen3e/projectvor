"""De profielkaart: harde grens, geen geheimen, en alleen bijwerken bij genoeg nieuwe kennis."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from vor_mcp import card, learn
from vor_mcp.memory import Memory, new_brain_for_test

REPO = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
TEXT = "Anna woont met zijn gezin, werkt aan een persoonlijke assistent en houdt van hardlopen op dinsdag."


@pytest.fixture
def g(tmp_path):
    new_brain_for_test(tmp_path / "brain", REPO)
    memory = Memory(tmp_path / "brain", scopes=None)
    yield memory
    memory.close()


def test_harde_grenzen(g):
    with pytest.raises(card.CardError, match="te kort"):
        card.write(g.brain, "short")
    with pytest.raises(card.CardError, match="maximum is 1200"):
        card.write(g.brain, "woord " * 300)
    with pytest.raises(card.CardError, match="secret"):
        card.write(g.brain, TEXT + " wachtwoord: hunter2hunter2")
    assert card.read(g.brain) == ("", None)


def test_writing_reading_en_wissen(g):
    card.write(g.brain, TEXT, now=NOW)
    text, time = card.read(g.brain)
    assert text == TEXT and time == NOW
    assert card.clear(g.brain) is True and card.read(g.brain)[0] == "" and card.clear(g.brain) is False


def test_needed_pas_update_enough_new_knowledge(g):
    yes, _ = card.needed(g, NOW)
    n = len([r for r in g.index.all_notes()])
    assert yes is (n >= card.MIN_FIRST)
    card.write(g.brain, TEXT, now=datetime.now(timezone.utc))
    assert card.needed(g)[0] is False                      # niets nieuws sinds nu


def test_card_round_saves_about_without_nieuws_en_boekt_het_learn_budget(g, tmp_path, monkeypatch):
    inst = {"autonomy": "trial", "paths": {"state": str(tmp_path / "state"), "runtime": str(tmp_path / "rt")},
            "budget": {"learning_per_week": 5, "notify_from": 80, "background_stops_at": {"seven_day": 70, "five_hour": 80}}}
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(card, "needed", lambda mem, now=None: (False, "niets nieuws"))
    out = type("U", (), {"write": lambda *a: None, "flush": lambda *a: None})()
    assert learn.card_round(inst, g, cardmaker=lambda: pytest.fail("mag niet draaien"), now=NOW, out=out) == "niet nodig"
    monkeypatch.setattr(card, "needed", lambda mem, now=None: (True, "enough"))
    assert learn.card_round(inst, g, cardmaker=lambda: card.write(g.brain, TEXT), now=NOW, out=out) == "updated"
    assert any("profile_card" in t for t in learn.waiting(inst["paths"]["state"]).values())
    assert (tmp_path / "state" / "learn-budget.jsonl").exists()
    inst["autonomy"] = "out"
    assert "autonomie staat uit" in learn.card_round(inst, g, cardmaker=lambda: pytest.fail("no"), now=NOW, out=out)
