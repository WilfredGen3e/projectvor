# ADR 0009 — Measure subscription usage with a mod and watch it with a watchdog

- **Status:** accepted
- **Date:** 2026-12-10

## Context

Vör runs on a Claude subscription, without an API key (ADR 0001). The limit of that subscription is shared with everything the
owner does with Claude themselves and cannot be read from an API. First we thought of an own estimate from the
token usage per session. The API for Claude mods turns out to give the real, account-wide percentage per limit window
(`rateLimits`: `five_hour` and `seven_day`, with `percentUsed` and the reset moment), the same way as the status line.

## Decision

- **The mod `vor-meter`** (`agent/mods/`, placed by `vor apply`, loaded per session via `CLAUDE_CODE_PLUGIN_DIRS`) writes
  `<state>/limit.json` at every change of a whole point. It only reads and writes one file; every error is silent.
  Proven in a headless `claude -p` on the LXC.
- **The watch** (`vor watch`, systemd timer every two minutes) is plain code without tokens. It reads that file and reports via
  `vor-notification` only on a change. A notification that quiet hours or the daily limit hold back (exit 75) does not count as reported.
  With an old or missing measurement it does nothing and books nothing off.
- **The budget** (`budget` in `vor.yaml`): `notify_from` (80) and `background_stops_at` per window (seven_day 70, five_hour 80).
  `vor watch --allow-background` (exit 0/1) bounds the archivist in `vor-night`; the work list stays for later.
  Conversations with the owner are never cut off.
- **After an update** `vor units --restart-bridge` restarts the bridge so it runs the new code.

## Consequences

- The number is account-wide: what the owner uses themselves counts too, and that is exactly the intention.
- The number is as fresh as the last session. Without a recent measurement background work continues (we do not know).
- The mod depends on the API of this Claude version; if it breaks, the watch falls back to "no measurement" and everything continues.
- An own usage ledger per kind of work (conversations, sleep phase, learning) remains possible from the JSON of `claude -p`
  (`vor eval` already does that), but is no longer needed for the bounding.
