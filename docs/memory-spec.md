# Vör — Memory architecture and storage specification

Version 2026-12-09, updated 2026-12-11 for the English data format (ADR 0013). Belongs to [`prd.md`](prd.md).

## 1. Principles

- **Markdown is the truth.** Databases and indexes are derived and can always be rebuilt.
- **One fact per note.** Easier to compare, confirm and contradict.
- **Code computes, Claude judges.** Claude judges whether knowledge is new, the same, an addition or contradictory;
  scores and decay are computed by `vor-mcp`.
- **Nothing disappears silently.** Contradiction is put to the user; what fades goes to the archive.
- **Load small, fetch targeted.** At the start only a compact index.
- **Everything in git.**

## 2. File formats

| What | Format | Source of truth? |
| --- | --- | --- |
| Notes | Markdown + YAML front matter | Yes |
| Configuration | YAML (`.vor/config.yaml`) | Yes |
| Log | JSONL, one file per month | Yes |
| Search index, relation graph, counters | SQLite with FTS5 (`.vor/index.db`) | No |
| Embeddings (phase 6) | Vector table in the same SQLite | No |

UTF-8, LF, dates ISO 8601, times with time zone.

## 3. Directory structure (`/srv/vor-brain`)

```
INDEX.md        # generated
inbox/          # raw input, not yet processed
knowledge/      # K-  facts
preferences/    # V-
insights/       # I-  patterns and conclusions
decisions/      # B-  decision + reason
lessons/        # L-  what Vör learned about its own work
people/         # P-
projects/       # J-
journal/        # D-  one per day
sources/        # S-  where knowledge comes from
archive/        # faded or replaced, same ID
.vor/           # config.yaml, counter.json, profile-card.md, index.db (gitignored), write.lock, log/YYYY-MM.jsonl
```

(The ID prefixes stay as they are: they are letters, not words.)

## 4. IDs

Letter plus six digits (`K-000123`); journal by date (`D-2026-12-09`). Never reused or changed.
File name = ID + slug (`K-000123-proxmox-vm-disks-nfs.md`). Links always refer to the ID. Numbers
are only issued by `vor-mcp` via `.vor/counter.json`. On merging the oldest ID stays; the other
gets `status: merged` and `superseded_by`.

| Prefix | Type | Decays? |
| --- | --- | --- |
| K | Knowledge | Yes |
| V | Preference | Yes, slowly |
| I | Insight | Yes, fast |
| B | Decision | No |
| L | Lesson | Yes |
| P | Person | No |
| J | Project | No (but has status) |
| S | Source | No |
| D | Journal | No |

## 5. Note format

```markdown
---
id: K-000123
schema_version: 1
type: knowledge
title: VM disks are on the NFS share of an old PC
scope: homelab
topics: [proxmox, storage]
synonyms: [NAS, disk]
certainty: 0.72
confirmations: 4
origin: user_casual
status: active
created: 2026-12-08
last_confirmed: 2026-12-20
last_used: 2026-12-22
sources: [S-000041, S-000057]
relations:
  - {kind: belongs_to, target: J-000002}
---
The VM disks of the cluster are on an NFS share of an old PC.

See also [[J-000002]].
```

| Field | Who writes |
| --- | --- |
| `id`, `certainty`, `confirmations`, `counter_evidence`, `status`, dates, `sources`, `superseded_by` | Only `vor-mcp` |
| `type`, `title`, `scope`, `topics`, `synonyms`, `origin`, `relations` | Claude, via the tools |

`topics` come from a fixed list in `config.yaml` (empty list = free). People, projects, sources and
journal have no certainty fields. `scope` values are the user's own words (set in `vor.yaml`), not part of the format.

Statuses: `active`, `counter_evidence` (counts as counter-evidence, not yet a conflict), `conflict`, `superseded` and
`archived` (both in `archive/`), `merged`.

`last_used` is not written into the file at every `search` or `read` (that would make every read action a
commit). Usage is in the log and the index; the sleep phase writes it back.

## 6. Relations

Typed in the front matter (for the graph) and as `[[ID]]` in the text (for the reader). Store one side;
the index computes the reverse direction.

