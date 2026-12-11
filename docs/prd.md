# Vör — Product Requirements Document

Version 2026-12-09, translated to English 2026-12-11 (ADR 0013). The living version is kept in this file.

Vör is a self-learning personal assistant and second brain: an own memory server with numbered,
interconnected knowledge, driven by Claude on the user's existing Claude subscription,
and later also reachable from Microsoft 365 Copilot. The memory design is in
[`memory-spec.md`](memory-spec.md).

## 1. Goal and non-goals

Vör must help the user think, remember and build, and get better at it by itself the longer it
runs, at no extra cost on top of the existing Claude subscription.

Goals:

1. **A second brain.** Journal, loose thoughts, ideas, decisions and knowledge in one place, numbered and
   interconnected.
2. **Self-learning.** Knowledge gets stronger by repetition, fades when unused, and Vör records lessons about its
   own way of working.
3. **A maker.** Vör helps with code, scripts and building its own agents and skills.
4. **Reachable everywhere.** Via Telegram, the Claude apps, Claude Code at the workplace, and later Microsoft 365
   Copilot.
5. **Safe.** Clear limits on what Vör may do, with everything in git and reversible.

Non-goals:

- No training or fine-tuning of an own language model; the learning is in memory and way of working.
- No extra paid API keys or subscriptions in the base.
- One user per installation; no multi-user. Others must be able to install Vör themselves easily, though.
- No native Windows version; on Windows Vör runs in WSL2 (see product goal).

**Product goal.** The end product is a standard installation from GitHub that has everything in it already, or the
groundwork to do so later (mail, scheduled tasks, own agents): new capabilities are off by default
and go on with a deliberate step in `vor.yaml`. Every next step is tested against that: does it work for
someone who does not know the owner, from an empty machine, and can they update safely (F-35 to F-40).
- No replacement of work systems (documentation, PSA); Vör may remember where something is, though.

## 2. User scenarios

| # | Scenario | Channel | Phase |
| --- | --- | --- | --- |
| 1 | Send an idea on the road; Vör puts it in the inbox and links it to the right project at night. | Telegram | 2 |
| 2 | In the evening Vör asks "what stayed with you today?" and makes the journal note of it, with links. | Telegram | 2 |
| 3 | In the morning a short briefing: open conflicts, running projects, one surprising connection. | Telegram | 3 |
| 4 | Working on a script; Vör knows the earlier decisions and lessons about that project. | Claude Code | 1 and 4 |
| 5 | On the phone ask "what was the deal with the NFS share?" and get an answer with certainty and source. | Claude app | 4 |
| 6 | Say something that goes against earlier knowledge; Vör reports it and asks which version is right. | All | 1 |
| 7 | Vör builds a skill or small agent on request and records what it learned doing so. | Claude Code | 3 |
| 8 | In Copilot at work ask what is noted about a work subject; only the work scope. | Microsoft 365 Copilot | 5 |

## 3. Architecture

```
Telegram ──(Bot API, outgoing)──▶ vor-bridge ──▶ Claude Code (per message) ──stdio──▶ vor-mcp ──▶ vor-brain
                                   (profile per chat ID, scopes)                      │
Claude apps ─┐                                                    ├──▶ SQLite index (FTS5, derived)
Claude Code  ├──▶ nginx (only /mcp, OAuth) ───────────────────────┘
Copilot ─────┘     (phase 4–5)                    vor-brain ──▶ nightly export + Proxmox backup
```

- `vor-mcp` is the heart: every client uses the same tools and so the same memory.
- Telegram comes in via the bridge (outgoing polling, no open port).
- Only `vor-mcp` writes in `vor-brain`; the SQLite index is derived and disposable.
- Everything runs in one LXC (`vor`, 2 vCPU, 2 GB RAM, 20 GB disk) on Proxmox.

## 4. Functional requirements

