"""Profiles, linking chats and the bridge."""

from __future__ import annotations

import argparse
import os
import sys

from .. import settings
from .common import _config_path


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
    from ..linking import LinkError, Links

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
    from ..bridge import Message, Bridge, ClaudeRunner
    from ..linking import Links

    try:
        inst = settings.load(_config_path(args))
    except (FileNotFoundError, settings.InvalidSettings) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    bridge = Bridge(inst, Links(inst["paths"]["state"], inst["profiles"].keys()), ClaudeRunner())
    if args.action == "start":
        import signal
        import threading

        from ..telegram import TelegramApi, TelegramBridge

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
