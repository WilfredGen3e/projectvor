"""What runs without anyone at the keyboard: watch, hooks, scheduled runs and messages."""

from __future__ import annotations

import argparse
import json
import sys

from .. import settings
from .common import _config_path


def cmd_watch(args: argparse.Namespace) -> int:
    from .. import watch

    inst = settings.load(_config_path(args))
    if args.may_background:
        may, reason = watch.may_background(inst)
        print(reason)
        return 0 if may else 1
    if not args.dry and inst["proactive"]["telegram"]:
        from .. import tasks

        for text in tasks.deliver(inst, watch.send_reminder):
            print(f"reminder sent: {text}")
    watch.watch(inst, dry=args.dry)
    return 0


def cmd_subagent(args: argparse.Namespace) -> int:
    """Hook for the `Agent` tool of Claude Code: JSON on stdin; exit 2 with a message on stderr refuses the call."""
    from .. import subagents, watch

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
    from .. import task_run, tasks, watch

    inst = settings.load(_config_path(args))
    if not inst["proactive"]["telegram"]:
        return 0
    for line in tasks.run_due(inst, lambda text: task_run.execute(inst, text), watch.send_reminder,
                              lambda: watch.may_background(inst)):
        print(f"task run: {line}")
    return 0


def cmd_briefing(args: argparse.Namespace) -> int:
    from .. import proactive
    from ..memory import Memory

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
    from .. import proactive

    inst = settings.load(_config_path(args))
    if not inst["proactive"]["telegram"]:
        print("proactive.telegram is off")
        return 0
    proactive.evening_question(inst)
    return 0
