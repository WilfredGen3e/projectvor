# ADR 0012 — English names on the outside

- **Status:** accepted; the "still Dutch" part is superseded by [ADR 0013](0013-english-data-format.md)
- **Date:** 2026-12-11

## Context

Vör was built in Dutch. The owner wants the terms you type or that tools are called to be English, because that is more universal, but
wants Dutch back in conversation when they speak Dutch.

## Decision

- **English:** `vor` commands, actions and flags (`vor chat`, `vor sleep`, `vor skill list`, `--dry-run`) and the MCP tool names
  (`remember`, `search`, `read`, `confirm`, `relate`, `conflicts`, `resolve_conflict`, `forget`, `journal`,
  `search_conversations`, `search_skills`, `schedule_task`).
- **Aliases:** the Dutch CLI names kept working for a while. MCP tools have no alias,
  because a second name puts every tool twice in the model's context; skills that were already stored with old tool names are
  translated when read and synchronised.
- **Conversation language** follows `language` in `vor.yaml` and the user's language.
- **Still Dutch, on purpose (at the time):** parameters of the tools, the note fields and values in the brain,
  the directory names, `vor.yaml` keys and the systemd unit names. ADR 0013 moved those to English too.

## Consequences

- After `vor update` existing sessions must restart to see the new tool names.
