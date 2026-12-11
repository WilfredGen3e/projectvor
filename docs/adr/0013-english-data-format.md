# ADR 0013 — English everywhere: code, data format and docs

- **Status:** accepted
- **Date:** 2026-12-11

## Context

ADR 0012 made the commands and tool names English but left the stored data Dutch: tool parameters, note fields and values,
directory names, `vor.yaml` keys, state files, unit names, code, tests and docs. Two languages in one project make every change
harder and every term a translation. The owner decided: everything in the project is English; Vör still talks
to them in Dutch when they speak Dutch.

## Decision

- **Everything in the project is English:** identifiers, comments, messages, help texts, tests, docs, commit
  subjects, the persona and work rules, file and directory names, the data format (note fields and values, folder names,
  log keys and actions, `vor.yaml` keys and values, state files, skill store, evals, unit names, Telegram commands).
- **The conversation language is not code.** The persona tells the model to answer in the language the user writes in,
  and `language` in `vor.yaml` sets the default. The user's own words stay as they are: scope names (`gezin`, `homelab`),
  note text, titles, and file name slugs are data, not format.
- **Search stays multilingual.** `query_knowledge` keeps its Dutch stop words and light Dutch stemming next to English, so
  a Dutch memory is still found. This is data handling, not a user interface.
- **Migration to version 2** (`migration_v2.py`, with all Dutch words in `legacy.py`): `vor update` makes a backup of
  `vor.yaml`, the brain (tarball) and the state directory, then converts `vor.yaml`, the brain (folders with `git mv`, note
  front matter, `.vor/` files, the log), the state files, the skill store, the evals and the user state; deletes the derived
  index (rebuilt by itself); `vor units` retires the Dutch systemd units and starts the new ones (the bridge keeps running).
  The migration only changes what still has an old name, so it can safely run twice, and a new installation passes through it unchanged.
- **Bridge for the one update from the old version:** the old `vor update` process starts `vor migreer` and
  `vor units --herstart-brug` on the new code; both stay as hidden aliases until every installation is on version 2.

## Consequences

- Telegram commands change (`/ja` → `/yes`, `/koppel` → `/link`, ...); sessions must restart after the update.
- The git history of the brain keeps Dutch commit subjects from before the migration; that is history, not format.
- Going back to the old version with `vor update --back` restores only `vor.yaml`; the brain and state of the old version come
  from the backups in `<state>/migration-backups/`.
- Test fixtures are made-up and English; the one Dutch test checks that Dutch questions still work in search.
