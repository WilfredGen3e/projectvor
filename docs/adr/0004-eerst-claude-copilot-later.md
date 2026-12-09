# ADR 0004 — Eerst Claude, Microsoft 365 Copilot later

- **Status:** aangenomen
- **Datum:** 2026-12-09

## Context

Vör moet ooit ook vanuit Microsoft 365 Copilot bruikbaar zijn, zonder extra agentkosten. Copilot draait in
de tenant van de werkgever; dat raakt privacy en beleid.

## Besluit

- Fasen 0–4 richten zich alleen op Claude (Claude Code, Telegram, Claude-apps).
- Vör begint met de onderwerpsgebieden gezin en familie; homelab en techniek; huis, sport en hobby.
  Werk komt pas erbij in de Copilot-fase.
- Copilot (fase 5) start met de lichte route: een nachtelijke export van alleen werkkennis naar een
  OneDrive-map, gebruikt als kennisbron door een agent met een systeemprompt. Alleen lezen.
- Een MCP-koppeling met OAuth (Entra ID) volgt alleen als schrijven vanuit Copilot nodig blijkt.

## Gevolgen

- Vóór fase 5: akkoord van de werkgever of een eigen tenant; nooit klantgegevens in `vor-brain`.
