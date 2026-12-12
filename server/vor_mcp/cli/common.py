"""Shared by the commands: where the config is, opening the memory, printing."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .. import settings


def _config_path(args: argparse.Namespace) -> Path:
    return Path(args.config) if args.config else settings.default_path()


def _repo(args: argparse.Namespace) -> Path | None:
    return Path(args.repo) if getattr(args, "repo", None) else None


def _memory(args: argparse.Namespace):
    from ..memory import Memory
    from ..server import scopes_from_environment

    return Memory(args.brain or _brain_from_config(args), scopes=scopes_from_environment(),
                    profile=os.environ.get("VOR_PROFILE"))


def _brain_from_config(args: argparse.Namespace) -> str | None:
    try:
        return settings.load(_config_path(args))["paths"]["brain"]
    except (FileNotFoundError, settings.InvalidSettings):
        return None


def _json(out: dict) -> None:
    import json

    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


def _with_memory(fn):
    """Run fn(memory, args); memory errors become one line on stderr."""

    def wrapper(args: argparse.Namespace) -> int:
        from ..memory import MemoryFault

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
