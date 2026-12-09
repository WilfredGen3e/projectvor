"""vor: commandoregeltool. Bundelt geheugenacties in scripts en draagt het onderhoud.

Fase 0: alleen `status` en `persona build` werken; de rest volgt per fase.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from . import __version__
from .config import laad


def cmd_status(args: argparse.Namespace) -> int:
    cfg = laad(args.brain)
    print(f"vor {__version__}")
    print(f"brain: {cfg.brain} ({'aanwezig' if cfg.brain.exists() else 'ontbreekt'})")
    print(f"kaders: {', '.join(cfg.instellingen['kaders'])}")
    return 0


def cmd_persona_build(args: argparse.Namespace) -> int:
    """Zet agent/agents/<naam>/{SOUL.md,config.yaml} om naar Claude Code-subagents."""
    bron = Path(args.agents)
    doel = Path(args.uit)
    doel.mkdir(parents=True, exist_ok=True)
    aantal = 0
    for map_ in sorted(p for p in bron.iterdir() if p.is_dir()):
        soul = map_ / "SOUL.md"
        conf = map_ / "config.yaml"
        if not (soul.exists() and conf.exists()):
            continue
        c = yaml.safe_load(conf.read_text(encoding="utf-8"))
        if c.get("hoofdpersona"):
            continue  # Vör zelf wordt via CLAUDE.md geladen, niet als subagent.
        frontmatter = {
            "name": c["naam"],
            "description": c["beschrijving"],
            "tools": ", ".join(c.get("claude_tools", [])),
            "model": c.get("model", "inherit"),
        }
        tekst = "---\n" + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False, width=1000) + "---\n\n"
        tekst += "<!-- Gegenereerd door `vor persona build`. Niet met de hand bewerken. -->\n\n"
        tekst += soul.read_text(encoding="utf-8")
        (doel / f"{c['naam']}.md").write_text(tekst, encoding="utf-8")
        aantal += 1
    print(f"{aantal} persona('s) gegenereerd in {doel}")
    return 0


def cmd_niet_klaar(args: argparse.Namespace) -> int:
    print(f"'{args.commando}' is nog niet geïmplementeerd.", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vor")
    p.add_argument("--brain", help="pad naar vor-brain (standaard $VOR_BRAIN of /srv/vor-brain)")
    sub = p.add_subparsers(dest="commando", required=True)

    sub.add_parser("status").set_defaults(func=cmd_status)

    persona = sub.add_parser("persona").add_subparsers(dest="actie", required=True)
    build = persona.add_parser("build")
    build.add_argument("--agents", default="agent/agents")
    build.add_argument("--uit", default=".claude/agents")
    build.set_defaults(func=cmd_persona_build)

    for naam in ("herbouw", "slaapfase", "export", "beheer"):
        sub.add_parser(naam).set_defaults(func=cmd_niet_klaar)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
