# Lessons learned

Short lessons from building Vör. Newest on top. Per lesson: what happened, and what we do from now on.
(Command, tool and file names in older lessons are the English ones now, ADR 0013; the dates are when the lesson was learned.)

## 2026-12-13

- **A model as judge is noisy; measure it before anything leans on it.** The eval judge rejected about one good answer
  in twelve, at random, and the learning loop reverts a skill on one point of difference. Replaying the same real
  answers a few times, with some wrong ones mixed in, showed it; a preciser instruction scored 84/85.
- **One service without `Environment=PATH` and the learning agents did nothing for nights.** systemd's default path has
  no `~/.local/bin`, so `Bash(vor ...)` failed inside the night round; `claude -p` still ended well and the log said
  "nothing new learned". A test now holds every unit to the path, and each agent's answer goes to the journal. Read
  what an unattended agent answered, not only the exit code.

## 2026-12-12

- **A rule in the work rules alone did not stop the model from confirming what it stored.** After two sharper versions
  it still opened with "noted". One short line with every message (the knowledge hook) did. For behaviour that must
  hold in every answer: replay a real conversation on a throwaway brain and judge the answers, do not trust the text.
- **The MCP server runs every tool call on a worker thread, and not always the same one.** The index connection was bound
  to the thread that opened it, so a memory tool could fail at random (`SQLite objects created in a thread ...`). It
  showed up as one red run on `main` while the same code was green on the PR. The connection is now shared and the tools
  run one at a time; test from a second thread. A test that fails "sometimes" is a bug until proven otherwise.
- **CI tested only a newer Python than the install script accepts.** An f-string with the same quotes inside (allowed
  from 3.12) broke the setup wizard on 3.11 without any test noticing. CI now also runs on the oldest version that
  `install.sh` accepts; raise both together.

## 2026-12-11

- **Commands in `~/.local/bin` are links that only `install.sh` made.** After renaming `vor-melding` to `vor-notification` and `vor-nacht` to `vor-night` the links on the LXC dangled, so every Telegram message and the night round would have failed silently (found by the first real scheduled run). `vor update` now makes the links again and removes dangling ones. After a rename: run every command that a unit, hook or script calls on the real machine.
- **A subagent keeps running after its tool call returned.** Counting from `PreToolUse` to `PostToolUse` of the `Agent` tool freed the place at once (0 seconds) so the limit of three was never reached. Track the real life of a subagent with `SubagentStart` and `SubagentStop` (they carry `agent_id`). Test a hook against a real session on the target machine, not only with fake events.
- **A rename must also reach `pyproject.toml`.** The console script `vor-hook` still pointed at the old module name, so the knowledge-per-query hook crashed after the update; a hook fails silently by design, so only a manual run showed it. After renaming modules: run every entry point once, and keep a test that imports each script target.
- **A codemod that translates identifiers also translates strings that are data.** Mechanical Dutch→English renaming turned
  `"toon"` into `"show"`, `startswith("behoud")` into `"kept"`, a data key `invoer` into `"entry"`, and made Dutch words that are also
  English words invisible. Tests caught most of it, but only because the fixtures were translated too. After a codemod: run a Dutch-word
  detector over the code, grep every `startswith(`, dict key and template variable, and read the diff of semantic strings by hand.
- **A data-format migration must be tried on a copy of the real data, and be idempotent.** Make the migration change only what still has an old name,
  so running it twice (or on a new installation) changes nothing; back up `vor.yaml`, the brain and the state before; check that
  the new code can read the converted brain (search, read, sleep, apply) on a copy pulled from the live machine. Never put that
  data in the repo: fixtures stay made up.
- **The old process runs the old code during an update.** `vor update` of the old version starts the *new* code with the *old* command names
  (`migreer`, `--herstart-brug`), so a renamed command needs a hidden alias for exactly one update. Keep such aliases in one place
  (`legacy.py`) with a note when to remove them.
- **Renamed systemd units leave the old ones running.** Installing `vor-bridge.service` next to a still-active `vor-brug.service` gives two
  readers for one bot. `vor units` now disables and removes the old names first and starts the new unit if the old one was running.
  Also generated files with an old marker text (`Gegenereerd door ...`) must still be recognised, or `vor apply` never cleans them up.
- **Do not skip a test because it fails locally; make it runnable locally.** A test that broke on macOS (GNU `timeout`
  is missing) was left out, and that one tested the renamed commands: CI went red on `main`. Run the whole suite before
  merging, if needed with a shim for the missing program, and check after merging that CI on `main` is green.
- **A process's lock registry is inherited after a `fork`, the lock itself is not.** The child process thought it already had the lock
  and did not wait. The registry belongs to a process ID and starts again in a child.
