# ADR 0004 — Claude first, Microsoft 365 Copilot later

- **Status:** accepted
- **Date:** 2026-12-09

## Context

Vör should one day also be usable from Microsoft 365 Copilot, without extra agent costs. Copilot runs in
the employer's tenant; that touches privacy and policy.

## Decision

- Phases 0–4 focus on Claude only (Claude Code, Telegram, Claude apps).
- Vör starts with the subject areas family; homelab and technology; home, sport and hobby.
  Work only comes in the Copilot phase.
- Copilot (phase 5) starts with the light route: a nightly export of work knowledge only to a
  OneDrive folder, used as a knowledge source by an agent with a system prompt. Read only.
- An MCP connection with OAuth (Entra ID) follows only if writing from Copilot turns out to be needed.

## Consequences

- Before phase 5: approval from the employer or an own tenant; never customer data in `vor-brain`.
