# ADR 0012 — Engelse namen aan de buitenkant, Nederlands in de data

- **Status:** aangenomen
- **Datum:** 2026-12-11

## Context

Vör is in het Nederlands gebouwd. De eigenaar wil de termen die je typt of die tools heten Engels, omdat dat universeler is, maar
wil in gesprek Nederlands terug als hij Nederlands praat.

## Besluit

- **Engels:** `vor`-commando's, acties en vlaggen (`vor chat`, `vor sleep`, `vor skill list`, `--dry-run`) en de MCP-toolnamen
  (`remember`, `search`, `read`, `confirm`, `relate`, `conflicts`, `resolve_conflict`, `forget`, `journal`,
  `search_conversations`, `search_skills`, `schedule_task`).
- **Aliassen:** de Nederlandse CLI-namen blijven werken (en staan achter de nieuwe naam in `--help`). MCP-tools hebben geen alias,
  omdat een tweede naam elke tool dubbel in de context van het model zet; skills die al zijn opgeslagen met oude toolnamen worden
  bij het lezen en synchroniseren vertaald.
- **Gesprekstaal** volgt `taal` in `vor.yaml` en de taal van de gebruiker; de persona's en werkregels blijven Nederlands.
- **Nog Nederlands, bewust:** parameters van de tools (`tekst`, `kader`, `herkomst`), de notitievelden en waarden in de brain,
  de mapnamen, `vor.yaml`-sleutels en de systemd-unitnamen. Dat zijn opgeslagen gegevens of installaties; hernoemen vraagt een
  migratie (F-37) en wordt een eigen stap als de eigenaar dat wil.

## Gevolgen

- Na `vor update` moeten bestaande sessies opnieuw starten om de nieuwe toolnamen te zien.
- Documenten van vóór deze ADR (PRD, specs, oudere ADR's) noemen nog de oude namen.