- **Renaming a tool also touches what the model reads.** Work rules, personas, hooks and prompts in Python mention tools in
  backticks; the model would otherwise call a tool that no longer exists. After renaming also search for the bare names in text, and let
  a test hold the list of registered tools against the permissions and the work rules.
- **A rename of commands touches more than the parser.** Permission rules (`Bash(vor search:*)`), systemd units, `vor-night`,
  the personas, the client scripts and CI call them as text. Change them all at once with one translation table, let the old
  names work as an alias, and update the LXC first (`vor update`) before you use the client scripts on a laptop. With
  `add_argument` with two flags the first long flag determines `dest`; set `dest=` explicitly so the handlers do not change.
- **A test on concurrent readers must not demand that everything is committed.** Readers log `search` without committing, so
  `git status` may rightly show a changed log.
- **A `flock` on a new file handle also blocks your own process.** When readers (`search`) started taking the write lock
  to rebuild the index, `remember` hung itself: it holds the lock and internally calls `search`. The lock
  is now re-entrant within one thread (counter per lock file). So always test the lock with nested calls, and let a
  test hold the lock from another thread or process; within the same thread a second `write_lock` now succeeds.
- **A reader that finds the index "outdated" can catch a writer halfway.** The writer sets the signature only
  after the notes. So as a reader rebuild only under the lock and check again after waiting (ADR 0011).
- **With a revert, log and ID counter must not go back.** Both are in git; an ordinary `git revert` of a
  creation commit would free the ID and wipe the usage from the log. `vor brain revert` puts both back to the state from
  before the revert. The very first commit and merges are refused.

## 2026-12-10

- **An installation script is only tested on a clean machine.** The first real run in CI found that `vor` was not on the path
  for the new user. And check after a push that a new CI job really is in the list: it had ended up in a
  wrong file and "all green" said nothing.
- **A search-and-replace in a script that finds nothing fails silently.** Five lessons of today were in no file: the
  first script forgot to save, the later ones replaced a heading that was therefore not there, and the message and the PR did say that the
  lesson had been added. From now on: for every replacement first `assert old in text`, and after writing check with `git diff --stat`
  that every named file really changed.
- **A replaced part stays on until you switch it off.** The old Telegram plugin (from before the bridge) was still on on the LXC at
  user level. Only the bridge switched it off per call; eval, learning loop, archivist and manual sessions loaded
  it and could start reading the same bot. Now it is off in the workdir settings and on the LXC. With a replacement: also switch
  off the old one and check on the real machine (`claude plugin list`). Synchronised plugins from claude.ai also load
  along and cost context in every session.
- **What comes from outside can be a shortcut.** The skill adopter read `SKILL.md` from a cloned repo; a symlink could have pointed
  to the secrets file. With everything from elsewhere: no symlinks, refuse on a secret, never pre-approve tools
  beyond reading, and validate names from a chat or from the model before they become a path.
- **An automatic brake without memory runs in circles.** After reverting, the teacher would make the same skill the next night
  and test again. Found by running the loop with dummy data in a throwaway environment (`VOR_CONFIG` to an own
  brain, state and runtime), not by tests with fake parts. Run a new loop for real once with dummy data first.
- **The meter mod always writes to `/var/lib/vor`.** If someone changes `paths.state`, limit and skill usage no longer count,
  without an error message.
- **A test that writes to the real state directory becomes unreliable by itself.** The reminder counter wrote in
  `~/.local/state/vor/`. Tests set the state directory to `tmp_path` and switch new counters off in the test environment.
- **Reverting with `git revert` must never go through an action of the owner.** `revert` stops at the first commit
  that is not from the sleep phase and aborts a failed revert.
- **A message that promises something must have a path.** A notification named an action the model may not carry out; now they are
  commands of the bridge (code, only for the owner).

## 2026-12-09

- **A new command in `pyproject.toml` does not exist yet on an existing installation.** `vor update` reinstalls the
  package, but only `install.sh` makes the symlinks in `~/.local/bin`. A hook that called `vor-hook` thus did
  silently nothing (and that is as it should be, for a hook). From now on: put a new command in `install.sh`, and in the script that
  calls it also look next to `vor`. Smoke test on the LXC before you switch anything on.
- **A hook is a second path that fails without anyone seeing it.** Therefore: exit 0 on every error, hard
  time limit, and a measurement (`vor eval` with usage) that shows whether the thing really works.
- **A test loop that only counts successful calls hangs forever.** In the test of the Telegram loop the
  stop counter never filled because a failed `getUpdates` (conflict) did not count. Count attempts, not successes,
  and always give loop tests a hard limit.
