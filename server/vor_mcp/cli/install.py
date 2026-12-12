"""Setting up and keeping the installation up to date."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import __version__
from .. import apply as apply_mod
from .. import check as check_mod
from .. import settings, wizard
from ..config import load
from .common import _config_path, _repo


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
    res = apply_mod.execute(plan, dry=args.dry)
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


def cmd_persona_build(args: argparse.Namespace) -> int:
    """Separate persona build (for development); `vor apply` does this too."""
    target = Path(args.out)
    target.mkdir(parents=True, exist_ok=True)
    made = apply_mod.personas(Path(args.agents))
    for name, text in made.items():
        (target / name).write_text(text, encoding="utf-8")
    print(f"{len(made)} persona(s) generated in {target}")
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    import subprocess

    from .. import update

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
        from .. import migrations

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
    from .. import migrations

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
    from .. import units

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
