# ADR 0010 — Skill store and learning loop: Vör makes its own skills, with the brakes in code

- **Status:** accepted (store built; the nightly learning loop follows)
- **Date:** 2026-12-10

## Context

The owner wants the Hermes principle: the agent learns from experience and makes skills of it. Without brakes that can
drift off, drain the subscription or extend rights. The owner's decision: what little can go wrong and is reversible
(tier A) Vör may do itself; more power (B) needs approval; what touches trust (C) never (PRD F-45, F-46).

## Decision

- **The skill store** (`vor_mcp/skills.py`) is a git repo of its own in `<state>/skills/` with `active/`, `drafts/` and
  `archive/`. `active/` is synchronised to `<runtime>/.claude/skills/`; only directories with `.vor-skill` are managed by
  Vör, the owner's skills stay untouched. Every change is a commit (`by sleep_phase|user`).
- **Guardrails are in code**, not in a prompt. The model calls `vor skill create`; the code refuses on: tools outside
  the read tools, no evidence, a secret, code or shell in the text, text above 2500 characters, more than 2 new in 20 hours,
  more than 15 active, a full learning budget, `autonomy: off`. With `autonomy: proposal` it becomes a draft.
- **Approve, keep, archive, revert** (`approve`, `keep`, `archive`, `revert`, `expire`) and
  `vor learn-budget` are on deny for the model. The nightly code calls them itself.
- **Trial period:** a skill switched on by itself is on trial for 14 days; afterwards it stays if it was used or kept,
  otherwise it goes to the archive. Drafts expire after 14 days.
- **Reverting** is `git revert` of the last commit with `by sleep_phase`, followed by synchronising.

## Still open (next steps)

- Measure usage (raise `used` when a skill was really loaded) and link corrections by the owner to a skill.
- The nightly learning loop: an agent that proposes skills from lessons and corrections, books the learning budget (`learn-budget
  start/stop`), runs `vor eval` before and after and calls `revert` on a worse result.
- Tier B (drafts with more rights, approval via Telegram) and the skill adopter (F-42).

## Consequences

- A wrong skill can at most be text that only reads; reverting is one command and happens automatically on a
  worse eval result.
- Without usage measurement all skills expire after the trial unless the owner keeps them. That is deliberately safe.
