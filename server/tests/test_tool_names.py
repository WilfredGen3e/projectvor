"""Every tool name mentioned anywhere really exists (ADR 0012), and the tools are English."""

import re
from pathlib import Path

from vor_mcp import server

REPO = Path(__file__).resolve().parents[2]
FORMER_ON_PURPOSE = {"test_skills.py", "test_tool_names.py", "legacy.py"}  # tests that check the translation of old names


def test_all_named_tools_exist():
    seen = set()
    for dir_ in ("agent", "server/vor_mcp", "server/tests"):
        for path in (REPO / dir_).rglob("*"):
            if path.name in FORMER_ON_PURPOSE:
                continue
            if path.is_file() and path.suffix in {".py", ".md", ".json", ".yaml", ".template", ".sh"}:
                seen |= set(re.findall(r"mcp__vor__([a-z_]+)", path.read_text(encoding="utf-8", errors="ignore")))
    assert seen, "no tool references found"
    assert seen <= set(server.TOOLS), sorted(seen - set(server.TOOLS))


def test_tool_names_are_english():
    from vor_mcp import legacy

    for old, new in legacy.TOOL_NAMES.items():
        assert old not in server.TOOLS and new in server.TOOLS


def test_work_rules_name_only_existing_tools():
    text = (REPO / "agent" / "CLAUDE.md.template").read_text(encoding="utf-8")
    mentioned = set(re.findall(r"`(remember|search|read|confirm|relate|resolve_conflict|journal|search_conversations|"
                             r"search_skills|schedule_task|forget)`", text))
    assert mentioned and mentioned <= set(server.TOOLS)
    assert not re.search(r"`(onthoud|zoek|lees|bevestig|relateer|los_conflict|dagboek|zoek_gesprek|zoek_skill|plan_taak)`", text)


def test_every_console_script_points_at_something_that_exists():
    """A renamed module must not leave a command that crashes (a hook would fail silently)."""
    import importlib
    import tomllib
    from pathlib import Path

    scripts = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())["project"]["scripts"]
    for name, target in scripts.items():
        module, _, attr = target.partition(":")
        assert hasattr(importlib.import_module(module), attr), f"{name} -> {target}"
