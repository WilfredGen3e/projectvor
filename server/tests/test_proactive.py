"""Briefing and evening question: only report when there is something, and the answer to the evening question gets context."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from vor_mcp import proactive, skills

NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)


class Memory:
    def __init__(self, conflicts=0):
        self.n = conflicts

    def conflicts(self, all_scopes=False):
        return {"count": self.n}


@pytest.fixture
def inst(tmp_path):
    (tmp_path / "state").mkdir()
    return {"autonomy": "trial", "paths": {"state": str(tmp_path / "state"), "runtime": str(tmp_path / "runtime")},
            "budget": {"learning_per_week": 5}}


def test_briefing_without_news_sends_nothing(inst, monkeypatch):
    monkeypatch.setattr("vor_mcp.maintenance.inbox_items", lambda g: [])
    sent = []
    ok = proactive.briefing(inst, Memory(), send=lambda t, s: sent.append(t) or True, now=NOW, out=lambda m: None)
    assert ok is False and sent == []


def test_briefing_names_conflicts_inbox_and_skills(inst, monkeypatch):
    monkeypatch.setattr("vor_mcp.maintenance.inbox_items", lambda g: [1, 2])
    skills.create(inst, "agreements", "Use for questions about fixed appointments",
                "When asked about a fixed appointment: first search by name, then by day. Mention the certainty.",
                ["L-000001"], ["mcp__vor__search"], now=NOW)
    sent = []
    proactive.briefing(inst, Memory(1), send=lambda t, s: sent.append(t) or True, now=NOW, out=lambda m: None)
    text = sent[0]
    assert text.startswith("Good morning.") and "1 conflict is waiting" in text and "2 messages in the inbox" in text
    assert "Skills on trial: agreements" in text


def test_evening_question_becomes_remember_and_gives_once_context(inst):
    state = inst["paths"]["state"]
    assert proactive.evening_question(inst, send=lambda t, s: True, now=NOW, out=lambda m: None) is True
    line = proactive.context_for_answer(state, NOW + timedelta(minutes=30))
    assert "evening question" in line and "journal" in line
    assert proactive.context_for_answer(state, NOW + timedelta(minutes=31)) == ""   # eenmalig


def test_too_lets_answer_gets_no_context_and_not_sent_lets_no_spoor(inst):
    state = inst["paths"]["state"]
    proactive.evening_question(inst, send=lambda t, s: True, now=NOW, out=lambda m: None)
    assert proactive.context_for_answer(state, NOW + timedelta(hours=5)) == ""
    assert proactive.evening_question(inst, send=lambda t, s: False, now=NOW, out=lambda m: None) is False
    assert proactive.context_for_answer(state, NOW) == ""
