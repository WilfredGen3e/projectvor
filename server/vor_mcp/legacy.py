"""Dutch names from before the English data format (ADR 0013).

This module deliberately holds the old Dutch words. Everything else in Vör is English. It is used by
`migration_v2` (conversion of `vor.yaml`, the brain and the state files) and by `skills.tool_name`
(skills written by an older Vör or from stale memory may still name an old MCP tool).
"""

from __future__ import annotations

TOOL_NAMES = {
    "onthoud": "remember", "zoek": "search", "lees": "read", "bevestig": "confirm", "relateer": "relate",
    "conflicten": "conflicts", "los_conflict": "resolve_conflict", "vergeet": "forget", "dagboek": "journal",
    "zoek_gesprek": "search_conversations", "zoek_skill": "search_skills", "plan_taak": "schedule_task",
}
