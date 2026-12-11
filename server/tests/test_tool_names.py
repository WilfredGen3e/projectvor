"""Elke toolnaam die ergens wordt genoemd bestaat echt (ADR 0012), en de tools zijn Engels."""

import re
from pathlib import Path

from vor_mcp import server

REPO = Path(__file__).resolve().parents[2]
FORMER_BEWUST = {"test_skills.py", "test_tool-names.py"}  # testen die de vertaling van oude namen controleren


def test_alle_genoemde_tools_bestaan():
    seen = set()
    for dir_ in ("agent", "server/vor_mcp", "server/tests"):
        for path in (REPO / dir_).rglob("*"):
            if path.name in FORMER_BEWUST:
                continue
            if path.is_file() and path.suffix in {".py", ".md", ".json", ".yaml", ".template", ".sh"}:
                seen |= set(re.findall(r"mcp__vor__([a-z_]+)", path.read_text(encoding="utf-8", errors="ignore")))
    assert seen, "geen toolverwijzingen gevonden"
    assert seen <= set(server.TOOLS), sorted(seen - set(server.TOOLS))


def test_tool_names_are_engels():
    for old in ("remember", "search", "read", "journal", "schedule_task"):
        assert old not in server.TOOLS


def test_work_rules_noemen_alleen_bestaande_tools():
    text = (REPO / "agent" / "CLAUDE.md.template").read_text(encoding="utf-8")
    mentioned = set(re.findall(r"`(remember|search|read|confirm|relate|resolve_conflict|journal|search_conversations|"
                             r"search_skills|schedule_task|forget)`", text))
    assert mentioned and mentioned <= set(server.TOOLS)
    assert not re.search(r"`(onthoud|zoek|lees|bevestig|relateer|los_conflict|dagboek|zoek_gesprek|zoek_skill|plan_taak)`", text)
