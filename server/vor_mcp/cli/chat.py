"""Vör in the terminal: the chat and the status line."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from .. import settings
from .common import _config_path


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
            from .. import terminal

            terminal.intro()
            print(terminal.banner(inst, colour=terminal.use_colour()))
        except Exception:  # noqa: BLE001 - the welcome screen must never block the chat
            pass
    os.execve(claude, argv, env)


def cmd_statusline(args: argparse.Namespace) -> int:
    """One line for the status bar of Claude Code (it passes JSON on stdin that we do not need)."""
    from .. import terminal

    try:
        inst = settings.load(_config_path(args))
        print(terminal.status_line(inst, colour=True))
    except Exception:  # noqa: BLE001
        print("🧠 Vör")
    return 0