| Kind | Meaning | Reverse |
| --- | --- | --- |
| `belongs_to` | Part of project/topic | `contains` |
| `about` | Is about a person | `mentioned_in` |
| `supports` | Makes another note more likely | `supported_by` |
| `contradicts` | Contradiction | `contradicted_by` |
| `follows_from` | Derived from | `leads_to` |
| `complements` | Addition to an existing note | `supplemented_by` |
| `replaces` | Newer version | `superseded_by` |
| `decided_based_on` | Reason behind a decision | `basis_for` |
| `source` | Origin | `source_of` |

Rules: only these kinds (new ones via `config.yaml`); `contradicts` sets both to `status: conflict`;
insights must have at least one `follows_from`; journal notes link to what was learned or decided that day.

## 7. Certainty

| Origin | Start value |
| --- | --- |
| `user_explicit` | 0.90 |
| `user_casual` | 0.50 |
| `external` | 0.40 |
| `derived` | 0.30 |

Sources are S-IDs, except what the user says themselves (`conversation:YYYY-MM-DD`) and own conclusions
(`derived:YYYY-MM-DD`). So repetition by the user on another day counts as confirmation, on the same
day it does not. A URL or document name as source automatically becomes a source note (S-).

Confirmation from a new, independent source: `c_new = c + (1 − c) × 0.3`
(0.50 → 0.65 → 0.76 → 0.83). The same source counts once. Explicit confirmation by the user: at least
0.95. An insight is never more certain than the weakest note it follows from (`follows_from` is mandatory).

Contradiction: both notes go to `conflict`; after the user's choice the winner gets 0.95 and the
loser goes to `superseded`. A correction the user gives themselves in the conversation is that choice: Vör
rewrites the note (`update`) at once, without asking and without mentioning it. Vör asks only when it is unclear which is right.

Remembering is quiet: Vör does not announce or report storing, and shows no IDs, certainty numbers or statuses unless
the user asks about their memory. Below certainty 0.6 it says in plain words that it is not sure.

## 8. Processing new knowledge

**One subject is one note** (ADR 0014). What the user adds to or changes about something already noted rewrites that
note; it does not get a second one beside it.

Every input goes through `remember`. The server first searches for notes of the same type that look like it
(trigram Jaccard ≥ `similarity_threshold`, default 0.30). If there are any, it answers `check` with
at most three candidates and Claude calls `remember` again with a `verdict` and `target`. So
Claude judges and the server computes. Without candidates the outcome is directly *new*.

Five outcomes (`verdict`):

1. **`new`** → create with start value per origin.
2. **`same`** (same fact) → confirm, certainty up.
3. **`update`** → the same note, same ID, rewritten with the complete new text. Only on the user's own word (any type
   with certainty), never for `external` or `derived`. Certainty never drops below the start value of the origin and never
   falls; counter-evidence is cleared. The old text stays in git.
4. **`addition`** → new note with a relation to the old one, for a separate fact.
5. **`pushback`** (contradiction) → for strong knowledge (effective > `strong_threshold`, 0.80) first count as counter-evidence
   (status `counter_evidence`) until `counter_evidence_threshold` (2) is reached; otherwise, or if the user says it
   explicitly, directly a conflict. The user chooses; `resolve_conflict(winner, loser)` carries it out. Confirming counts for the whole winning note; if the user names less, Vör passes `text` with only what they said, or asks further.

Same subject: update. A separate fact: addition. Afterwards always log and commit.

## 9. Forgetting and the sleep phase

The stored certainty does not change with time. On use: `c_effective = c × 0.5 ^ (d / h)`, with *d*
days since `last_confirmed` and *h* the half-life.

| Type | Half-life |
| --- | --- |
| Decision, person, project, source, journal | none |
| Preference | 540 days |
| Knowledge | 365 days |
| Lesson | 240 days |
| Insight | 120 days |

Sleep phase, every night at 03:00 (`scripts/vor-night`). Steps 1, 3, 4 and 6 are computed by `vor sleep` without a model; the
archivist (Haiku) only does inbox and duplicates, and is only started if there is work for it:

1. Process the inbox.
2. Look for duplicates (similarity ≥ `duplicate_threshold`, 0.60 → Claude judges; merging keeps the oldest ID,
   converts relations and archives the other as `merged`).
3. Archive: effective < 0.20 and 180 days unused.
4. Collect conflicts for the briefing.
5. Propose at most three insights (`derived`).
6. Write back `last_used`, make `INDEX.md`, export (`.tar.gz`, last seven) and admin page,
   commit.

