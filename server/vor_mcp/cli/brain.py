"""The memory and its maintenance."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import apply as apply_mod
from .. import settings
from .common import _config_path, _repo, _memory, _json, _with_memory


def cmd_rebuild(args: argparse.Namespace) -> int:
    from ..memory import MemoryFault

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
    from .. import git_brain
    from ..memory import MemoryFault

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
    from ..memory import MemoryFault
    from ..index_md import create_index_md

    try:
        g = _memory(args)
    except MemoryFault as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    print(create_index_md(g, g.scopes), end="")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    from ..memory import MemoryFault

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
    from ..memory import MemoryFault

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


@_with_memory
def cmd_sleep_phase(g, args: argparse.Namespace) -> int:
    from .. import maintenance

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
    from ..export import create_export

    path = create_export(g.brain, _admin_dir(args) / "export")
    print(f"Export: {path}")
    return 0


@_with_memory
def cmd_admin(g, args: argparse.Namespace) -> int:
    from .. import learn
    from ..admin import write_admin

    try:
        learning = learn.overview(settings.load(_config_path(args)))
    except Exception:  # noqa: BLE001 - the admin page must also work without vor.yaml or with a broken evals folder
        learning = None
    path = write_admin(g, _admin_dir(args), learning=learning)
    print(f"Admin page: {path}")
    return 0


@_with_memory
def cmd_inbox(g, args: argparse.Namespace) -> int:
    from .. import maintenance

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
def cmd_conflicts(g, args: argparse.Namespace) -> int:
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
    from .. import maintenance

    _json({"duplicates": maintenance.duplicates(g)})
    return 0


@_with_memory
def cmd_merge(g, args: argparse.Namespace) -> int:
    from .. import maintenance

    _json(maintenance.merge_notes(g, args.keep, args.drop))
    return 0


@_with_memory
def cmd_forget(g, args: argparse.Namespace) -> int:
    _json(g.forget(args.id, args.reason))
    return 0


def cmd_brain_reset(args: argparse.Namespace) -> int:
    from .. import reset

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
