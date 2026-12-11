"""Elke toolnaam die ergens wordt genoemd bestaat echt (ADR 0012), en de tools zijn Engels."""

import re
from pathlib import Path

from vor_mcp import server

REPO = Path(__file__).resolve().parents[2]
OUDE_BEWUST = {"test_skills.py", "test_toolnamen.py"}  # testen die de vertaling van oude namen controleren


def test_alle_genoemde_tools_bestaan():
    gezien = set()
    for map_ in ("agent", "server/vor_mcp", "server/tests"):
        for pad in (REPO / map_).rglob("*"):
            if pad.name in OUDE_BEWUST:
                continue
            if pad.is_file() and pad.suffix in {".py", ".md", ".json", ".yaml", ".template", ".sh"}:
                gezien |= set(re.findall(r"mcp__vor__([a-z_]+)", pad.read_text(encoding="utf-8", errors="ignore")))
    assert gezien, "geen toolverwijzingen gevonden"
    assert gezien <= set(server.TOOLS), sorted(gezien - set(server.TOOLS))


def test_toolnamen_zijn_engels():
    for oud in ("onthoud", "zoek", "lees", "dagboek", "plan_taak"):
        assert oud not in server.TOOLS


def test_werkregels_noemen_alleen_bestaande_tools():
    tekst = (REPO / "agent" / "CLAUDE.md.template").read_text(encoding="utf-8")
    genoemd = set(re.findall(r"`(remember|search|read|confirm|relate|resolve_conflict|journal|search_conversations|"
                             r"search_skills|schedule_task|forget)`", tekst))
    assert genoemd and genoemd <= set(server.TOOLS)
    assert not re.search(r"`(onthoud|zoek|lees|bevestig|relateer|los_conflict|dagboek|zoek_gesprek|zoek_skill|plan_taak)`", tekst)