- **One bot has one reader (`getUpdates`).** Plugin and bridge at the same time gives 409 on both. `vor-bridge.service` has
  `Conflicts=vor-agent.service` and `vor check` reports when both run.
- **A process that has secrets does not pass on its environment.** The bridge runs with the bot token in its
  environment; the Claude session it starts per message gets a clean environment (without `TELEGRAM_*`) and an
  explicit `VOR_SCOPES`, even if that was set in the bridge's environment by accident.
- **A sender name is input.** It goes in the prompt; brackets, line breaks and the separator are
  removed so nobody can forge the header `[channel · name]`.
- **What the owner has to decide you put explicitly on `deny` for the model.** A link to a profile
  (access!) must never come about through a prompt. Therefore `vor profile`, `vor setup`, `vor apply`
  and `vor update` are on deny, and sessions do not read `/var/lib/vor` and `/etc/vor` (links, token).
- **In an untrusted directory Claude Code ignores the `allow` rules from `settings.json`** (the `deny` rules
  stay valid). A new profile directory was never approved interactively, so in `claude -p` the
  memory tools were refused. The bridge therefore passes the allowed tools with `--allowedTools` (tested: works
  without trust dialog) and does not touch `~/.claude.json`.
- **Claude Code loads `CLAUDE.md` from all directories above the workdir.** A profile directory in or under the workdir of
  the owner would inherit their work rules (with all scopes). Profile directories are therefore separate from it
  (`paths.profiles`) and `vor apply` refuses a path inside it.
- **A plugin at user level runs along in every session.** The Telegram plugin belongs only in the owner's agent;
  in restricted profiles it is switched off (`enabledPlugins`), otherwise two sessions read one bot.
- **A filter must cover every read route, not just `search`.** With the scope filter knowledge first leaked along
  five other ways: the candidates of `remember`, relations in `read`, `conflicts`, the journal and `INDEX.md`
  (which the SessionStart hook read in). And a restricted session that writes rewrites `INDEX.md`; that must remain
  the full index. With such a lock first find all places where a note or title gets into the output,
  and test per place.
- **A filter must not betray what is behind it.** A note outside the filter gives the same message
  as a note that does not exist, and error messages only name the allowed scopes.
- **A question with a proposal gets "yes", and then you know nothing.** With a conflict the user said "sugar
  and milk please"; Vör confirmed the whole note, including "two sugars" that came from a test fact and not
  from the user. `resolve_conflict` confirms a note as a whole. Now: Vör asks open ("how much sugar?"), and
  only confirms what the user said (`text` with `resolve_conflict`; the old text stays in git).
- **Grey suggested input in tmux is not typed input.** Claude Code shows a suggestion for the
  next question in the input line; `tmux capture-pane` shows that as if typed. Check the
  log and the session before you say the user said something.
- **Telegram plugin (Channels) works, with three points.** (1) It runs on Bun; the systemd unit needs its own
  `PATH`. (2) Put your numeric ID directly in `~/.claude/channels/telegram/access.json` with `dmPolicy:
  allowlist`; a link code is then not needed. (3) The allowlist is read again at every message. Messages
  from before the start are still delivered (the first "hi" came in).
- **The LXC runs in UTC.** `OnCalendar=03:00` was thus 04:00 Dutch time. Put the time zone in the timer
  itself (`03:00:00 Europe/Amsterdam`); that stays right with summer time. Check: `systemd-analyze calendar`.
- **Tests for the admin work run on Linux, not on macOS.** `vor-night` uses `timeout`, which is missing on a Mac
  (one test fails locally). Run the suite on the LXC with the whole repo in the directory (the tests look for
  `agent/` and `scripts/` via the repo root), and do not put a test venv in the repo.
- **Headless (`claude -p`) refuses every Bash command outside the allow list**, so a refused `cat` does not prove
  the deny rules. Only the Read/Edit refusal of the brain is a real deny rule.
- **First real test: `vor` connected in Claude Code.** But the connectors of the claude.ai account
  (Microsoft 365, Drive, Garmin, Docs) also loaded in Vör. That clashes with "work later" and the employer's
  approval. Now off with `disableClaudeAiConnectors` and `ENABLE_CLAUDEAI_MCP_SERVERS=false` (settings and
  systemd). Integrations for Vör only come via `.mcp.json`, by decision.
- **`Write(...)` rules do nothing in Claude Code**; only `Edit(...)` applies to all file edits.
  Claude Code itself warns about it at startup.
- **`git fetch origin main` does not work in every clone.** Without a fetch refspec (as in the Claude session) there is
  no `origin/main`. Always with explicit refspec: `+refs/heads/main:refs/remotes/origin/main`.
