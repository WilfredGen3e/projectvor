# Vör

Zelflerende persoonlijke assistent en second brain. Vör draait als Claude Code op het eigen
Claude-abonnement in een lichte LXC op het Proxmox-cluster, met een eigen geheugenserver (`vor-mcp`).

> Vör is in de Noorse mythologie de godin van wijsheid: wijs en onderzoekend, niets blijft voor haar verborgen.

## Status

Geraamte (fase 0). Nog niets werkt end-to-end; de tools van `vor-mcp` zijn stubs.

## Mappen

| Map | Inhoud |
| --- | --- |
| `docs/` | PRD, geheugenspecificatie, architectuurbeslissingen (ADR) |
| `server/` | `vor-mcp`: geheugenserver (Python + MCP SDK 2.x) en de `vor`-commandoregeltool |
| `agent/` | `CLAUDE.md`-sjabloon, `settings.json`, persona's, hooks, skills |
| `beheer/` | Generator voor de statische beheerpagina en de nachtelijke export |
| `deploy/` | LXC-script, systemd-units, nginx-configuratie |
| `scripts/` | Hulpscripts, zoals `vor-melding` (Telegram uitgaand) |
| `brain-template/` | Lege structuur voor `/srv/vor-brain` (de kennis zelf staat nooit in deze repo) |

## Belangrijke afspraken

- De kennis (`vor-brain`) blijft op de LXC; alleen code staat op GitHub.
- Alleen `vor-mcp` schrijft in `vor-brain`, met een schrijfslot.
- Zekerheid, ID's en datums worden door code berekend, nooit door het model.
- Wijzigingen via pull requests; Vör mag voorstellen, de gebruiker merget.

## Snel testen (op de Mac of in de LXC)

```bash
cd server
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Koppelen aan Claude Code (stdio, fase 1):

```bash
claude mcp add vor -- /pad/naar/vor/server/.venv/bin/vor-mcp
```
