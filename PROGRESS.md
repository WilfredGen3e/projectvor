# Progress

Updated: 2026-12-13. Every work session updates this file (what was done, what is the next step).

## Way of working

- Claude builds all the code; the owner does not touch the code. Claude merges its own PRs when tests are green and the personal data check is clean.
- One branch and one PR per part. Tests must pass before a PR opens.
- Explaining to the owner goes in Dutch, step by step: one step, wait for "done", then the next.
- Everything in the project is English (ADR 0013); the conversation language follows the user.

## Status per phase

| Phase | Status | Notes |
| --- | --- | --- |
| 0. Foundation | Done | LXC running, Claude Code logged in, installation (wizard, one-line script) |
| 1. Memory core | Done | All memory tools work; baseline measured (12 questions, 12/12) |
| 2. Assistant | Done | Telegram bridge with profiles, journal, inbox, evening question, knowledge per query |
| 3. Learning | Built, to be proven in use | Sleep phase, learning loop, skill store, curator, profile card, briefing, admin page |
| 4. Reachable everywhere | Parked | Needs a domain and OAuth (access outside the network goes via a VPN) |
| 5. Copilot | Parked | Needs the employer's approval about the tenant |
| 6. Later | Not started | Embeddings, Obsidian, knowledge graph |

## Done

History in short; the details are in the git log and the merged PRs.

- 2026-12-08/09 — PRD and memory spec; name Vör; ADR 0001–0004; skeleton; `vor-mcp` with certainty, ID counter and write lock.
- 2026-12-09 — Installation and setup (`install.sh`, `vor setup` wizard, `vor apply`, `vor check`, `vor about`); workdir outside the repo (ADR 0005).
- 2026-12-09 — Memory core: `remember` in two steps (ADR 0006) with the four outcomes, `search` (FTS5 trigram, effective certainty), `read`, `confirm`, `relate`, `conflicts`, `resolve_conflict`, `forget`, `journal`; counter-evidence against strong knowledge; secrets refused; JSONL log, git commit per action, `INDEX.md`.
- 2026-12-09 — Sleep phase, admin page and export (`vor sleep`, archivist only when there is work, inbox, duplicates, merging, `.tar.gz` export, static admin page).
- 2026-12-09 — `vor update` (fast-forward only, reinstall, apply, check, `--back`), migrations framework, runbook `docs/install-lxc.md`.
- 2026-12-09 — Telegram bridge with profiles per chat (ADR 0007): scope filter per session (`VOR_SCOPES`), profiles in `vor.yaml`, link window with the owner's approval, per-chat sessions, `--allowedTools`, bot token never in the model's environment.
- 2026-12-09 — `vor eval` (baseline): questions with expected answer outside the repo, search measured in code, run in a fresh session and judged by the owner, usage per question.
- 2026-12-09 — Knowledge per query (ADR 0008): hook with the fact itself, max. 4 hits and 600 characters. Measured on the LXC: 1.3–1.5 turns per question (was 3.2), $0.005 (was $0.014), 12/12 right.
- 2026-12-10 — Limit meter (mod `vor-meter`), watch and budget (ADR 0009), learning budget, skill store and learning loop (ADR 0010), skill usage measuring, remembering in between (F-30), morning briefing and evening question, `vor brain-reset`, simple search (`search_conversations`, `search_skills`), curator, profile card, skill adopter, specialists on proposal, reminders (`schedule_task`).
- 2026-12-10 — One-line installation (`scripts/get-vor.sh`, release workflow with checksum, CI installs on a clean Ubuntu), release v0.2.0, terminal clients (`client/vor.sh`, `client/vor.ps1`).
- 2026-12-11 — Concurrency and reverting (ADR 0011): readers rebuild the index under the lock, lock with timeout, failed commits in the log; `vor brain log` and `vor brain revert`.
- 2026-12-11 — English CLI and MCP tool names (ADR 0012).
- 2026-12-11 — **Everything English (ADR 0013)**: code, comments, tests, docs, agent templates, scripts, CI, data format. Migration 2 converts `vor.yaml`, the brain (folders, note fields and values, log, `.vor/` files), the state files, the skill store, the evals and the user state; `vor units` retires the Dutch systemd units (`vor-brug.service` → `vor-bridge.service`, `vor-slaapfase.timer` → `vor-sleep-phase.timer`, `vor-waak.timer` → `vor-watch.timer`, `vor-avondvraag.timer` → `vor-evening-question.timer`); hidden aliases `migreer` and `--herstart-brug` bridge the one update from the old version. Test count: 332. Tried on a copy of the live data before the real update.

