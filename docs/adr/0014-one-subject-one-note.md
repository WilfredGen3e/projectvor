# ADR 0014 — One subject, one note: `remember` can rewrite

- **Status:** accepted
- **Date:** 2026-12-13

## Context

In one evening's conversation about a single outing, Vör kept six notes, three of them active and partly out of date.
`addition` and `pushback` always make a new note, so every detail or correction added one. Journal and relations
kept pointing at replaced notes, and the index showed the same outing three times.

## Decision

A fifth verdict, `update`: the existing note is rewritten with the complete new text and keeps its ID. It is only
allowed on the user's own word; outside sources and conclusions still go through `pushback` or `addition`, so strong
knowledge cannot be overwritten by them. Certainty becomes the highest of the old value and the start value of the
origin.

## Consequences

- Links stay valid and the index shows one line per subject.
- The old text is only in git (`vor brain log`, `vor brain revert`), not in `archive/`.
- Claude has to write the whole note; a careless update can drop something that still held. The tool description and
  work rules ask for everything that still holds, and the change is revertible.
- Strong knowledge no longer collects counter-evidence first when the user changes it themselves.
