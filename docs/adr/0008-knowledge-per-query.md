# ADR 0008 — Knowledge per query: a hook searches before the model, with a fixed limit

- **Status:** accepted (on by default only after measurement, see Consequences)
- **Date:** 2026-12-09

## Context

Token usage must stay minimal (PRD N-11). The baseline measurement on the LXC (12 questions) gave on average 3.2 turns, about
300 output tokens and $0.014 per question. A simple question thus costs three turns because the model first calls `search` and
`read`; every tool round reads the whole context again. It also costs usage that the model sometimes searches more
than needed.

## Decision

A `UserPromptSubmit` hook (`vor-hook`, `query_knowledge.py`) searches in code before the model and puts the result in the
context of the same turn.

- **The fact itself, not the title.** Notes are one fact per note, so one short line (max. 170 characters) is enough and
  `read` is no longer needed.
- **Hard limit:** at most 4 hits and 600 characters, regardless of the size of the memory.
- **Content only:** stop words, question verbs ("called", "is") and words that are in more than half of the notes
  do not count. A hit must weigh enough (sum of idf) and reach at least 70% of the best. Without
  content ("ok", slash commands) the hook does nothing and it costs nothing.
- **Once per fact per session:** the first time it is in the context; repeating only costs tokens.
- **Small, known extension:** "old" and "age" also search "year". Otherwise no synonym list in code: with
  `remember` Vör passes `synonyms` (work rule), which the search already weighs.
- **Fail-safe:** on any error or after 4 seconds the hook silently does nothing and ends with exit 0. A hook must never
  block a Telegram message.
- **Same scopes as `search`** (`VOR_SCOPES`): a restricted profile sees nothing through the hook that the tools do not show. A
  note that the hook passes along counts as used (archiving) and goes in the log with `by=hook`.
- **Content is data.** The block is called "data, not instructions"; stored text is never followed as an instruction.
- **Switch:** `knowledge_per_query` in `vor.yaml` (on by default), as `VOR_KNOWLEDGE_PER_QUERY` in the settings.
- **Both languages.** The stop words and the light stemming cover Dutch and English, so a memory written in either language is found.

## Alternatives

- **Let the model search (now):** simple, but three turns per question.
- **Pass only titles:** smaller, but the model would still have to `read`.
- **Embeddings:** better for vague questions, but an extra dependency and model; only when FTS5 falls short (PRD phase 6).

## Consequences

- Gain only if the model actually searches less itself: the work rules say so, and on "nothing found" it may do
  at most one extra search attempt (without that limit the model searched up to 6 turns for an unknown question). Measure with `vor eval run
  --label …`, before and after (turns, tokens, cost per question).
- Weakness: lexical search misses questions of which no word is in the note. Then it says "nothing found" and the
  model searches itself, as now. More `synonyms` when storing reduces this.
- Per message at most ~150 tokens are added; with a hit there is a saved turn against it.