- 2026-12-11 — Scheduled runs: `schedule_task` with `kind: run` carries out a read-only Claude session at the set time (search, read, web; never stores anything), answer to Telegram; own unit `vor-task-run` every two minutes; waits for the budget (N-12), skips after 12 hours; max 10 runs; costs booked in `task-runs.jsonl`.
- 2026-12-11 — Terminal look: `vor chat` plays a short intro (a brain of blue digits that turns and settles, `VOR_NO_INTRO=1` switches it off) and shows a welcome screen (the brain, notes, conflicts, subscription use, skills, next task, last night round), the owner's Claude Code gets a status line (`vor statusline`) and own spinner texts, and Vör uses a few emoji signposts in terminal chats.
- 2026-12-11 — Parallel subagents (F-48): hooks around the `Agent` tool allow at most three at once and refuse above the background budget; new cheap read-only persona `scout`; runs booked in `subagent-runs.jsonl`; work rule to start independent parts in one go.
- 2026-12-12 — Cleanup without new behaviour: a Python 3.11 syntax error and Dutch leftovers in the setup summary fixed, dead code removed, awkward translated names renamed (`slot.py` is now `lock.py`), `cli.py` split into the package `vor_mcp/cli/`; CI now runs ruff and also tests Python 3.11, and `test_complexity.py` holds a ceiling on function complexity and module size (part 4 of N-14 in PR #78). Running on the LXC since 2026-12-12 (`vor update`, `vor check --deep`, memory search smoke test).
- 2026-12-12 — Quiet memory: Vör no longer announces storing, shows no IDs or two versions, and applies the user's own correction without asking; a short line with every message (about 30 tokens) holds it to that. Tried by replaying a conversation on a throwaway brain.
- 2026-12-13 — From the first real evening: one subject is one note (`remember` verdict `update`, ADR 0014); the night
  round had no `vor` on its path, so the teacher and card maker did nothing (fixed, and their answers now go to the
  journal); a preciser instruction for the eval judge.

## Not yet seen in practice

A reminder, briefing and evening question arriving; the learning loop over several days; the journal of a profile in a group chat; WSL2 and the Windows client; network shielding (N-02).

## Next steps

0. Optionally a full-screen TUI for `vor chat` if the current look is not enough.
1. Run `vor update` on the LXC (migration 2), then `vor check`; restart sessions so they see the new tool parameters and Telegram commands.
2. Remove the hidden aliases `migreer` / `--herstart-brug` and `legacy.py` once every installation is on version 2.
3. Use it for a week; the learning budget on the LXC is temporarily 15, back to 5 around 2026-12-17.
4. F-47 (getting to know from earlier conversations) once the export is there.
5. Expand the test questions (now 12, mostly facts): the brake of the learning loop is as good as these questions.
6. Later, on request: phase 4 (remote `vor-mcp`, domain, OAuth), mail (F-40), Copilot (phase 5), scheduled tasks that do research, Windows via WSL2, Azure, embeddings, Obsidian, knowledge graph.

## Open decisions

- Twenty test questions (end of phase 1)
- Seven knowledge theory proposals (before phase 3, memory-spec §13)
- Obsidian on the laptop yes/no
- Employer's approval or own tenant (before phase 5)
