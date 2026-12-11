# ADR 0006 — `remember` in two steps: the server searches, Claude judges

- **Status:** accepted
- **Date:** 2026-12-09

## Context

Whether new knowledge is new, the same, an addition or a contradiction is a linguistic judgment. Code cannot
do that reliably; the model must not compute certainty or status itself (spec §1).

## Decision

`remember` first searches for notes of the same type that look like it (FTS5 trigram plus
trigram Jaccard). If there are candidates, `status: check` comes back and Claude calls `remember` again
with `verdict` and `target`. Without candidates the note is created directly. Everything after that (certainty,
counter-evidence, conflict, archive) the server computes.

## Consequences

- One extra tool call when something looks like existing knowledge; no extra call in the normal case.
- The threshold (`similarity_threshold`, 0.30) determines how often Claude has to compare; adjust after the
  baseline measurement.
- Embeddings are not needed for phase 1; later they can improve the candidates without the protocol
  changing.
