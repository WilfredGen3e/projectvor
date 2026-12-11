# ADR 0003 — Memory as markdown with a derived SQLite index

- **Status:** accepted
- **Date:** 2026-12-08

## Context

The memory must be readable for human and model, support version control, run lightweight
(LXC of 2 GB) and be quickly searchable, also in Dutch.

## Decision

- Every note is a markdown file with YAML front matter, one fact per note, with a fixed ID
  (letter plus six digits).
- Certainty, confirmations, decay and archiving are computed by code in `vor-mcp`.
- A SQLite database with FTS5 (trigram tokenizer) is the search index; it is derived and can always be rebuilt.
  No vector database in the base.
- The log is JSONL, one file per month.

## Consequences

- No embeddings: semantic search only when FTS5 demonstrably falls short (phase 6).
- `vor-mcp` is the only writer and uses a write lock.