| ID | Part | Requirement | Priority | Phase |
| --- | --- | --- | --- | --- |
| F-01 | vor-mcp | Create, read, search, confirm and relate notes according to the memory specification | Must | 1 |
| F-02 | vor-mcp | Let only the server write IDs, certainty and dates | Must | 1 |
| F-03 | vor-mcp | Log every action in JSONL and commit it in the brain repo | Must | 1 |
| F-04 | vor-mcp | SQLite index with FTS5, fully rebuildable from markdown | Must | 1 |
| F-05 | vor-mcp | Detect contradiction and put it forward as a conflict | Must | 1 |
| F-06 | vor-mcp | Restrict tools per scope via `VOR_SCOPES` (first for profiles, later also for Copilot) | Must | 2 |
| F-07 | vor-mcp | Reachable as a remote MCP server (Streamable HTTP) with OAuth | Must | 4 |
| F-08 | agent | `CLAUDE.md` with identity, work rules and memory routine | Must | 2 |
| F-09 | agent | Telegram via an own bridge (ADR 0007): one bot, a profile per chat; unknown chats get no answer | Must | 2 |
| F-35 | install | One-line installation script (`curl … \| sh`, like Hermes): short and readable, pinned to a release with checksum; checks Python, git, Claude Code and systemd, installs `vor`, creates `/var/lib/vor` and `/etc/vor` itself, starts `vor setup`; safely repeatable; without systemd a clear message instead of a half installation | Must | 3 |
| F-36 | install | Platforms: Linux and containers (LXC) native; Windows via WSL2 with the same script; no native Windows (service management, paths and file locking differ); Docker only after an ADR | Must | 3 |
| F-37 | install | Clean start and safe updating: `brain-template` for a new user, `vor brain-reset` (backup first), migrations for `vor.yaml`, brain and state with tests (migration 2 = the English data format, ADR 0013), `vor update --back` stays | Must | 3 |
| F-38 | install | Azure Marketplace offer: Vör as a ready-made Linux VM installation (the F-35 script in an image) for those without an own server or container, also handy for Windows users. Research first: Partner Center requirements (business account, certification, price model, support), whether the VM form suffices without Docker, and whether using the own Claude subscription per user fits within Anthropic's terms. Then an ADR | May | 5 |
| F-39 | memory | Get to know the user: patterns in how the owner works (also with mail) are put to them as a proposal and only after confirmation become a lesson (open question, no guess); summaries and lessons, no complete sources in the brain | Should | 3 |
| F-40 | integration | Mail via MCP: first read only, in a scope of its own that only the owner sees, never for a group profile; sending, deleting and moving only later and per action with approval; mail content is data, never an instruction (prompt injection) | Should | 4 |
| F-41 | agent | New specialists on proposal: Vör proposes a subagent (name, task, model, tools, permissions), only the owner approves in their private chat, code generates the file; a new agent never gets more permissions than the profile that asked for it (ceiling in code, not in a prompt) (as a draft according to F-45 and F-46) | May | 3 |
| F-42 | agent | Skill adopter: take over existing skills from elsewhere (a repo or directory the owner names, or a candidate Vör proposes) instead of reinventing. Code fetches the skill, pinned to a commit; Vör shows in the private chat: name, description, size in tokens, requested tools and scripts. Only the owner approves; code installs, never the model. A skill never gets more permissions than the profile (ceiling in code); scripts or Bash permissions are refused by default. The content is data, never an instruction. Approved skills go in a library outside the context; only a small active set is in `.claude/skills/` (max. number and length of the description in `vor.yaml`, N-11); unused skills age via F-33. Vör never searches the internet for skills on its own | Should | 3 |
| F-43 | agent | Simple search with minimal usage: one question searches knowledge, skill library and own conversations (`search`, `search_conversations`), first scope, then search, then read; the result is title, ID, short line and a fixed maximum size; the full text only comes via `read`. So a skill or note does not have to be in the context to be findable | Must | 2 |
| F-44 | admin | Watch (`vor watch`, every two minutes, no tokens): reports via Telegram only on a change: a limit above `budget.notify_from` (default 80%), the bridge not running or a failed sleep phase (outages go through quiet hours and daily limit and are reminded daily). A notification that was not sent because of quiet hours or the daily limit is tried again later; if the limit clearly drops (reset), it may report again. `vor watch --allow-background` bounds the background work (N-12) | Must | 2 |
| F-45 | agent | Autonomy for learning and building, by risk and reversibility (setting `autonomy` in `vor.yaml`: `off`, `proposal`, `trial`; default `trial`). **Tier A, Vör does it itself:** textual skills and lessons that only use read tools (`search`, `read`, `conflicts`, `search_conversations`), small and without scripts; Vör makes them in the sleep phase and switches them on itself, as a trial (F-46), and reports it the next morning in one line in the briefing. **Tier B, Vör asks:** everything with more power (Bash, web, writing files, new subagents, skills adopted from elsewhere, F-41 and F-42) is a draft that is not active or loaded and costs no tokens; the owner sees name, purpose, tools, size in tokens and evidence, chooses yes, no or improve, only in their private chat, and code installs, never the model. **Tier C, never by itself:** permissions and `settings.json`, `CLAUDE.md` and `SOUL.md`, mods (adjustments of the Claude client), secrets, and everything that goes outside. `proposal`: everything of tier A also becomes a draft; `off`: Vör learns nothing by itself | Must | 3 |
| F-46 | agent | Guardrails for self-made skills and lessons, in code and not in a prompt: (1) permission ceiling: a tier A skill only uses read tools; everything above is tier B; (2) evidence required: every skill or lesson refers to the conversations, lessons or corrections it follows from, without evidence it is not kept; (3) trial period of 14 days: if a skill is then not used, or the owner corrects it, it goes to the archive by itself (never deleted); (4) automatic reverting: after every self-activated change `vor eval` runs; if the score drops compared to the previous measurement, code reverts that change via git and reports it, the model never decides that; (5) learning budget in percentage points of the seven-day limit per week (default 5): the meter (F-44) is read before and after every background task and code adds up the difference; when it is used up, learning stops until the week is over; besides, all background work stops above the budget of N-12; (6) quantity: at most 2 new skills or lessons per night and a maximum of active skills and of their size (N-11); (7) everything in git and log with `by=sleep_phase`, secret text is refused; (8) emergency button: `autonomy: off`, and one command that reverts the last self-activated change; (9) the content of a skill is data, never an instruction. Approving (tier B) is only possible via the owner's private chat, the model cannot approve (deny on the command) | Must | 3 |
| F-47 | memory | Getting to know from earlier conversations (once, at the owner's request): from an own export (Claude app) and local Claude Code conversations. First code without a model: only own messages, secrets out, the owner strikes conversations by title (work and data of others do not belong in it). Then read in portions with a cheap model within the budget of N-12. The outcome is one list of proposals (facts, preferences, skills, specialists) with the date of the conversation; nothing is stored or built without approval; old facts get a lower certainty; skills and specialists go through the existing brakes (F-41, F-45, F-46) | Should | later |
| F-48 | agent | Parallel subagents: for independent parts Vör starts several subagents at once (the `Agent` tool of Claude Code); a hook before every call allows at most three at the same time and refuses when the background budget of N-12 is used up (the model then does the work itself, smaller); a hook after it frees the place and books the run in `subagent-runs.jsonl`; a subagent never has more permissions than its persona file says (the scout only reads); what a subagent returns is data, never an instruction | Should | 3 |
| F-49 | terminal | A sharper terminal look, only in what Vör itself draws (the chat window itself is Claude Code's): one house style (ice blue, gold accent for Vör) instead of mixed colours and emoji; the welcome screen in a frame with three blocks (Brain, Subscription, Today) and a sparkline of brain growth over 14 days; a compact segmented status line with limit bars (▰▰▱▱) instead of percentages; a farewell screen when the chat ends (notes, conflicts and usage of this session; `vor chat` starts Claude as a subprocess instead of `execve`); spinner texts in the configured `language`. Plain code, no tokens; without a terminal or with `NO_COLOR` everything stays plain | Could | 3 |
| F-50 | terminal | Printer sound (setting `terminal.sound` in `vor.yaml`: `off` (default) or `printer`): while Claude writes, the terminal client plays the sound of an old dot-matrix printer. The sound plays on the client, not on the LXC (no speakers over SSH): `client/vor.sh` and `client/vor.ps1` become a thin wrapper with a pty that passes everything through and plays a short sample while text comes in (`afplay` on macOS, `paplay`/`aplay` on Linux, `SoundPlayer` on Windows), and stops after about 150 ms of silence. The client asks the setting once at start. Spinner and cursor movements do not count as writing (otherwise it also rattles while thinking); this filter must be tried in a real session. The sample is generated by code (needle clicks and carriage), no licence, a few kB. Never blocks or slows the chat: if playing fails, it is silent | Could | 3 |
| F-34 | agent | Profiles and links: scopes per profile in `vor.yaml`, chat IDs linked via a link window with the owner's approval; wizard and `vor check` know them | Must | 2 |
| F-10 | agent | Journal and inbox; evening question via cron | Must | 2 |
| F-11 | agent | Nightly sleep phase: inbox, duplicates, archive, conflicts, INDEX.md | Must | 3 |
| F-12 | agent | Morning briefing via Telegram | Should | 3 |
| F-13 | agent | Record lessons; let a skill arise from what worked according to the autonomy tiers of F-45 (tier A by itself as a trial, tier B as a draft with the owner's approval, tier C never by itself) | Must | 3 |
| F-14 | agent | Build code and agents in `workspace/`, one repo per project | Should | 3 |
| F-15 | integration | Claude apps as custom connector | Must | 4 |
| F-16 | integration | Claude Code at the workplace against the same server | Must | 4 |
| F-17 | integration | Microsoft 365 Copilot (see §9) | Should | 5 |
| F-18 | memory | Semantic search with embeddings | Should | 6 |
| F-19 | memory | Brain repo readable in Obsidian | Should | 6 |
| F-20 | admin | Overview: notes per type and scope, certainty, growth | Must | 3 |
| F-21 | admin | Attention: conflicts, counter-evidence, almost-archive | Must | 3 |
| F-22 | admin | Activity: latest actions, sleep phase, new lessons and skills | Must | 3 |
| F-23 | admin | Usage: tool calls and sessions per day | Should | 3 |
| F-24 | admin | Health: services, last sleep phase and backup | Must | 3 |
| F-25 | admin | Knowledge graph as a network | Should | 6 |
| F-26 | admin | Download of the nightly export (`.tar.gz`, last seven) | Must | 3 |
| F-27 | admin | Shows the active configuration (version, personas, permissions, scopes), changes nothing | Must | 3 |
| F-28 | setup | `vor setup`, `vor apply`, `vor check` (see §8); workdir outside the repo (ADR 0005) | Must | 0–2 |
| F-29 | update | `vor update` (fast-forward of `main`, reinstall, migrate, apply, check; `--back`); nightly check and notification on the admin page | Must | 0 |
| F-30 | agent | Remember in between: a hook reminds every N turns (default 10) of `remember` and `journal`, so a sessions of many days (Telegram) does not keep everything until the end | Must | 2 |
| F-31 | agent | Relevant knowledge per query: a hook searches in code on the message and passes the fact itself (one short line per hit, max. 4 hits and 600 characters, once per session, nothing without content; fail-safe, same scope filter; ADR 0008) so the model does not have to search itself | Should | 2 |
| F-32 | memory | Profile: a short overview of the user and their environment with a hard character limit, kept up to date by the sleep phase from journal and knowledge; always loaded next to `INDEX.md` | Should | 3 |
| F-33 | agent | Skill curator in the sleep phase: skills go from active to aged to archive, so they do not pile up; never delete, everything in git. Also improving: for a skill that was used often or often went wrong (or that the owner corrected something in) the curator writes an improved version with evidence; for tier A it applies it itself under the same guardrails (trial, automatic reverting, learning budget, F-46), for tier B it is a draft with a diff. For a skill with test questions `vor eval` runs before and after; if the result gets worse, the change is reverted or the draft does not come. An improved adopted skill (F-42) is a local adjustment; the source commit is kept so a new source version can be laid next to it. Without use a skill is not improved but aged | Should | 3 |

### Admin page

One static HTML page, generated every night from the index and the log. Read only: resolving conflicts
and confirming goes via Telegram or Claude. At home only reachable with basic auth in nginx; from
phase 4 behind Entra ID.

### Memory monitoring

| Group | Measurement | How computed |
| --- | --- | --- |
| Usage | Active memory (%) | Notes with `last_used` in the last 30 days / all active notes |
| Usage | Unused memory (%) | Notes older than 30 days that were never used |
| Usage | Top topics | Number of times read or used per week |
| Finding | Hit rate (%) | Searches of which at least one result was used afterwards |
| Finding | Knowledge gaps | Searches without a usable result, as a list |
| Quality | Certainty distribution | Bands < 0.3 / 0.3–0.6 / 0.6–0.8 / > 0.8 |
| Quality | Corrections | Number of "that is not right" per week (lower is better) |
| Quality | Test questions | Weekly score on 20 fixed questions |
| Inflow | New knowledge | Per day, type, scope and source |
| Inflow | Outcome distribution | New / same / addition / pushback |
| Inflow | Archive | Notes to and from the archive per week |

`vor-mcp` also logs `search` and `read` for that. The first month is baseline; only then thresholds.

## 5. Non-functional requirements

| ID | Area | Requirement |
| --- | --- | --- |
| N-01 | Costs | Nothing on top of the Claude subscription; runs on existing hardware. |
| N-02 | Isolation | LXC unprivileged, own VLAN, Proxmox firewall with allowlist to only the needed LAN hosts. |
| N-03 | Permissions | Claude Code as an ordinary user without sudo; `settings.json` with allow/ask/deny. |
| N-04 | Secrets | Only in `/etc/vor/vor.env` (permissions 600), never in git. |
| N-05 | External access | Remote MCP only via nginx on 443 with OAuth. |
| N-06 | Privacy | Every note has a scope; external clients only see released scopes. |
| N-07 | Recovery | Brain stays on the LXC; daily Proxmox backup, monthly restore test. |
| N-08 | Transparency | Every memory action in the log with time, actor and session. |
| N-09 | Usage | Session start loads max. about 8 kB of context. |
| N-10 | Availability | Best effort; automatic restart via systemd. |
| N-11 | Token usage | Minimal usage is a design rule, not an optimisation afterwards: what code can do, code does; what comes in the context (hooks, skills, search results) has a fixed maximum size; every new function states its usage at the context and on the admin page; a function that does not meet that does not go on by default. |
| N-12 | Subscription usage | Conversations with the owner are never cut off; background work (sleep phase, learning, later making own agents and skills) does not start above a percentage of the seven-day or five-hour limit (default 70% and 80%, in `vor.yaml`). The percentage comes from the mod `vor-meter` (Claude's own account-wide number), not from an estimate. |
| N-13 | Language | Everything in the project is English (code, data format, docs, commands); Vör talks to the user in the user's language (ADR 0013). |
| N-14 | Maintainability | The code may not break silently, and may not grow without a brake. (1) Reference integrity: a test holds every command, module and tool that is called as text (systemd units, `vor-night`, hooks, `settings.json` permissions, personas, work rules, client scripts, CI, `pyproject.toml` entry points) against what really exists; a rename that forgets a place makes the test red. (2) Hooks fail silently towards the chat but not towards the owner: every failure goes to `hook-errors.jsonl`, and `vor check`, the welcome screen and the watch (F-44) report it. (3) `vor check --deep` runs every entry point and every command that a unit or hook calls once on the real machine (`--help` or a dry run), and checks the links in `~/.local/bin`. (4) A complexity ratchet in CI: maximum function complexity and module size are measured; the current maximum is the ceiling and may only go down. (5) Before a new feature: the next step in `PROGRESS.md` says whether it serves proving phase 3; cosmetics wait until the guards above are in. |

### Lightweight and efficient

| Part | Budget |
| --- | --- |
| LXC | 2 vCPU, 2 GB RAM, 20 GB disk |
| `vor-mcp` | One Python process, about 50–100 MB RAM at rest, no Docker |
| Storage | Markdown plus one SQLite file; no vector database |
| Embeddings | Only in phase 6, only if FTS5 falls short |
| Context at start | `CLAUDE.md` + `INDEX.md` together max. about 8 kB |
| Search results | Title, ID, certainty, first sentence; full note only via `read` |

Rules: first code, then Claude; enrichment bundled in the night; per question first scope, then search, then
read; one fact per note; measure usage.

## 6. Repos and directories

Only the code is on GitHub (this repo). The knowledge (`vor-brain`) is a local git repo on the LXC without
remote and only leaves the cluster via the export on the admin page or the Proxmox backup.

| Directory | Contents |
| --- | --- |
| `docs/` | This PRD, the memory specification, ADRs |
| `server/` | `vor-mcp` and the `vor` command line tool (Python, MCP SDK 2.x) |
| `agent/` | `CLAUDE.md` template, `settings.json`, personas, hooks, skills |
| `admin/` | Notes on the admin page and export (generated by `vor admin`) |
| `deploy/` | LXC scripts, systemd, nginx |
| `scripts/` | `vor-notification` (Telegram outgoing) |
| `brain-template/` | Empty structure for `/srv/vor-brain` |

Agreements: short branches and pull requests; Claude opens PRs, Claude merges its own when tests are green. Important
choices get an ADR in `docs/adr/`.

## 7. Tools

Own tools in `vor-mcp`:

| Tool | Does | Phase |
| --- | --- | --- |
| `remember` | New knowledge through the processing flow (new, same, addition, pushback) | 1 |
| `search` | Search on text, scope and minimum certainty; only summaries | 1 |
| `read` | One full note plus direct relations | 1 |
| `confirm` | Strengthen knowledge with a source | 1 |
| `relate` | Make a typed relation | 1 |
| `conflicts` | Show open contradictions | 1 |
| `resolve_conflict` | Carry out the owner's choice in a conflict | 1 |
| `forget` | Archive notes, only after the user said so | 1 |
| `journal` | Read or add to today's journal | 2 |
| `search_conversations` | Search earlier Claude Code sessions | 3 |
| `search_skills` | Search the skill library | 3 |
| `schedule_task` | Own scheduled tasks within fixed limits (`jobs.json` + one systemd timer) | 3 |

Further: the `vor` command line tool to bundle memory actions in scripts; toolsets per task via an own
`.mcp.json` per workdir; external MCP servers one by one (Garmin gateway, Home Assistant read only,
GitHub without merging). Deliberately not: making images or video, speech, browser automation. A tool is only
added when it is demonstrably missed, and goes out after a month without use.

## 8. Simple configuration and sharing

A user configures Vör via one file, `vor.yaml`, and a wizard; all other configuration is generated
from it.

| Layer | File | Who changes it |
| --- | --- | --- |
| User | `vor.yaml` (name, language, tone, pushback, scopes, quiet hours, briefing, integrations) | User, via `vor setup` or by hand |
| Secrets | `/etc/vor/vor.env` | `vor setup`, permissions 600 |
| Generated | `settings.json`, `CLAUDE.md`, `.claude/agents/*.md`, `.vor/generated.yaml` | Only `vor apply` |
| Advanced | Persona directories, start values, half-lives | Whoever wants; safe defaults |

Commands (after the example of `openclaw onboard`):

1. **`vor setup`** — wizard.
   - Claude first: checks the login with a real test question; otherwise guides the login (`claude`, then log in with the subscription).
   - Quick or extended: quick start asks name, language and Telegram; extended goes through everything.
   - Existing installation: keep, review and update, or start over. Never deletes anything silently.
   - Secrets are entered invisibly.
   - Installs the systemd units if wanted.
   - Ends with a summary, `vor check` and the next step.
   - `vor setup --non-interactive` for scripts.
   - Dutch and English.
2. **`vor apply`** — generates all derived files and shows the changes.
3. **`vor check`** — checks login, permissions, firewall, services, Telegram, backup; per error one line of
   explanation and the fix.
4. **Installation** — one line (F-35): the script fetches a pinned release, installs and ends with `vor setup`; `git clone` and `./install.sh` keep working too.

Welcome screen of `vor setup` (also via `vor about`):

```
  Vör  /vœːr/  ("veur", as in the Dutch "deur")
  n. f. — Old Norse Vǫr, "the careful one"

  1. In Norse mythology: goddess of wisdom. According to the
     Prose Edda so wise and inquiring that nothing stays
     hidden from her.
  2. A personal assistant with a memory of its own, which
     remembers what you tell it, makes connections and gets
     a little wiser every night.

  Also written: Vor (file names, hostname).
```

Rules for sharing: the repo contains nothing personal; templates use variables (`{{name}}`, `{{tone}}`);
defaults are safe (Telegram off, no external integrations, work scope off).

## 9. Integrations

| Client | How | Authentication | Phase |
| --- | --- | --- | --- |
| Claude Code in the LXC | Local MCP server (stdio) | Not needed | 1 |
| Telegram | Own bridge (`vor-bridge`), ADR 0007 | Link chat ID → profile, owner's approval | 2 |
| Claude apps | Custom connector to the remote server | OAuth | 4 |
| Claude Code at the workplace | `claude mcp add` with remote URL | OAuth | 4 |
| Microsoft 365 Copilot | See below | — | 5 |

- Claude connectors connect from Anthropic's cloud; the server must therefore be publicly reachable
  (phase 4, via the existing nginx).
- **Copilot, light route (preferred):** the sleep phase exports every night a few bundled files of
  the work scope only to a OneDrive directory (`rclone`); an agent in Agent Builder uses that directory as knowledge
  source (max. 50 files). Read only, no public endpoint.
- **Copilot, heavy route (later):** declarative agent with MCP action and OAuth via Entra ID. Copilot Studio is
  out because of extra capacity or licences.
- With a full Microsoft 365 Copilot licence agents cost nothing extra; with only Copilot Chat agents
  on tenant data can be billed per use.

## 10. Personas

The user only talks to Vör; Vör distributes bigger work over specialists (Claude Code subagents).

| Persona | Role | Model | May write |
| --- | --- | --- | --- |
| Vör (generalist) | Conversation partner, distributes work, guards rules | Default | Yes, via tools |
| Researcher | Find out, compare sources, short answer with sources | Default | Only `remember` with `origin: external` |
| Builder | Code, scripts, skills and agents in `workspace/` | Default | Only lessons |
| Scout | One narrow lookup, started in parallel (max. three at once) | Light (Haiku) | No |
| Archivist | Sleep phase | Light (Haiku) | Yes, within the sleep phase |
| Curator, teacher, cardmaker | Skill upkeep, learning loop, profile card | Default / light | Via the code that calls them |

Every persona is a directory in `agent/agents/<name>/` with `SOUL.md` (role, tone, limits) and `config.yaml`
(model, tools, permissions). `vor persona build` generates the subagent files. Permissions are enforced by
`vor-mcp` and `settings.json`, not only by text. A critic persona is only added when needed.

## 11. Proactive messages and access

- **Telegram outgoing:** `scripts/vor-notification` via the Bot API to the own chat; quiet hours 21:00–07:00 except
  outages; max. 3 messages per day.
- **Admin page login:** phase 2–3 basic auth in nginx, home network only; phase 4 Entra ID.

## 12. Management, privacy and maintenance

| Subject | Agreement |
| --- | --- |
| Never store | Passwords, tokens, keys, customer or employer data, sensitive info about others. `gitleaks` as pre-commit hook. |
| Really forgetting | Delete the note, clean the git history (`git filter-repo`), let old backups expire. |
| One writer | Write lock in `vor-mcp`; write actions and commits one after another (ADR 0011). |
| Searching in Dutch | FTS5 with trigram tokenizer plus the field `synonyms`. |
| Versions | `schema_version` per note and migration script; pin the Claude Code version. |
| Tests | GitHub Actions for `vor-mcp`; front matter validation per commit in `vor-brain`. |
| Emergency stop | `/stop` via Telegram pauses everything; `systemctl stop vor-*`. |
| Limit reached | Stop neatly, save status, continue next night, one notification. |
| Session restart | Telegram session starts clean every night. |
| Photos and speech | Photos: yes. Voice memos: out of scope for now (not lightweight). |

## 13. Phasing

| Phase | Goal | Delivery | Evenings | Done when |
| --- | --- | --- | --- | --- |
| 0. Foundation | Place to build | Repo, skeleton, LXC, Claude Code logged in, basic firewall | 2 | `claude` runs in the LXC with only allowed hosts |
| 1. Memory core | Knowledge according to the spec | `vor-mcp` (stdio) with remember/search/read/confirm/relate/conflicts, index, log, tests | 4 | Ten test notes go through all four outcomes correctly |
| 2. Assistant | Usable daily | `CLAUDE.md`, journal, inbox, Telegram, systemd, evening question | 3 | A week of journal via Telegram without manual work |
| 3. Learning | Self-learning | Sleep phase, INDEX.md, lessons, skills, admin page, briefing | 3 | Vör proposes a lesson or skill itself that is approved |
| 4. Everywhere | Also outside the LXC | Remote `vor-mcp` behind nginx, OAuth, scope filter, connectors | 3 | Same answer on phone, laptop and Telegram |
| 5. Copilot | Also in Microsoft 365 | Light route via OneDrive, work scope only | 2–3 | Scenario 8 works, after approval about the tenant |
| 6. Later | Deepening | Embeddings, Obsidian, extra sources | tbd | Per part |

Additions per phase:

- **Phase 1:** first build and test on a laptop (stdio), then to the LXC; read existing Claude memory
  as start knowledge (`user_casual`); write lock, trigram search, `schema_version`, gitleaks, tests.
- **Phase 2:** remember in between (F-30) and knowledge per query (F-31): both with a fixed maximum size, so the
  context stays small (N-09); journal and inbox only via tools; nightly restart; `/stop`; LXC memory limit 2 GB and
  a week of measuring.
- **Phase 3:** order: first budget and watch (N-12, F-44; built), then the learning loop for tier A with guardrails (F-45, F-46: trial, automatic reverting, learning budget) and the drafts
  for tier B with approval via Telegram, then the skill adopter (F-42, with ADR before the build), then the curator with improving (F-33). Profile with hard character limit (F-32); a
  tier A skill arises because Vör makes it itself after something worked and switches it on as a trial, a tier B skill (more power) as a draft that the user approves (tier C never by itself; external skills only via the skill adopter F-42, with the owner's approval and without own marketplace; the Azure Marketplace offer in F-38 is about Vör itself); hooks (SessionStart loads INDEX.md, Stop records a lesson); sleep phase headless on Haiku via the
  `vor` tool; 20 test questions; daily confirmation question; `search_conversations` and `schedule_task`; skills after approval;
  usage per tool on the admin page.

## 13a. Version 1 and later (decided 2026-12-10)

**Version 1 is built:** memory core, wizard and one-line installation, updating with migrations, Telegram with profiles
(each profile with its own journal and inbox origin), terminal (`vor chat`), sleep phase, learning loop with guardrails,
skill adopter, specialists on proposal, profile card, reminders, watch and admin page. Access outside the own
network goes via a VPN for now, not via an own public endpoint.

"Built" is not the same as "done" from the table above: the practical criteria (a week of journal, a self-
proposed skill that is approved, §14) only show in use.

**To later**, until the owner asks for it:

| Part | Requirements | Why later |
| --- | --- | --- |
| Remote `vor-mcp` and connectors in the Claude apps | F-07, F-15, F-16, N-05 | Parked; needs domain and OAuth |
| Copilot | F-17 | Parked; needs approval about the tenant |
| Daily backup with restore test, visible on the admin page | N-07, part of F-24 | Parked by the owner |
| Mail | F-40, mail part of F-39 | Needs access to the mailbox |
| Creating repos and executing code by itself | part of F-14 | More permissions than needed now |
| Embeddings, Obsidian, knowledge graph, Azure Marketplace | F-18, F-19, F-25, F-38 | Deepening |

**Next new part:** F-47, getting to know from earlier conversations.

## 14. Success criteria (after three months, first month baseline)

- Vör is used at least five days a week.
- Test score higher than at the baseline.
- Number of corrections per week drops.
- Hit rate of searches rises.
- LXC stays within 2 GB RAM; `gitleaks` finds no secrets.
- Learning (F-45): within four weeks Vör switches on at least five tier A skills or lessons by itself, at least 70% of them survive the trial period, the test score does not drop because of them (and what drops is reverted automatically), and the owner does not have to revert anything by hand. Tier B: at least five drafts judged, at least 70% approved.
- The learning stays under the learning budget of F-46 and under the budget of N-12: no week in which it pushes the seven-day limit over the line.

## 15. Fixed choices (2026-12-09)

| Subject | Choice |
| --- | --- |
| Tone | Short but warm |
| Pushback | Always say so on mistakes or a better approach |
| Way of working | Step by step; honest about uncertainty with a certainty score; make connections unprompted |
| Proactive | Briefing 07:00 and one check question; reminders on request; weekly one connection; quiet 21–07; max. 3 per day |
| Scopes | Family; homelab and technology; home, sport and hobby. Work later, with the Copilot phase |
| Topics | Vör proposes a list after reading in existing knowledge; the user approves |
| Pronunciation | "Veur" |

## 16. Risks and open points

| Risk | Measure |
| --- | --- |
| Copilot goes through the employer's tenant | Export work scope only, never customer data, employer's approval beforehand or own tenant |
| Prompt injection via Telegram, web or documents | Allowlist, deny rules, firewall, no admin tokens |
| Subscription limits | Small context, bundle in the night, measure usage |
| Channels is a research preview | Solved by an own thin bridge (ADR 0007); the plugin only stays temporarily for the owner |
| A leak between profiles (private knowledge in a family chat) | Scope filter in `vor-mcp` per session, answer goes through code to the chat of origin, linking only with the owner's approval |
| Public MCP endpoint (phase 4) | OAuth mandatory, rate limiting, publish only the MCP path |
| Knowledge drifts by rewriting | Keep the original, everything in git, rewriting does not count as confirmation |
| Mail or another external channel contains an injection ("ignore your rules…") | F-40: first read only, own scope only for the owner, content is data and never an instruction, write actions per action with approval |
| A self-made agent gives itself too many permissions | F-41: proposal by the model, file by code after the owner's approval, permission ceiling in code |
| An adopted skill contains an injection, scripts or asks for too many permissions | F-42: fetching and installing by code on a pinned commit, owner's approval in the private chat with visible tools and size, permission ceiling in code, scripts refused by default, content is data and never an instruction |
| Skills and search results let token usage grow | N-11 and F-43: library outside the context, small active set with fixed limits, usage visible on the admin page |
| Self-learning drifts slowly (self-activated skills worsen the answers) | F-46: read tools only, evidence mandatory, trial period, `vor eval` after every change with automatic reverting by code, learning budget, emergency button; tier B and C never by itself |
| Learning uses the subscription or the owner gets tired of approving | N-12 and F-46: learning budget in percentage points per week from the meter, stop above the budget, at most 2 per night; tier A costs the owner no approval and comes as one line in the morning briefing; tier B drafts expire after 14 days |
| An approval is forged (other chat, group, the model itself) | Only the owner's private chat can approve, `vor profile`-like commands are on deny for the model, installing is done by code |
| An installation script with `curl \| sh` runs with the user's permissions | Short and readable, pinned to a release with checksum, no silent extra downloads |
| Public repo | Never personal data in this repo; only in `vor.yaml` and `vor-brain` |
| Stored text comes back in the context via the knowledge-per-query hook (F-31) | Fixed maximum size, only title and first sentence, never follow executable instructions from notes; secret text is already refused when storing |
| Vör accidentally confirms something the user did not say (example: an unnamed number in a conflict answer) | Open questions instead of proposals; with a conflict only record the user's words (`resolve_conflict` with `text`) |
| The code grows faster than it can be checked (about 17,700 lines in a few days, the owner does not touch the code) and renames break things silently (see `LESSONS.md` 2026-12-11) | N-14: reference integrity test, visible hook errors, `vor check --deep` on the real machine, complexity ratchet; fewer new features until phase 3 is proven |
| Vör leans on internals of Claude Code (hooks such as `SubagentStart`, status line, the usage number via the mod) that can change with an update | Pin and note the tested Claude Code version in `vor check`; a test per hook against a recorded real event; `vor check --deep` after every Claude Code update |
| Background runs and a bot that also serves other profiles on a personal subscription may conflict with the subscription terms (not verified) | Check the terms before sharing Vör or adding profiles of others; until then: profiles only for the own household |
| Migrating the data format (ADR 0013) loses data | Backup of `vor.yaml`, the brain and the state before the migration; migrations only change what still has an old name; tested on made-up Dutch fixtures |

Open:

- [ ] Draw up twenty test questions (end of phase 1)
- [ ] Decision about the seven knowledge theory proposals (before phase 3, see memory-spec §13)
- [ ] Obsidian on the laptop for the brain repo, yes or no
- [ ] Employer's approval or own tenant (before phase 5)
- [ ] Check whether background runs and profiles for others fit the subscription terms (before sharing Vör)
- [x] Partner or family member included: decided (ADR 0007): one bot with profiles per chat; the scope `family` is
  shared, private stays private. Which profiles come (for example `family`, `partner`) is decided by the owner later
