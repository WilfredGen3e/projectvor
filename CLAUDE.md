# Developing Vör

This file is for Claude sessions that build in this repo, on any device. It is not Vör's own `CLAUDE.md`;
that one is generated from `agent/CLAUDE.md.template`.

Everything in the project is English: code, comments, tests, docs, commands and data format. Talking to the owner
follows their language (Dutch); see the agreements below.

## Start of every session

1. Read `PROGRESS.md` (where we stand, what the next step is).
2. Read `LESSONS.md` (what must not go wrong again).
3. If needed read `docs/prd.md` and `docs/memory-spec.md`.

## Agreements

- Claude builds all the code; the owner does not touch the code.
- One branch and one PR per part; never push directly to `main`.
- Tests in `server/` must pass (`pytest`) before a PR is opened, and `ruff check vor_mcp tests` must be clean.
- Functions and modules may not grow past the ceiling in `server/tests/test_complexity.py`; only lower it.
- Claude may merge its own PRs when the tests pass and the personal data check is clean (the owner
  is the only contributor). Vör itself never merges.
- Explaining to the owner: in Dutch, short, step by step (one step, wait for "done").
- Lightweight: no Docker, no extra services, no vector database without a decision.
- Important design choices get an ADR in `docs/adr/`.

## Public repo

This repo is public. Never put personal data in it: no names, employer, customers, addresses,
tokens or links to private documents. Personal content belongs in `vor.yaml` (gitignored) and in
`vor-brain` (only on the LXC). Check with a `grep` for personal terms before every push.

## End of every session

- Update `PROGRESS.md`: what was done, what the next step is.
- Add new lessons to `LESSONS.md` (newest on top).
- If the scope or a requirement changes: update `docs/prd.md` or `docs/memory-spec.md` in the same PR.
