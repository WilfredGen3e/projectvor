# ADR 0001 — Claude Code instead of Hermes Agent

- **Status:** accepted
- **Date:** 2026-12-08

## Context

The user wants a self-learning assistant at no cost on top of their Claude subscription. Hermes Agent
(Nous Research) has a built-in learning loop, but only works with an API key. The subscription can only be
used inside Anthropic's own tools, including Claude Code.

## Decision

Vör runs on Claude Code (headless and via Channels) on the own subscription. The learning loop is built
by ourselves with `CLAUDE.md`, skills, hooks and an own memory server (`vor-mcp`). Good ideas from Hermes
are taken over: toolsets per task, persona as a file, session search, self-scheduled tasks and
bundling via scripts.

## Consequences

- No API costs; usage counts toward the subscription limits.
- More own build work (about 20 evenings).
- Because `vor-mcp` is an ordinary MCP server, Hermes can still connect to it later.
