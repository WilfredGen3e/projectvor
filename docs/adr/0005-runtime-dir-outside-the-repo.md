# ADR 0005 — Vör runs from a generated workdir outside the repo

- **Status:** accepted
- **Date:** 2026-12-09

## Context

Claude Code loads the `CLAUDE.md`, `.claude/settings.json` and `.mcp.json` of the directory it starts in. In the
root of this repo is a `CLAUDE.md` with instructions for whoever builds Vör. If Vör started in the repo,
it would get those development instructions and could also edit its own templates and code.

## Decision

`vor apply` makes a separate workdir (default
`/home/vor/runtime`) from `vor.yaml` and the templates in `agent/`, with `CLAUDE.md`, `SOUL.md`, `.mcp.json`,
`.claude/settings.json`, `.claude/agents/`, `.claude/hooks/` and `workspace/`. The systemd units start Claude Code in that
directory. `vor apply` refuses a workdir inside the repo or inside the brain.

## Consequences

- Vör only sees its own work rules; changes to templates go through a PR and `vor apply`.
- Generated files are marked and overwritten at every `apply`; editing by hand makes
  no sense. `vor check` reports when the workdir lags behind `vor.yaml`.
- At the first start in the workdir Claude Code asks once to trust the directory and approve the MCP server
  `vor`.
