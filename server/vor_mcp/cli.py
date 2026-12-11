"""vor: command-line tool. Setup (`setup`, `apply`, `check`, `about`), memory (`search`, `read`,
`rebuild`) and maintenance (`sleep`, `inbox`, `duplicates`, `merge`, `export`, `admin`).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from . import __version__
from . import apply as apply_mod
from . import check as check_mod
from . import settings, wizard
from .config import load


def _config_path(args: argparse.Namespace) -> Path:
    return Path(args.config) if args.config else settings.default_path()


def _repo(args: argparse.Namespace) -> Path | None:
    return Path(args.repo) if getattr(args, "repo", None) else None


def cmd_status(args: argparse.Namespace) -> int:
    cfg = load(args.brain)
    print(f"vor {__version__}")
    print(f"brain: {cfg.brain} ({'present' if cfg.brain.exists() else 'missing'})")
    print(f"scopes: {', '.join(cfg.settings['scopes'])}")
    return 0


def cmd_about(args: argparse.Namespace) -> int:
    print(wizard.ABOUT)
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    try:
        inst = settings.load(_config_path(args))
        plan = apply_mod.create_plan(inst, _repo(args))
    except FileNotFoundError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    except settings.InvalidSettings as e:
        for f in e.errors:
            print(f"✗ {f}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    res = apply_mod.run_out(plan, dry=args.dry)
    apply_mod.show(res, diff=args.diff, dry=args.dry)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    return check_mod.show(check_mod.checks(_config_path(args), deep=args.deep, repo=_repo(args)))


def cmd_setup(args: argparse.Namespace) -> int:
    path = _config_path(args)
    if not args.non_interactive:
        return wizard.interactive(path, repo=_repo(args), without_claude=args.without_claude)
    values: dict = {}
    for field in ("name", "language", "timezone", "tone", "pushback"):
        if getattr(args, field):
            values[field] = getattr(args, field)
    if args.scopes:
        values["scopes"] = [k.strip() for k in args.scopes.split(",") if k.strip()]
    if args.telegram is not None:
        values.setdefault("proactive", {})["telegram"] = args.telegram == "on"
    for field in ("brain", "runtime", "env"):
        if getattr(args, field + "_path"):
            values.setdefault("paths", {})[field] = getattr(args, field + "_path")
    return wizard.not_interactive(path, values, repo=_repo(args), test_claude=args.test_claude)


def cmd_profile(args: argparse.Namespace) -> int:
    """Manage profiles: list, add, remove. Then `vor apply` for the workdirs."""
    path = _config_path(args)
    try:
        inst = settings.load(path)
    except (FileNotFoundError, settings.InvalidSettings) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    profiles = inst["profiles"]
    if args.action == "list":
        print(f"me: {inst['name']} (all scopes: {', '.join(inst['scopes'])})")
        for k, p in profiles.items():
            print(f"{k}: {p['name']} (scopes: {', '.join(p['scopes'])})")
        return 0
    if args.action == "add":
        profiles[args.key] = {"name": args.name, "scopes": [k.strip() for k in args.scopes.split(",") if k.strip()]}
        for field in ("tone", "language", "about"):
            if getattr(args, field):
                profiles[args.key][field] = getattr(args, field)
    else:
        if args.key not in profiles:
            print(f"✗ profile '{args.key}' does not exist", file=sys.stderr)
            return 2
        del profiles[args.key]
    try:
        settings.save(inst, path)
    except settings.InvalidSettings as e:
        for f in e.errors:
            print(f"✗ {f}", file=sys.stderr)
        return 2
    print("Saved. Run `vor apply` to create or clean up the profile's workdir.")
    return 0


def cmd_link(args: argparse.Namespace) -> int:
    """Link chats to profiles. Only whoever is on the LXC (the owner) can do this."""
    from .linking import LinkError, Links

    try:
        inst = settings.load(_config_path(args))
    except (FileNotFoundError, settings.InvalidSettings) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    k = Links(inst["paths"]["state"], inst["profiles"].keys())
    try:
        if args.action == "link":
            v = k.open_window(args.profile, minutes=args.minutes)
            print(f"Link window for '{args.profile}' is open until {v['until']}.")
            print("Have the new chat send the bot a message now (a group: add the bot and write something).")
            print("Then you see the code with `vor profile links`; approve with `vor profile approve <code>`.")
            print("Note: in a group everyone in it can use Vör with this profile.")
        elif args.action == "approve":
            r = k.approve(args.code)
            print(f"Linked: {r['key']} ({r['label']}) → {r['profile']}")
        elif args.action == "reject":
            r = k.reject()
            print("Refused." if r["key"] else "Nobody was waiting; the link window is closed.")
        elif args.action == "link-direct":
            channel, _, id_ = args.chat.partition(":")
            r = k.link_direct(args.profile, channel, id_, args.label or "")
            print(f"Linked: {r['key']} → {r['profile']}")
        elif args.action == "unlink":
            print("Unlinked: " + ", ".join(k.unlinking(args.what)))
        else:  # links
            o = k.overview()
            for key, kp in sorted(o["links"].items(), key=lambda x: (x[1]["profile"], x[0])):
                print(f"{kp['profile']}: {key}  {kp.get('label', '')}".rstrip())
            if not o["links"]:
                print("No chats linked yet.")
            if o["window"]:
                print(f"Link window for '{o['window']['profile']}' open until {o['window']['until']}")
            if o["waiting"]:
                w = o["waiting"]
                print(f"Waiting for approval: {w['label']} ({w['key']}) for '{w['profile']}', code {w['code']}")
    except LinkError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    return 0


def cmd_bridge(args: argparse.Namespace) -> int:
    """`vor bridge start` runs the bridge with Telegram; `vor bridge simulate` sends a message through it without Telegram."""
    from .bridge import Message, Bridge, ClaudeRunner
    from .linking import Links

    try:
        inst = settings.load(_config_path(args))
    except (FileNotFoundError, settings.InvalidSettings) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    bridge = Bridge(inst, Links(inst["paths"]["state"], inst["profiles"].keys()), ClaudeRunner())
    if args.action == "start":
        import signal
        import threading

        from .telegram import TelegramApi, TelegramBridge

        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            print("✗ TELEGRAM_BOT_TOKEN is missing (put it in vor.env)", file=sys.stderr)
            return 2
        stop = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
        TelegramBridge(TelegramApi(token), bridge).run(stop)
        return 0
    channel, _, id_ = args.chat.partition(":")
    b = Message(channel, id_, " ".join(args.text), sender=args.name, chat_type="group" if args.group else "private",
                label=args.label or args.name)
    answers = bridge.process(b)
    for a in answers:
        print(f"→ {a.channel}:{a.chat_id}\n{a.text}\n")
    if not answers:
        print("(no answer: unknown chat, paused or nothing to say)")
    return 0


def cmd_persona_build(args: argparse.Namespace) -> int:
    """Separate persona build (for development); `vor apply` does this too."""
    target = Path(args.out)
    target.mkdir(parents=True, exist_ok=True)
    made = apply_mod.personas(Path(args.agents))
    for name, text in made.items():
        (target / name).write_text(text, encoding="utf-8")
    print(f"{len(made)} persona(s) generated in {target}")
    return 0


def _memory(args: argparse.Namespace):
    from .memory import Memory
    from .server import scopes_out_environment

    return Memory(args.brain or _brain_out_config(args), scopes=scopes_out_environment(),
                    profile=os.environ.get("VOR_PROFILE"))


def _brain_out_config(args: argparse.Namespace) -> str | None:
    try:
        return settings.load(_config_path(args))["paths"]["brain"]
    except (FileNotFoundError, settings.InvalidSettings):
        return None


def _json(out: dict) -> None:
    import json

    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


def cmd_rebuild(args: argparse.Namespace) -> int:
    from .memory import MemoryFault

    try:
        out = _memory(args).rebuild()
    except MemoryFault as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    print(f"Index rebuilt: {out['notes']} notes.")
    for p in out["problems"]:
        print(f"  ! {p}")
    return 1 if out["problems"] else 0


def cmd_brain(args: argparse.Namespace) -> int:
    from . import git_brain
    from .memory import MemoryFault

    try:
        g = _memory(args)
        if args.action == "log":
            rows = git_brain.history(g.brain, n=args.n, search=args.search)
            if args.json:
                _json({"commits": rows})
            for r in rows if not args.json else []:
                print(f"{r['commit']}  {r['time'][:16].replace('T', ' ')}  {r['topic']}")
            return 0
        if not args.commit:
            print("✗ give the commit: vor brain revert <commit> (see `vor brain log`)", file=sys.stderr)
            return 2
        r = g.revert(args.commit, dry=args.dry_run)
    except (MemoryFault, git_brain.GitError) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(f"Would revert: {r['commit']}  {r['topic']}")
    else:
        print(f"✓ Reverted: {r['commit']}  {r['topic']}")
        for p in r["problems"]:
            print(f"  ! {p}")
    return 0


def cmd_index_text(args: argparse.Namespace) -> int:
    """Print the index that belongs to the scopes of this session (VOR_SCOPES); for the SessionStart hook."""
    from .memory import MemoryFault
    from .index_md import create_index_md

    try:
        g = _memory(args)
    except MemoryFault as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    print(create_index_md(g, g.scopes), end="")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    from .memory import MemoryFault

    try:
        out = _memory(args).search(" ".join(args.query), scope=args.scope, max_=args.max)
    except MemoryFault as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    for t in out["hits"]:
        z = f" ({t['certainty']:.2f})" if "certainty" in t else ""
        print(f"{t['id']}{z}  {t['title']}")
    if not out["hits"]:
        print("Nothing found.")
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    from .memory import MemoryFault

    try:
        _json(_memory(args).read(args.id))
    except MemoryFault as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    return 0


def _admin_dir(args: argparse.Namespace) -> Path:
    if getattr(args, "out", None):
        return Path(args.out)
    try:
        return Path(settings.load(_config_path(args))["paths"]["admin"])
    except (FileNotFoundError, settings.InvalidSettings):
        return Path(settings.DEFAULT["paths"]["admin"])


def _with_memory(fn):
    """Run fn(memory, args); memory errors become one line on stderr."""

    def wrapper(args: argparse.Namespace) -> int:
        from .memory import MemoryFault

        try:
            g = _memory(args)
        except MemoryFault as e:
            print(f"✗ {e}", file=sys.stderr)
            return 2
        try:
            return fn(g, args)
        except MemoryFault as e:
            print(f"✗ {e}", file=sys.stderr)
            return 2
        finally:
            g.close()

    return wrapper


@_with_memory
def cmd_sleep_phase(g, args: argparse.Namespace) -> int:
    from . import maintenance

    out = maintenance.sleep_phase(g)
    if args.json:
        _json(out)
    else:
        print(f"Sleep phase {out['date']}: {len(out['archived'])} archived, "
              f"usage updated {out['usage_updated']} times.")
        print("Work for the archivist: " + ", ".join(f"{k} {v}" for k, v in out["work"].items()))
    return 0


@_with_memory
def cmd_export(g, args: argparse.Namespace) -> int:
    from .export import create_export

    path = create_export(g.brain, _admin_dir(args) / "export")
    print(f"Export: {path}")
    return 0


@_with_memory
def cmd_admin(g, args: argparse.Namespace) -> int:
    from . import learn
    from .admin import write_admin

    try:
        learning = learn.overview(settings.load(_config_path(args)))
    except Exception:  # noqa: BLE001 - the admin page must also work without vor.yaml or with a broken evals folder
        learning = None
    path = write_admin(g, _admin_dir(args), learning=learning)
    print(f"Admin page: {path}")
    return 0


@_with_memory
def cmd_inbox(g, args: argparse.Namespace) -> int:
    from . import maintenance

    if args.action == "done":
        _json(maintenance.inbox_processed(g, args.file, args.ids))
    elif args.action == "write":
        parts = ([args.file] if args.file else []) + list(args.text)
        _json(maintenance.inbox_write(g, " ".join(parts), source="cli"))
    else:
        items = maintenance.inbox_items(g)
        if args.json:
            _json({"inbox": items})
        else:
            for item in items:
                print(f"{item['file']}: {item['text'][:100]}")
            if not items:
                print("Inbox is empty.")
    return 0


@_with_memory
def cmd_conflicten(g, args: argparse.Namespace) -> int:
    """Show open pushback. You resolve it in a conversation: Vör asks which version is right."""
    out = g.conflicts()
    if args.json:
        _json(out)
        return 0
    for c in out["conflicts"]:
        print(f"{c['old']['id']}  {c['old']['first_sentence']}\n{c['new']['id']}  {c['new']['first_sentence']}\n")
    print(f"{out['count']} open. Resolve in a conversation, for example: \"which contradictions do you have?\""
          if out["count"] else "No contradicting notes.")
    return 0


@_with_memory
def cmd_duplicates(g, args: argparse.Namespace) -> int:
    from . import maintenance

    _json({"duplicates": maintenance.duplicates(g)})
    return 0


@_with_memory
def cmd_merge(g, args: argparse.Namespace) -> int:
    from . import maintenance

    _json(maintenance.add_together(g, args.keep, args.drop))
    return 0


@_with_memory
def cmd_forget(g, args: argparse.Namespace) -> int:
    _json(g.forget(args.id, args.reason))
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    import subprocess

    from . import update

    repo = _repo(args) or apply_mod.repo_dir()
    if args.check:
        s = update.check(repo)
        if s.error:
            print(f"✗ check failed: {s.error}", file=sys.stderr)
            return 2
        print(f"Current version: {s.version.text}")
        if s.behind:
            print(f"Update available: {s.behind} change(s) on GitHub.")
            for title in s.new:
                print(f"  - {title}")
            print("Update with: vor update")
        else:
            print("You have the latest version.")
        return 0
    try:
        res = update.back(repo) if args.back else update.work_update(repo)
    except update.UpdateError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    if res.from_id == res.to_id:
        print(f"You have the latest version ({res.to_id}).")
        return 0
    print(f"{'Restored' if args.back else 'Updated'}: {res.from_id} → {res.to_id}")
    for title in res.titles:
        print(f"  - {title}")
    if args.back:
        from . import migrations

        if migrations.run_back():
            print("  vor.yaml from before the migration restored")
    # Migrations, apply and check in a new process: this process still runs the old code.
    extra = ["--config", args.config] if args.config else []
    code = 0
    steps = [["apply"], ["units", "--restart-bridge"], ["check"]]
    if not args.back:
        steps.insert(0, ["migrate"])
    for step in steps:
        print(f"\nvor {step[0]}:")
        code |= subprocess.run([sys.executable, "-m", "vor_mcp.cli", *extra, *step]).returncode
    if res.root_actions:
        print("\nAlso changed, needs root:")
        for action in res.root_actions:
            print(f"  → {action}")
    print("\nBack to the previous version with: vor update --back" if not args.back else "")
    return code


def cmd_migrate(args: argparse.Namespace) -> int:
    from . import migrations

    try:
        done = migrations.migrate(_config_path(args))
    except (migrations.MigrationError, OSError, ValueError) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    for blurb in done:
        print(f"✓ {blurb}")
    if not done:
        print("nothing to convert")
    return 0


def cmd_units(args: argparse.Namespace) -> int:
    from . import units

    inst = settings.load(_config_path(args))
    repo = _repo(args) or apply_mod.repo_dir()
    res = units.sync(repo, Path(inst["paths"]["runtime"]), restart_bridge=args.restart_bridge)
    if not res.changed:
        print("systemd units: already up to date")
        if res.restart:
            print(f"  restarted: {', '.join(res.restart)}")
        return 0
    if res.error:
        print(f"✗ {res.error}", file=sys.stderr)
        return 1
    if res.manual:
        print("! systemd units have changed and passwordless sudo is not available; as root:")
        for c in res.manual:
            print(f"  → {c}")
        return 0
    print(f"✓ systemd units updated: {', '.join(res.changed)}")
    if res.retired:
        print(f"  removed (old names): {', '.join(res.retired)}")
    if res.enabled:
        print(f"  enabled: {', '.join(res.enabled)}")
    if res.restart:
        print(f"  restarted: {', '.join(res.restart)}")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    from . import watch

    inst = settings.load(_config_path(args))
    if args.may_background:
        may, reason = watch.may_background(inst)
        print(reason)
        return 0 if may else 1
    if not args.dry and inst["proactive"]["telegram"]:
        from . import tasks

        for text in tasks.deliver(inst, watch.send_reminder):
            print(f"reminder sent: {text}")
    watch.watch(inst, dry=args.dry)
    return 0


def cmd_subagent(args: argparse.Namespace) -> int:
    """Hook for the `Agent` tool of Claude Code: JSON on stdin; exit 2 with a message on stderr refuses the call."""
    from . import subagents, watch

    try:
        event = json.load(sys.stdin)
        inst = settings.load(_config_path(args))
        if args.action == "gate":
            allowed, message = subagents.gate(inst, event, lambda: watch.may_background(inst))
            if not allowed:
                print(message, file=sys.stderr)
                return 2
        elif args.action == "start":
            subagents.start(inst, event)
        else:
            subagents.done(inst, event)
    except Exception:  # noqa: BLE001 - a hook must never break a conversation: on an error the call goes ahead
        return 0
    return 0


def cmd_task_run(args: argparse.Namespace) -> int:
    """Carry out the scheduled runs that are due (its own unit: a Claude session takes minutes and memory)."""
    from . import task_run, tasks, watch

    inst = settings.load(_config_path(args))
    if not inst["proactive"]["telegram"]:
        return 0
    for line in tasks.run_due(inst, lambda text: task_run.execute(inst, text), watch.send_reminder,
                              lambda: watch.may_background(inst)):
        print(f"task run: {line}")
    return 0


def cmd_learn_budget(args: argparse.Namespace) -> int:
    from . import learn_budget

    inst = settings.load(_config_path(args))
    state = inst["paths"]["state"]
    if args.action == "start":
        learn_budget.start(state, args.task or "unknown", args.kind)
    elif args.action == "stop":
        r = learn_budget.stop(state)
        print("nothing was running" if r is None else f"booked: {r['task']} {'unknown' if r['points'] is None else str(r['points']) + ' points'}")
    elif args.action == "allowed":
        may, reason = learn_budget.may_learning(inst)
        print(reason)
        return 0 if may else 1
    else:
        print(learn_budget.overview(inst))
    return 0


def cmd_skill(args: argparse.Namespace) -> int:
    from . import skills

    inst = settings.load(_config_path(args))
    if args.action in ("create", "improve") and os.environ.get("VOR_LEARN_LOOP") != "1":
        print("✗ making and improving skills is only possible in the learning loop (`vor learn`), with an eval and rollback", file=sys.stderr)
        return 1
    try:
        if args.action == "list":
            for kind in ("active", "drafts", "archive"):
                for s in skills.items(inst, kind):
                    extra = f", trial until {s['trial_until'][:10]}" if s.get("trial_until") else ""
                    print(f"{kind:<9} {s['name']}  (tier {s.get('tier', '?')}{extra})")
        elif args.action == "create":
            text = sys.stdin.read()
            res = skills.create(inst, args.name, args.description, text, args.evidence or [], args.tool or [])
            print(f"✓ {args.name}: {res}")
        elif args.action == "adopt":
            r = skills.adopt_url(inst, args.name or "", args.path or "")
            print(f"✓ {r['name']} is ready as a draft (verdict: {r['verdict']}, {r['chars']} characters, tools: "
                  f"{', '.join(r['tools']) or 'no'})")
            for b in r["findings"]:
                print(f"  ! {b}")
            print(f"Send /view {r['name']} to read it, /approve {r['name']} to activate it or /archive {r['name']} to drop it.")
        elif args.action == "show":
            path = skills.skill_store(inst) / "active" / skills.valid_name(args.name or "") / "SKILL.md"
            print(path.read_text(encoding="utf-8") if path.is_file() else "not active")
        elif args.action == "improve":
            skills.improve(inst, args.name, sys.stdin.read(), args.reason or "", args.evidence or [], args.description)
            print(f"✓ {args.name} improved (trial again)")
        elif args.action == "approve":
            skills.approve(inst, args.name)
            print(f"✓ {args.name} is active")
        elif args.action == "keep":
            skills.keep(inst, args.name)
            print(f"✓ {args.name} stays")
        elif args.action == "archive":
            skills.archive(inst, args.name, args.reason or "on request")
            print(f"✓ {args.name} moved to the archive")
        elif args.action == "use":
            print("usage counted: " + (", ".join(f"{k} +{v}" for k, v in skills.process_usage(inst).items()) or "nothing new"))
        elif args.action == "expire":
            drop = skills.decay(inst)
            print("to the archive: " + (", ".join(drop) if drop else "nothing"))
        elif args.action == "revert":
            r = skills.revert(inst)
            print(f"reverted: {r}" if r else "nothing to revert")
        else:
            print("active synchronised: " + (", ".join(skills.sync(inst)) or "none"))
    except skills.SkillError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


def cmd_learn(args: argparse.Namespace) -> int:
    from . import learn

    inst = settings.load(_config_path(args))
    learn.run_real(inst)
    return 0


def cmd_briefing(args: argparse.Namespace) -> int:
    from . import proactive
    from .memory import Memory

    inst = settings.load(_config_path(args))
    if not inst["proactive"]["telegram"]:
        print("proactive.telegram is off")
        return 0
    g = Memory(inst["paths"]["brain"], scopes=None)
    try:
        proactive.briefing(inst, g)
    finally:
        g.close()
    return 0


def cmd_evening_question(args: argparse.Namespace) -> int:
    from . import proactive

    inst = settings.load(_config_path(args))
    if not inst["proactive"]["telegram"]:
        print("proactive.telegram is off")
        return 0
    proactive.evening_question(inst)
    return 0


def cmd_brain_reset(args: argparse.Namespace) -> int:
    from . import reset

    inst = settings.load(_config_path(args))
    repo = _repo(args) or apply_mod.repo_dir()
    brain = inst["paths"]["brain"]
    if args.confirm != "erase-all":
        print(f"This erases ALL notes, the journal and the history in {brain} and starts over with an empty brain.\n"
              "A backup first goes into <state>/brain-backups/.\n"
              "To continue: vor brain-reset --confirm erase-all", file=sys.stderr)
        return 1
    try:
        out = reset.reset(inst, repo, also_sessions=args.also_sessions)
    except reset.ResetError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    print(f"✓ empty brain; backup: {out['backup']}" + (f"; also erased: {', '.join(out['also_erased'])}" if out["also_erased"] else ""))
    print("Now run: vor apply")
    return 0


@_with_memory
def cmd_card(g, args: argparse.Namespace) -> int:
    from . import card

    if args.action == "show":
        text, time = card.read(g.brain)
        print(text or "There is no profile card yet.")
    elif args.action == "needed":
        yes, reason = card.needed(g)
        print(reason)
        return 0 if yes else 1
    elif args.action == "clear":
        print("✓ erased" if card.clear(g.brain) else "There was no card.")
    else:
        if os.environ.get("VOR_LEARN_LOOP") != "1":
            print("✗ writing the card is only possible in the learning loop (`vor learn`)", file=sys.stderr)
            return 1
        try:
            card.write(g.brain, sys.stdin.read())
        except card.CardError as e:
            print(f"✗ {e}", file=sys.stderr)
            return 1
        print("✓ card updated")
    return 0


def cmd_specialist(args: argparse.Namespace) -> int:
    from . import specialists

    inst = settings.load(_config_path(args))
    try:
        if args.action == "propose":
            r = specialists.proposal(inst, args.name, args.description or "", sys.stdin.read(), args.tool or [], args.model)
            print(f"✓ proposal {r['name']} ({r['model']}, tools: {', '.join(r['tools'])}"
                  + (f"; note: {', '.join(r['risk'])}" if r["risk"] else "") + ")")
            print(f"Send /agent-approve {r['name']} to activate it or /agent-archive {r['name']} to drop it.")
        elif args.action == "list":
            for kind in ("drafts", "active"):
                for n in specialists.items(inst, kind):
                    print(f"{kind:<9} {n}")
        elif args.action == "approve":
            specialists.approve(inst, args.name)
            print(f"✓ {args.name} is active")
        elif args.action == "archive":
            specialists.archive(inst, args.name)
            print(f"✓ {args.name} is in the archive")
    except specialists.SpecialistError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from . import evals, update
    from .bridge import ClaudeRunner
    from .memory import MemoryFault

    inst = settings.load(_config_path(args))
    try:
        if args.action == "new":
            print(f"Example created: {evals.create_example(inst)}\nAdjust it with your own questions.")
            return 0
        if args.action == "results":
            return evals.outcome(inst)
        questions = evals.select(evals.read_questions(inst), args.query)
        if args.action == "list":
            for v in questions:
                print(f"{v.nr:>2}. {v.query}" + (f"  [{v.note}]" if v.note else ""))
            return 0
        repo = _repo(args) or apply_mod.repo_dir()
        version = update.current_version(repo).commit
        if args.action == "search":
            rows = evals.measure_searching(_memory(args), questions)
            for r in rows:
                text = "no note given" if r["skipped"] else (
                    f"{r['note']} at position {r['rank']}" if r["rank"] else f"{r['note']} NOT in the best 10")
                print(f"{r['nr']:>2}. {r['query']}  → {text}")
            path = evals.store(inst, "search", rows, version, label=args.label)
            print(f"\n{evals.score({'mode': 'search', 'questions': rows})}  (saved: {path.name})")
            return 0
        # run
        def show(r):
            print(f"question {r['nr']} asked ({r['duration']} s)", file=sys.stderr)

        rows = evals.set_questions(inst, questions, ClaudeRunner(), log=show)
        if not args.without_verdict:
            evals.verdict_questions(rows)
        path = evals.store(inst, "run", rows, version, label=args.label)
        print(f"\n{evals.score({'mode': 'run', 'questions': rows})}  (saved: {path.name})")
        return 0
    except (evals.EvalError, MemoryFault) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2


def cmd_not_ready(args: argparse.Namespace) -> int:
    print(f"'{args.command}' is not implemented yet.", file=sys.stderr)
    return 2


def chat_instruction(inst: dict, extra: list[str], environment: dict) -> tuple[str, list[str], dict, str]:
    """What `vor chat` starts: Claude Code in Vör's workdir, with the same environment as the bridge and the night round."""
    runtime = Path(inst["paths"]["runtime"])
    if not (runtime / "CLAUDE.md").exists():
        raise FileNotFoundError(f"{runtime} is not prepared yet; first run: vor apply")
    claude = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
    if not Path(claude).exists():
        raise FileNotFoundError("Claude Code not found; install it first for this user")
    env = dict(environment)
    env["VOR_BRAIN"] = inst["paths"]["brain"]
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    env["PATH"] = f"{Path.home() / '.local' / 'bin'}:{env.get('PATH', '')}"
    meter = runtime / "mods" / "vor-meter"
    if meter.is_dir():
        env["CLAUDE_CODE_PLUGIN_DIRS"] = str(meter)
    return claude, [claude, *extra], env, str(runtime)


