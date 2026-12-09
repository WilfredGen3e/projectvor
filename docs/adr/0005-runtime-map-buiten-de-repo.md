# ADR 0005 — Vör draait vanuit een gegenereerde werkmap buiten de repo

- **Status:** aangenomen
- **Datum:** 2026-12-09

## Context

Claude Code laadt de `CLAUDE.md`, `.claude/settings.json` en `.mcp.json` van de map waarin het start. In de
root van deze repo staat een `CLAUDE.md` met instructies voor wie aan Vör bouwt. Startte Vör in de repo,
dan kreeg hij die ontwikkelinstructies mee en kon hij bovendien zijn eigen sjablonen en code bewerken.

## Besluit

`vor apply` maakt uit `vor.yaml` en de sjablonen in `agent/` een aparte werkmap (standaard
`/home/vor/runtime`) met `CLAUDE.md`, `SOUL.md`, `.mcp.json`, `.claude/settings.json`, `.claude/agents/`,
`.claude/hooks/` en `workspace/`. De systemd-units starten Claude Code in die map. `vor apply` weigert een
werkmap binnen de repo of binnen de brain.

## Gevolgen

- Vör ziet alleen zijn eigen werkregels; wijzigingen aan sjablonen lopen via een PR en `vor apply`.
- Gegenereerde bestanden zijn gemarkeerd en worden bij elke `apply` overschreven; met de hand bewerken heeft
  geen zin. `vor check` meldt als de werkmap achterloopt op `vor.yaml`.
- Bij de eerste start in de werkmap vraagt Claude Code eenmalig om de map te vertrouwen en de MCP-server
  `vor` goed te keuren.
