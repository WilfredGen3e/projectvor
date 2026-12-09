"""vor: commandoregeltool. Instellen (`setup`, `apply`, `check`, `over`), geheugen (`zoek`, `lees`,
`herbouw`) en onderhoud. `slaapfase`, `export` en `beheer` volgen per fase.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from . import apply as apply_mod
from . import check as check_mod
from . import instellingen, wizard
from .config import laad


def _config_pad(args: argparse.Namespace) -> Path:
    return Path(args.config) if args.config else instellingen.standaard_pad()


def _repo(args: argparse.Namespace) -> Path | None:
    return Path(args.repo) if getattr(args, "repo", None) else None


def cmd_status(args: argparse.Namespace) -> int:
    cfg = laad(args.brain)
    print(f"vor {__version__}")
    print(f"brain: {cfg.brain} ({'aanwezig' if cfg.brain.exists() else 'ontbreekt'})")
    print(f"kaders: {', '.join(cfg.instellingen['kaders'])}")
    return 0


def cmd_over(args: argparse.Namespace) -> int:
    print(wizard.OVER)
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    try:
        inst = instellingen.laad(_config_pad(args))
        plan = apply_mod.maak_plan(inst, _repo(args))
    except FileNotFoundError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    except instellingen.OngeldigeInstellingen as e:
        for f in e.fouten:
            print(f"✗ {f}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    res = apply_mod.voer_uit(plan, droog=args.droog)
    apply_mod.toon(res, diff=args.diff, droog=args.droog)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    return check_mod.toon(check_mod.controles(_config_pad(args), diep=args.diep, repo=_repo(args)))


def cmd_setup(args: argparse.Namespace) -> int:
    pad = _config_pad(args)
    if not args.non_interactive:
        return wizard.interactief(pad, repo=_repo(args), zonder_claude=args.zonder_claude)
    waarden: dict = {}
    for veld in ("naam", "taal", "toon", "tegenspraak"):
        if getattr(args, veld):
            waarden[veld] = getattr(args, veld)
    if args.kaders:
        waarden["kaders"] = [k.strip() for k in args.kaders.split(",") if k.strip()]
    if args.telegram is not None:
        waarden.setdefault("proactief", {})["telegram"] = args.telegram == "aan"
    for veld in ("brain", "runtime", "env"):
        if getattr(args, veld + "_pad"):
            waarden.setdefault("paden", {})[veld] = getattr(args, veld + "_pad")
    return wizard.niet_interactief(pad, waarden, repo=_repo(args), test_claude=args.test_claude)


def cmd_persona_build(args: argparse.Namespace) -> int:
    """Losse persona-build (voor ontwikkelen); `vor apply` doet dit ook."""
    doel = Path(args.uit)
    doel.mkdir(parents=True, exist_ok=True)
    gemaakt = apply_mod.personas(Path(args.agents))
    for naam, tekst in gemaakt.items():
        (doel / naam).write_text(tekst, encoding="utf-8")
    print(f"{len(gemaakt)} persona('s) gegenereerd in {doel}")
    return 0


def _geheugen(args: argparse.Namespace):
    from .geheugen import Geheugen

    return Geheugen(args.brain or _brain_uit_config(args))


def _brain_uit_config(args: argparse.Namespace) -> str | None:
    try:
        return instellingen.laad(_config_pad(args))["paden"]["brain"]
    except (FileNotFoundError, instellingen.OngeldigeInstellingen):
        return None


def _json(uit: dict) -> None:
    import json

    print(json.dumps(uit, ensure_ascii=False, indent=2, default=str))


def cmd_herbouw(args: argparse.Namespace) -> int:
    from .geheugen import GeheugenFout

    try:
        uit = _geheugen(args).herbouw()
    except GeheugenFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    print(f"Index opnieuw opgebouwd: {uit['notities']} notities.")
    for p in uit["problemen"]:
        print(f"  ! {p}")
    return 1 if uit["problemen"] else 0


def cmd_zoek(args: argparse.Namespace) -> int:
    from .geheugen import GeheugenFout

    try:
        uit = _geheugen(args).zoek(" ".join(args.vraag), kader=args.kader, max_=args.max)
    except GeheugenFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    for t in uit["treffers"]:
        z = f" ({t['zekerheid']:.2f})" if "zekerheid" in t else ""
        print(f"{t['id']}{z}  {t['titel']}")
    if not uit["treffers"]:
        print("Niets gevonden.")
    return 0


def cmd_lees(args: argparse.Namespace) -> int:
    from .geheugen import GeheugenFout

    try:
        _json(_geheugen(args).lees(args.id))
    except GeheugenFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    return 0


def cmd_niet_klaar(args: argparse.Namespace) -> int:
    print(f"'{args.commando}' is nog niet geïmplementeerd.", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vor", description="Vör: persoonlijke assistent met eigen geheugen")
    p.add_argument("--version", action="version", version=f"vor {__version__}")
    p.add_argument("--brain", help="pad naar vor-brain (standaard $VOR_BRAIN of /srv/vor-brain)")
    p.add_argument("--config", help="pad naar vor.yaml (standaard $VOR_CONFIG of vor.yaml in de repo)")
    sub = p.add_subparsers(dest="commando", required=True)

    sub.add_parser("status", help="korte status").set_defaults(func=cmd_status)
    sub.add_parser("over", help="wat is Vör?").set_defaults(func=cmd_over)

    s = sub.add_parser("setup", help="wizard: Claude testen, instellen, toepassen en controleren")
    s.add_argument("--repo", help=argparse.SUPPRESS)
    s.add_argument("--zonder-claude", action="store_true", help="sla de Claude-test over")
    s.add_argument("--non-interactive", action="store_true", help="geen vragen; voor scripts")
    s.add_argument("--test-claude", action="store_true", help="(non-interactive) Claude-login testen")
    s.add_argument("--naam")
    s.add_argument("--taal")
    s.add_argument("--toon", choices=instellingen.TOON_OPTIES)
    s.add_argument("--tegenspraak", choices=instellingen.TEGENSPRAAK_OPTIES)
    s.add_argument("--kaders", help="komma-gescheiden, bijv. gezin,homelab")
    s.add_argument("--telegram", choices=["aan", "uit"])
    s.add_argument("--brain-pad")
    s.add_argument("--runtime-pad")
    s.add_argument("--env-pad")
    s.set_defaults(func=cmd_setup)

    a = sub.add_parser("apply", help="genereer de werkmap van Vör uit vor.yaml")
    a.add_argument("--repo", help=argparse.SUPPRESS)
    a.add_argument("--droog", action="store_true", help="alleen tonen wat er zou veranderen")
    a.add_argument("--diff", action="store_true", help="toon de wijzigingen per bestand")
    a.set_defaults(func=cmd_apply)

    c = sub.add_parser("check", help="controleer de installatie")
    c.add_argument("--repo", help=argparse.SUPPRESS)
    c.add_argument("--diep", action="store_true", help="test ook de Claude-login met een echte vraag")
    c.set_defaults(func=cmd_check)

    persona = sub.add_parser("persona", help="persona's").add_subparsers(dest="actie", required=True)
    build = persona.add_parser("build")
    build.add_argument("--agents", default="agent/agents")
    build.add_argument("--uit", default=".claude/agents")
    build.set_defaults(func=cmd_persona_build)

    sub.add_parser("herbouw", help="bouw de zoekindex opnieuw op uit de notities").set_defaults(func=cmd_herbouw)
    z = sub.add_parser("zoek", help="zoek in het geheugen")
    z.add_argument("vraag", nargs="+")
    z.add_argument("--kader")
    z.add_argument("--max", type=int, default=10)
    z.set_defaults(func=cmd_zoek)
    le = sub.add_parser("lees", help="lees één notitie")
    le.add_argument("id")
    le.set_defaults(func=cmd_lees)

    for naam in ("slaapfase", "export", "beheer"):
        sub.add_parser(naam, help="(volgt later)").set_defaults(func=cmd_niet_klaar)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