- **After an update the process still runs the old code.** `vor update` therefore starts `vor apply` and `vor check`
  in a new process.
- **`claude setup-token` does not log in.** It gives a long-lived token for `CLAUDE_CODE_OAUTH_TOKEN` (CI,
  headless). Just logging in with the subscription goes by starting `claude`; that stores the login for
  the same user, also for `claude -p` and the systemd units.
- **Writing the runbook brought up three errors:** `htpasswd` in `/etc/vor` (700, only
  vor) was unreadable for nginx; `systemctl restart` after the sleep phase would start `vor-agent` while that was not
  set up yet, and cannot even do that as User=vor (now `+…try-restart`). Writing out a runbook step by step
  is a good review.
- **What code can do does not belong to the model.** The sleep phase was first one big assignment to the archivist.
  Now `vor sleep` computes everything and starts the archivist only if there is inbox or duplicates. Saves
  a session on the subscription every night.
- **`.gitignore` contains ".git".** A filter on the text "/.git" also throws away `.gitignore` and `.gitkeep`;
  compare on path parts.
- **Source notes do not belong in search results.** They looked like knowledge ("printer" in a URL); `search` now skips
  type `source`.
- **Big edit scripts with many separate replacements fail halfway** and then half is already committed.
  From now on first look at `git diff --stat` before the commit.
- **Tests went fine locally and wrong in CI:** `vor check` found no Claude Code in CI. From now on in tests never
  depend on what is on the machine (monkeypatch), and wait for the CI result before merging.
- **An attribute and a method with the same name (`Index.path`) clash silently.** It only showed on use
  ("PosixPath is not callable"). From now on unique names and first a smoke test with the real path.
- **MCP SDK 2.x: `call_tool` gives a `CallToolResult`**; the text is in `.content[0].text`.
- **A read tool must also refresh the index.** Manual changes were only seen after a write action.
  Now every read action checks the signature (count, size, newest mtime; cheap).
- **A source note every day for "conversation" was clutter.** What the user says now counts as source
  `conversation:YYYY-MM-DD` without a separate note.
- **Absolute paths in Claude Code permissions begin with `//`.** `Read(/srv/x/**)` is relative to the directory of
  the settings file; for an absolute path it is `Read(//srv/x/**)`.
- **A `.mcp.json` in the project directory asks for approval once.** Even with `enabledMcpjsonServers`
  `claude mcp list` shows "Pending approval" until the directory is trusted in an interactive session. Belongs to the
  installation steps.
- **Default argument `out=sys.stdout` is fixed at import.** Therefore pytest did not catch the output.
  From now on `out=None` and inside the function `out = out or sys.stdout`.
- **Times in YAML always in quotes.** YAML 1.1 reads `21:00` without quotes as a
  number (1260). The check of `vor.yaml` now says so.
- **Merging by Claude is allowed, if the owner says so.** Without an explicit assignment merging is blocked;
  since 2026-12-09 Claude merges its own PRs after green tests (via `gh api -X PUT .../pulls/<n>/merge`).
- **`gh pr create` does not work from Claude sessions (GraphQL blocked).** From now on open PRs via the
  REST API: `gh api repos/<owner>/<repo>/pulls -f title=… -f head=… -f base=main -f body=…`.
- **MCP SDK 2.x renamed FastMCP.** `from mcp.server.fastmcp import FastMCP` no longer exists; it is
  `from mcp.server.mcpserver import MCPServer`. From now on: pin the version (`mcp>=2.3,<3`) and with a
  new major first check the API.
- **Shell chains with `;` continue after an error.** An `rsync` was missing; because of a `;` in the chain it was committed
  in the wrong directory afterwards. From now on: only `&&` in chains that write or commit, and check the target path
  before `git commit`.
- **GitHub access for Claude needs the GitHub app.** A linked account does not automatically give access
  to new repos; the app (github.com/apps/claude) must be installed on the repo.
- **A public repo means: nothing personal.** Names, employer and links to private docs were taken out of the
  skeleton before the first push. Personal content belongs in `vor.yaml` (gitignored) and
  `vor-brain` (only on the LXC). From now on: before every push `grep` for personal terms.
- **Commits on the GitHub alias.** Author is `WilfredGen3e` with the noreply address, not the real name.

## 2026-12-08

- **A subscription only works in Anthropic's tools.** Third-party harnesses (such as Hermes Agent) ask for
  an API key; hence Claude Code as the base (ADR 0001).
- **Lightweight is a design choice, not an afterthought.** Markdown + SQLite, no Docker, no vector database;
  the real bottleneck is the subscription limit, not the hardware.