Processed inbox messages go to `inbox/processed/YYYY-MM/`; nothing is deleted.

Archived notes stay searchable and come back on a new confirmation.

## 10. Index and loading

At session start only `CLAUDE.md` + `INDEX.md` (max. about 8 kB). `INDEX.md` contains: core preferences and
facts, running projects, the three strongest notes per topic, open conflicts, recent lessons.

Search: FTS5 with trigram tokenizer (FTS5 has no stemmer for Dutch), also over `synonyms`.
`search` gives max. 10 results with ID, title, effective certainty and first sentence. Every hit used
sets `last_used`. The sleep phase also indexes Claude Code sessions for `search_conversations`.

## 11. Log and git

Log line (`.vor/log/2026-12.jsonl`):

```json
{"t":"2026-12-20T21:14:03+01:00","action":"confirm","id":"K-000123","source":"S-000057","certainty_before":0.65,"certainty_after":0.76,"by":"claude","session":"2026-12-20-evening"}
```

Actions: `creation`, `confirm`, `update`, `addition`, `conflict`, `decision_conflict`, `merge`, `archive`,
`restore`, `relate`, plus `search` and `read` for the monitoring.

Git: one commit per action or per nightly round (`vor: <action> <ID>`); no remote; `index.db` and `write.lock` in
`.gitignore`; `vor rebuild` makes the index again; manual changes are read in at the next session.

Reverting: `vor brain log` shows the history (`--search sleep` for only the nightly rounds);
`vor brain revert <commit>` reverts one commit as a new commit (`--dry-run` shows first what happens). Log and
ID counter stay, so usage is not lost and IDs are never reused. Afterwards the index is rebuilt.
A conflict with later changes or uncommitted manual changes aborts without changing anything.

## 12. Permissions

| Action | Claude | vor-mcp | User |
| --- | --- | --- | --- |
| Create note | via `remember` | ID and start value | yes |
| Change content | via tool, logged | — | yes |
| Certainty, confirmations, dates | never | only here | via confirm/correct |
| Decide conflict | never (only `resolve_conflict` after the choice) | carries out | always |
| Delete | never (archiving yes); `forget(ids, reason)` only after the user said so | archives | yes |
| `CLAUDE.md` / `config.yaml` | proposal | — | yes |

Text that looks like a password, token or key is always refused by `vor-mcp`.

Claude Code has no write permissions on the brain directory; journal and inbox also go through `journal` and `remember`.
`vor-mcp` uses a write lock (ADR 0011).

## 13. Knowledge theory — proposals (still to decide)

| Thinker | Insight | Proposal |
| --- | --- | --- |
| Luhmann | Note system as conversation partner; lines of thought plus distant references | Relation `follows`; weekly one surprising connection |
| Nonaka | Make tacit knowledge explicit | Ask further; mandatory field `reason` for decisions |
| Granovetter | New information via weak ties | Mark bridge notes, let them decay slower |
| Latour | Knowledge changes with every translation | Keep the chain of origin; sources as notes |
| Bartlett | Memories drift towards schemas | Field `original` with literal words; rewriting does not count as confirmation |
| Halbwachs | Remembering within social frames | Field `scope` (already adopted) |
| Wegner | Knowing who knows what | Relation `knows_where` to external knowledge |
| Kuhn | Deviations pile up to a tipping point | Count counter-evidence against strong knowledge first (already in §8) |

## 14. Start values to test

Reinforcement factor 0.3; start values per origin; half-lives; archive threshold 0.20 / 180 days;
FTS5 threshold for duplicates (still to determine); max. 8 kB start context. All of it is in `config.yaml` and is adjusted after
the baseline measurement.

## Scope filter per session (ADR 0007)

`VOR_SCOPES="family,homelab"` restricts a session of `vor-mcp` and the `vor` command line to those scopes. A
note outside the filter does not exist for that session: `search`, `read` (also relations), `remember` (candidates, `target`,
`follows_from`), `confirm`, `relate`, `resolve_conflict`, `forget`, `conflicts` and the index ignore it, with the same message as
for an unknown ID. Journal and sources have no scope and are only for the owner. Not set means everything;
set but empty means nothing; an unknown scope is an error. `vor index-text` makes the index for the start context
of such a session; the full `INDEX.md` stays for the owner and is also fully updated after a write action by a restricted
session.