def cmd_chat(args: argparse.Namespace) -> int:
    """Talk to Vör in the terminal."""
    try:
        inst = settings.load(_config_path(args))
        claude, argv, env, runtime = chat_instruction(inst, args.claude_options, os.environ)
    except (FileNotFoundError, settings.InvalidSettings) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    os.chdir(runtime)
    if sys.stdout.isatty() and not ({"-p", "--print"} & set(args.claude_options)):
        try:
            from . import terminal

            terminal.intro()
            print(terminal.banner(inst, colour=terminal.use_colour()))
        except Exception:  # noqa: BLE001 - the welcome screen must never block the chat
            pass
    os.execve(claude, argv, env)


def cmd_statusline(args: argparse.Namespace) -> int:
    """One line for the status bar of Claude Code (it passes JSON on stdin that we do not need)."""
    from . import terminal

    try:
        inst = settings.load(_config_path(args))
        print(terminal.status_line(inst, colour=True))
    except Exception:  # noqa: BLE001
        print("🧠 Vör")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vor", description="Vör: personal assistant with its own memory")
    p.add_argument("--version", action="version", version=f"vor {__version__}")
    p.add_argument("--brain", help="path to vor-brain (default $VOR_BRAIN or /srv/vor-brain)")
    p.add_argument("--config", help="path to vor.yaml (default $VOR_CONFIG or vor.yaml in the repo)")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    sub.add_parser("status", help="short status").set_defaults(func=cmd_status)
    sub.add_parser("about", help="what is Vör?").set_defaults(func=cmd_about)
    sub.add_parser("migrate", aliases=["migreer"], help="convert vor.yaml and brain to the current version (vor update does this itself)").set_defaults(
        func=cmd_migrate)
    pt = sub.add_parser("chat", help="talk to Vör in this terminal (options after it go to claude, e.g. -c)")
    pt.set_defaults(func=cmd_chat)

    s = sub.add_parser("setup", help="wizard: test Claude, configure, apply and check")
    s.add_argument("--repo", help=argparse.SUPPRESS)
    s.add_argument("--skip-claude", dest="without_claude", action="store_true", help="skip the Claude test")
    s.add_argument("--non-interactive", action="store_true", help="no questions; for scripts")
    s.add_argument("--test-claude", action="store_true", help="(non-interactive) test the Claude login")
    s.add_argument("--name", dest="name")
    s.add_argument("--language", dest="language")
    s.add_argument("--timezone", dest="timezone", help="e.g. Europe/Amsterdam")
    s.add_argument("--tone", dest="tone", choices=settings.TONE_OPTIONS)
    s.add_argument("--pushback", dest="pushback", choices=settings.PUSHBACK_OPTIONS)
    s.add_argument("--scopes", help="comma-separated, e.g. family,homelab")
    s.add_argument("--telegram", choices=["on", "off"])
    s.add_argument("--brain-path", dest="brain_path")
    s.add_argument("--runtime-path", dest="runtime_path")
    s.add_argument("--env-path", dest="env_path")
    s.set_defaults(func=cmd_setup)

    a = sub.add_parser("apply", help="generate Vör's workdir from vor.yaml")
    a.add_argument("--repo", help=argparse.SUPPRESS)
    a.add_argument("--dry-run", dest="dry", action="store_true", help="only show what would change")
    a.add_argument("--diff", action="store_true", help="show the changes per file")
    a.set_defaults(func=cmd_apply)

    c = sub.add_parser("check", help="check the installation")
    c.add_argument("--repo", help=argparse.SUPPRESS)
    c.add_argument("--deep", dest="deep", action="store_true", help="also test the Claude login with a real question")
    c.set_defaults(func=cmd_check)

    persona = sub.add_parser("persona", help="personas").add_subparsers(dest="action", required=True)
    build = persona.add_parser("build")
    build.add_argument("--agents", default="agent/agents")
    build.add_argument("--out", dest="out", default=".claude/agents")
    build.set_defaults(func=cmd_persona_build)

    pr = sub.add_parser("profile", help="profiles: who sees which scopes").add_subparsers(dest="action", required=True)
    pr.add_parser("list").set_defaults(func=cmd_profile)
    pt = pr.add_parser("add")
    pt.add_argument("key", help="short name, e.g. family")
    pt.add_argument("--name", dest="name", required=True, help="how Vör addresses this profile")
    pt.add_argument("--scopes", required=True, help="comma-separated, from your scopes")
    pt.add_argument("--tone", dest="tone")
    pt.add_argument("--language", dest="language")
    pt.add_argument("--about", dest="about")
    pt.set_defaults(func=cmd_profile)
    pv = pr.add_parser("remove")
    pv.add_argument("key")
    pv.set_defaults(func=cmd_profile)
    pk = pr.add_parser("link", help="open a link window: a new chat gets linked to this profile")
    pk.add_argument("profile")
    pk.add_argument("--minutes", dest="minutes", type=int, default=10)
    pk.set_defaults(func=cmd_link)
    pa = pr.add_parser("approve", help="approve the waiting chat with the code")
    pa.add_argument("code")
    pa.set_defaults(func=cmd_link)
    pr.add_parser("reject", help="refuse the waiting chat").set_defaults(func=cmd_link)
    pd = pr.add_parser("link-direct", help="link a chat without a link window, e.g. telegram:123")
    pd.add_argument("profile")
    pd.add_argument("chat")
    pd.add_argument("--label")
    pd.set_defaults(func=cmd_link)
    pl = pr.add_parser("unlink", help="unlink a chat (telegram:123) or all chats of a profile")
    pl.add_argument("what")
    pl.set_defaults(func=cmd_link)
    pr.add_parser("links", help="which chats belong to which profile").set_defaults(func=cmd_link)

    br = sub.add_parser("bridge", help="the bridge between chats and profiles").add_subparsers(dest="action", required=True)
    br.add_parser("start", help="run the bridge: fetch and answer Telegram (for the systemd service)").set_defaults(
        func=cmd_bridge)
    bs = br.add_parser("simulate", help="send a message through the bridge without Telegram (for testing)")
    bs.add_argument("chat", help="e.g. telegram:123")
    bs.add_argument("text", nargs="+")
    bs.add_argument("--name", dest="name", default="Test")
    bs.add_argument("--label")
    bs.add_argument("--group", dest="group", action="store_true")
    bs.set_defaults(func=cmd_bridge)

    sub.add_parser("rebuild", help="rebuild the search index from the notes").set_defaults(func=cmd_rebuild)
    sub.add_parser("index-text", help="print the index for the scopes of this session (VOR_SCOPES)").set_defaults(
        func=cmd_index_text)
    z = sub.add_parser("search", help="search the memory")
    z.add_argument("query", nargs="+")
    z.add_argument("--scope")
    z.add_argument("--max", type=int, default=10)
    z.set_defaults(func=cmd_search)
    le = sub.add_parser("read", help="read one note")
    le.add_argument("id")
    le.set_defaults(func=cmd_read)

    br = sub.add_parser("brain", help="view the history of the brain or revert a commit")
    br.add_argument("action", choices=["log", "revert"])
    br.add_argument("commit", nargs="?", help="(revert) commit from `vor brain log`")
    br.add_argument("-n", type=int, default=20, help="(log) number of commits")
    br.add_argument("--search", dest="search", help="(log) only commits with this text in the message, e.g. sleep")
    br.add_argument("--dry-run", action="store_true", help="(revert) only show what would be reverted")
    br.add_argument("--json", action="store_true")
    br.set_defaults(func=cmd_brain)

    sf = sub.add_parser("sleep", help="nightly maintenance (archive, usage, INDEX.md) and work list")
    sf.add_argument("--json", action="store_true", help="full work list as JSON (for the archivist)")
    sf.set_defaults(func=cmd_sleep_phase)
    for name, function, explanation in (("export", cmd_export, "make a .tar.gz of the brain (last seven)"),
                                  ("admin", cmd_admin, "make the admin page")):
        s2 = sub.add_parser(name, help=explanation if name == "admin" else [])
        s2.add_argument("--out", dest="out", help="folder for admin page and exports (default paths.admin)")
        s2.set_defaults(func=function)
    ib = sub.add_parser("inbox", help="view the inbox or mark a message as processed")
    ib.add_argument("action", nargs="?", default="list", choices=["list", "write", "done"])
    ib.add_argument("file", nargs="?", help="(processed) file name from the inbox")
    ib.add_argument("text", nargs="*", help="(write) text")
    ib.add_argument("--ids", nargs="*", help="(processed) IDs that came out of it")
    ib.add_argument("--json", action="store_true")
    ib.set_defaults(func=cmd_inbox)
    up = sub.add_parser("update", help="update Vör from GitHub (fast-forward on main only)")
    up.add_argument("--repo", help=argparse.SUPPRESS)
    group = up.add_mutually_exclusive_group()
    group.add_argument("--check", dest="check", action="store_true", help="only check whether there is an update")
    group.add_argument("--back", dest="back", action="store_true", help="back to the version from before the latest update")
    up.set_defaults(func=cmd_update)
    un = sub.add_parser("units", help="install or update Vör's systemd units (passwordless sudo)")
    un.add_argument("--repo", help=argparse.SUPPRESS)
    un.add_argument("--restart-bridge", "--herstart-brug", dest="restart_bridge", action="store_true", help="also restart vor-bridge (new code after an update)")
    un.set_defaults(func=cmd_units)
    wk = sub.add_parser("watch", help="watchdog: report limits and outages (plain code, no tokens)")
    wk.add_argument("--dry-run", dest="dry", action="store_true", help="show what would be reported, without sending")
    wk.add_argument("--allow-background", dest="may_background", action="store_true",
                    help="may background work start now? exit 0 yes, 1 no (for vor-night)")
    wk.set_defaults(func=cmd_watch)
    sub.add_parser("statusline", help="status line for the terminal chat").set_defaults(func=cmd_statusline)
    sa = sub.add_parser("subagent", help="hooks for subagents: gate (before the call), start and done (SubagentStart/Stop)")
    sa.add_argument("action", choices=["gate", "start", "done"])
    sa.set_defaults(func=cmd_subagent)
    sub.add_parser("task-run", help="carry out scheduled runs that are due (Claude, read-only)").set_defaults(func=cmd_task_run)
    sub.add_parser("briefing", help="morning briefing via Telegram (only if there is something)").set_defaults(func=cmd_briefing)
    sub.add_parser("evening-question", help="the evening question via Telegram").set_defaults(func=cmd_evening_question)
    br = sub.add_parser("brain-reset", help="clean start: backup, then an empty brain (for going into production)")
    br.add_argument("--confirm", dest="confirm", help="type erase-all to really erase")
    br.add_argument("--include-sessions", dest="also_sessions", action="store_true", help="also erase the bridge's conversation history")
    br.set_defaults(func=cmd_brain_reset)
    sp = sub.add_parser("specialist", help="new specialists (subagents) on proposal")
    sp.add_argument("action", choices=["propose", "list", "approve", "archive"])
    sp.add_argument("name", nargs="?")
    sp.add_argument("--description", dest="description")
    sp.add_argument("--tool", action="append")
    sp.add_argument("--model", default="haiku")
    sp.set_defaults(func=cmd_specialist)
    ka = sub.add_parser("card", help="the profile card: short summary of the owner (F-32)")
    ka.add_argument("action", choices=["show", "write", "needed", "clear"], nargs="?", default="show")
    ka.set_defaults(func=cmd_card)
    le = sub.add_parser("learn", help="the nightly learning loop: a tier-A skill, with eval, budget and rollback")
    le.set_defaults(func=cmd_learn)
    sk = sub.add_parser("skill", help="skills Vör makes itself (tier A) and their drafts")
    sk.add_argument("action", choices=["list", "create", "show", "adopt", "improve", "approve", "keep", "archive", "expire", "use", "revert", "sync"])
    sk.add_argument("name", nargs="?")
    sk.add_argument("--description", dest="description", help="for create: when this skill should be used")
    sk.add_argument("--evidence", dest="evidence", action="append", help="for create: conversation, lesson or correction the skill follows from (repeatable)")
    sk.add_argument("--tool", action="append", help="for create: a read tool the skill may use (repeatable)")
    sk.add_argument("--reason", dest="reason", help="for archive")
    sk.add_argument("--path", dest="path", help="for adopt: the folder with SKILL.md inside the repository (default the root)")
    sk.set_defaults(func=cmd_skill)
    lb = sub.add_parser("learn-budget", help="percentage points of the seven-day limit that learning cost this week")
    lb.add_argument("action", nargs="?", choices=["show", "start", "stop", "allowed"], default="show")
    lb.add_argument("--task", dest="task", help="name of the task (for start)")
    lb.add_argument("--kind", dest="kind", choices=["learning", "maintenance"], default="learning")
    lb.set_defaults(func=cmd_learn_budget)
    t = sub.add_parser("eval", help="measure the memory with your own questions (baseline)")
    t.add_argument("action", choices=["new", "list", "search", "run", "results"],
                   help="new: example file; list: the questions; search: measure only the search (without model); "
                        "run: ask Vör the questions and judge them; results: compare saved runs")
    t.add_argument("--question", dest="query", type=int, action="append", help="only this question (repeatable)")
    t.add_argument("--label", default="", help="short label for the run, for example 'hook off'")
    t.add_argument("--no-judge", dest="without_verdict", action="store_true", help="for run: do not ask for right or wrong")
    t.add_argument("--repo", help=argparse.SUPPRESS)
    t.set_defaults(func=cmd_eval)
    vg = sub.add_parser("forget", help="put notes in the archive on your word (nothing is erased)")
    vg.add_argument("id", nargs="+")
    vg.add_argument("--reason", dest="reason", required=True, help="what you said, for example 'test content'")
    vg.set_defaults(func=cmd_forget)
    sub.add_parser("duplicates", help="possible duplicate notes").set_defaults(func=cmd_duplicates)
    cf = sub.add_parser("conflicts", help="notes that contradict each other")
    cf.add_argument("--json", action="store_true")
    cf.set_defaults(func=cmd_conflicten)
    sv = sub.add_parser("merge", help="merge two notes about the same thing (oldest ID stays)")
    sv.add_argument("keep")
    sv.add_argument("drop")
    sv.set_defaults(func=cmd_merge)

    args, rest = p.parse_known_args(argv)
    if args.func is cmd_chat:
        args.claude_options = rest
    elif rest:
        p.error(f"unknown options: {' '.join(rest)}")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
