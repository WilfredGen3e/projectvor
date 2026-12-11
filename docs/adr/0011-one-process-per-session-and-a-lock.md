# ADR 0011 — One vor-mcp process per session, shared through a file lock

- **Status:** accepted
- **Date:** 2026-12-11

## Context

Telegram, a terminal session and the sleep phase can be active at the same time. Every Claude session starts `vor-mcp` itself via stdio,
so several processes run on the same brain. A shared daemon (HTTP/SSE) would solve that, but is an extra
service with port, authentication and restart behaviour; the project deliberately chooses no extra services.

## Decision

- **Stay with stdio per session.** The brain on disk is the shared state; `vor-mcp` itself has no state that processes
  must share (the index is derived and rebuildable).
- **One write lock** (`flock` on `.vor/write.lock`) for every write action, also `card` and `vor brain revert`. The lock is
  re-entrant within one thread (`remember` internally calls `search`), has a timeout of 120 s and disappears when a
  process dies. On a timeout Claude gets a clean error instead of a hanging session.
- **Readers rebuild the index only under the lock.** A writer first updates the notes and then sets the
  signature; a reader that comes in between waits for the lock and then looks again, instead of rebuilding itself.
- **SQLite with `timeout=30`**, without WAL: WAL leaves `-wal` and `-shm` files that `git add -A` would put in the brain
  and that are not in `.gitignore` in existing brains.
- **A failed git commit goes in the log** (`git-error`); the change goes along with the next commit.

## Consequences

- Two simultaneous sessions wait briefly for each other when writing; reading only blocks when the index is outdated.
- If there is ever a second machine with the same brain, this lock no longer works; then a daemon is needed.
