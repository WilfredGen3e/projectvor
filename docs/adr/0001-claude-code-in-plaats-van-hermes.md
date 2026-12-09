# ADR 0001 — Claude Code in plaats van Hermes Agent

- **Status:** aangenomen
- **Datum:** 2026-12-08

## Context

De gebruiker wil een zelflerende assistent zonder extra kosten bovenop zijn Claude-abonnement. Hermes Agent
(Nous Research) heeft een ingebouwde leerlus, maar werkt alleen met een API-key. Het abonnement is alleen
bruikbaar binnen de eigen tools van Anthropic, waaronder Claude Code.

## Besluit

Vör draait op Claude Code (headless en via Channels) op het eigen abonnement. De leerlus wordt zelf
gebouwd met `CLAUDE.md`, skills, hooks en een eigen geheugenserver (`vor-mcp`). Goede ideeën uit Hermes
worden overgenomen: toolsets per taak, persona als bestand, sessie-zoeken, zelf geplande taken en
bundelen via scripts.

## Gevolgen

- Geen API-kosten; verbruik telt mee voor de abonnementslimieten.
- Meer eigen bouwwerk (circa 20 avonden).
- Omdat `vor-mcp` een gewone MCP-server is, kan Hermes er later alsnog op aansluiten.
