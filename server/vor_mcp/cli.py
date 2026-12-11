"""vor: commandoregeltool. Instellen (`setup`, `apply`, `check`, `over`), geheugen (`zoek`, `lees`,
`herbouw`) en onderhoud (`slaapfase`, `inbox`, `dubbelen`, `samenvoegen`, `export`, `beheer`).
"""

from __future__ import annotations

import argparse
import os
import shutil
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
    for veld in ("naam", "taal", "tijdzone", "toon", "tegenspraak"):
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


def cmd_profiel(args: argparse.Namespace) -> int:
    """Profielen beheren: lijst, toevoegen, verwijderen. Daarna `vor apply` voor de werkmappen."""
    pad = _config_pad(args)
    try:
        inst = instellingen.laad(pad)
    except (FileNotFoundError, instellingen.OngeldigeInstellingen) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    profielen = inst["profielen"]
    if args.actie == "lijst":
        print(f"ik: {inst['naam']} (alle kaders: {', '.join(inst['kaders'])})")
        for k, p in profielen.items():
            print(f"{k}: {p['naam']} (kaders: {', '.join(p['kaders'])})")
        return 0
    if args.actie == "toevoegen":
        profielen[args.sleutel] = {"naam": args.naam, "kaders": [k.strip() for k in args.kaders.split(",") if k.strip()]}
        for veld in ("toon", "taal", "over"):
            if getattr(args, veld):
                profielen[args.sleutel][veld] = getattr(args, veld)
    else:
        if args.sleutel not in profielen:
            print(f"✗ profiel '{args.sleutel}' bestaat niet", file=sys.stderr)
            return 2
        del profielen[args.sleutel]
    try:
        instellingen.opslaan(inst, pad)
    except instellingen.OngeldigeInstellingen as e:
        for f in e.fouten:
            print(f"✗ {f}", file=sys.stderr)
        return 2
    print("Opgeslagen. Draai `vor apply` om de werkmap van het profiel aan te maken of op te ruimen.")
    return 0


def cmd_koppeling(args: argparse.Namespace) -> int:
    """Koppelen van chats aan profielen. Alleen wie op de LXC zit (de eigenaar) kan dit doen."""
    from .koppelen import KoppelFout, Koppelingen

    try:
        inst = instellingen.laad(_config_pad(args))
    except (FileNotFoundError, instellingen.OngeldigeInstellingen) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    k = Koppelingen(inst["paden"]["staat"], inst["profielen"].keys())
    try:
        if args.actie == "koppel":
            v = k.open_venster(args.profiel, minuten=args.minuten)
            print(f"Koppelvenster voor '{args.profiel}' staat open tot {v['tot']}.")
            print("Laat de nieuwe chat nu de bot een bericht sturen (een groep: voeg de bot toe en schrijf iets).")
            print("Daarna zie je de code met `vor profiel koppelingen`; keur goed met `vor profiel akkoord <code>`.")
            print("Let op: in een groep kan iedereen die erin zit Vör gebruiken met dit profiel.")
        elif args.actie == "akkoord":
            r = k.akkoord(args.code)
            print(f"Gekoppeld: {r['sleutel']} ({r['label']}) → {r['profiel']}")
        elif args.actie == "afwijzen":
            r = k.afwijzen()
            print("Afgewezen." if r["sleutel"] else "Er wachtte niemand; het koppelvenster is gesloten.")
        elif args.actie == "koppel-direct":
            kanaal, _, id_ = args.chat.partition(":")
            r = k.koppel_direct(args.profiel, kanaal, id_, args.label or "")
            print(f"Gekoppeld: {r['sleutel']} → {r['profiel']}")
        elif args.actie == "loskoppel":
            print("Losgekoppeld: " + ", ".join(k.loskoppelen(args.wat)))
        else:  # koppelingen
            o = k.overzicht()
            for sleutel, kp in sorted(o["koppelingen"].items(), key=lambda x: (x[1]["profiel"], x[0])):
                print(f"{kp['profiel']}: {sleutel}  {kp.get('label', '')}".rstrip())
            if not o["koppelingen"]:
                print("Nog geen chats gekoppeld.")
            if o["venster"]:
                print(f"Koppelvenster voor '{o['venster']['profiel']}' open tot {o['venster']['tot']}")
            if o["wachtend"]:
                w = o["wachtend"]
                print(f"Wacht op akkoord: {w['label']} ({w['sleutel']}) voor '{w['profiel']}', code {w['code']}")
    except KoppelFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    return 0


def cmd_brug(args: argparse.Namespace) -> int:
    """`vor brug start` draait de brug met Telegram; `vor brug simuleer` stuurt een bericht erdoor zonder Telegram."""
    from .brug import Bericht, Brug, ClaudeUitvoerder
    from .koppelen import Koppelingen

    try:
        inst = instellingen.laad(_config_pad(args))
    except (FileNotFoundError, instellingen.OngeldigeInstellingen) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    brug = Brug(inst, Koppelingen(inst["paden"]["staat"], inst["profielen"].keys()), ClaudeUitvoerder())
    if args.actie == "start":
        import signal
        import threading

        from .telegram import TelegramApi, TelegramBrug

        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            print("✗ TELEGRAM_BOT_TOKEN ontbreekt (zet het in vor.env)", file=sys.stderr)
            return 2
        stop = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
        TelegramBrug(TelegramApi(token), brug).draai(stop)
        return 0
    kanaal, _, id_ = args.chat.partition(":")
    b = Bericht(kanaal, id_, " ".join(args.tekst), afzender=args.naam, chat_type="groep" if args.groep else "prive",
                label=args.label or args.naam)
    antwoorden = brug.verwerk(b)
    for a in antwoorden:
        print(f"→ {a.kanaal}:{a.chat_id}\n{a.tekst}\n")
    if not antwoorden:
        print("(geen antwoord: onbekende chat, gepauzeerd of niets te zeggen)")
    return 0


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
    from .server import kaders_uit_omgeving

    return Geheugen(args.brain or _brain_uit_config(args), kaders=kaders_uit_omgeving(),
                    profiel=os.environ.get("VOR_PROFIEL"))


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


def cmd_brain(args: argparse.Namespace) -> int:
    from . import git_brain
    from .geheugen import GeheugenFout

    try:
        g = _geheugen(args)
        if args.actie == "log":
            rijen = git_brain.historie(g.brain, n=args.n, zoek=args.zoek)
            if args.json:
                _json({"commits": rijen})
            for r in rijen if not args.json else []:
                print(f"{r['commit']}  {r['tijd'][:16].replace('T', ' ')}  {r['onderwerp']}")
            return 0
        if not args.commit:
            print("✗ geef de commit op: vor brain revert <commit> (zie `vor brain log`)", file=sys.stderr)
            return 2
        r = g.revert(args.commit, droog=args.dry_run)
    except (GeheugenFout, git_brain.GitFout) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(f"Zou terugdraaien: {r['commit']}  {r['onderwerp']}")
    else:
        print(f"✓ Teruggedraaid: {r['commit']}  {r['onderwerp']}")
        for p in r["problemen"]:
            print(f"  ! {p}")
    return 0


def cmd_index_tekst(args: argparse.Namespace) -> int:
    """Druk de index af die bij de kaders van deze sessie hoort (VOR_KADERS); voor de SessionStart-hook."""
    from .geheugen import GeheugenFout
    from .index_md import maak_index_md

    try:
        g = _geheugen(args)
    except GeheugenFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    print(maak_index_md(g, g.kaders), end="")
    return 0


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


def _beheermap(args: argparse.Namespace) -> Path:
    if getattr(args, "uit", None):
        return Path(args.uit)
    try:
        return Path(instellingen.laad(_config_pad(args))["paden"]["beheer"])
    except (FileNotFoundError, instellingen.OngeldigeInstellingen):
        return Path(instellingen.STANDAARD["paden"]["beheer"])


def _met_geheugen(fn):
    """Voer fn(geheugen, args) uit; geheugenfouten worden één regel op stderr."""

    def omhulsel(args: argparse.Namespace) -> int:
        from .geheugen import GeheugenFout

        try:
            g = _geheugen(args)
        except GeheugenFout as e:
            print(f"✗ {e}", file=sys.stderr)
            return 2
        try:
            return fn(g, args)
        except GeheugenFout as e:
            print(f"✗ {e}", file=sys.stderr)
            return 2
        finally:
            g.sluit()

    return omhulsel


@_met_geheugen
def cmd_slaapfase(g, args: argparse.Namespace) -> int:
    from . import onderhoud

    uit = onderhoud.slaapfase(g)
    if args.json:
        _json(uit)
    else:
        print(f"Slaapfase {uit['datum']}: {len(uit['gearchiveerd'])} gearchiveerd, "
              f"{uit['gebruik_bijgewerkt']} keer gebruik bijgewerkt.")
        print("Werk voor de archivaris: " + ", ".join(f"{k} {v}" for k, v in uit["werk"].items()))
    return 0


@_met_geheugen
def cmd_export(g, args: argparse.Namespace) -> int:
    from .export import maak_export

    pad = maak_export(g.brain, _beheermap(args) / "export")
    print(f"Export: {pad}")
    return 0


@_met_geheugen
def cmd_beheer(g, args: argparse.Namespace) -> int:
    from . import leer
    from .beheer import schrijf_beheer

    try:
        leren = leer.overzicht(instellingen.laad(_config_pad(args)))
    except Exception:  # noqa: BLE001 - de beheerpagina moet ook zonder vor.yaml of met een kapotte toetsmap kunnen
        leren = None
    pad = schrijf_beheer(g, _beheermap(args), leren=leren)
    print(f"Beheerpagina: {pad}")
    return 0


@_met_geheugen
def cmd_inbox(g, args: argparse.Namespace) -> int:
    from . import onderhoud

    if args.actie == "verwerkt":
        _json(onderhoud.inbox_verwerkt(g, args.bestand, args.ids))
    elif args.actie == "schrijf":
        delen = ([args.bestand] if args.bestand else []) + list(args.tekst)
        _json(onderhoud.inbox_schrijf(g, " ".join(delen), bron="cli"))
    else:
        lijst = onderhoud.inbox_lijst(g)
        if args.json:
            _json({"inbox": lijst})
        else:
            for item in lijst:
                print(f"{item['bestand']}: {item['tekst'][:100]}")
            if not lijst:
                print("Inbox is leeg.")
    return 0


@_met_geheugen
def cmd_conflicten(g, args: argparse.Namespace) -> int:
    """Open tegenspraak tonen. Oplossen doe je in een gesprek: Vör vraagt welke versie klopt."""
    uit = g.conflicten()
    if args.json:
        _json(uit)
        return 0
    for c in uit["conflicten"]:
        print(f"{c['oud']['id']}  {c['oud']['eerste_zin']}\n{c['nieuw']['id']}  {c['nieuw']['eerste_zin']}\n")
    print(f"{uit['aantal']} open. Los op in een gesprek, bijvoorbeeld: \"welke tegenstrijdigheden heb je?\""
          if uit["aantal"] else "Geen tegenstrijdige notities.")
    return 0


@_met_geheugen
def cmd_dubbelen(g, args: argparse.Namespace) -> int:
    from . import onderhoud

    _json({"dubbelen": onderhoud.dubbelen(g)})
    return 0


@_met_geheugen
def cmd_samenvoegen(g, args: argparse.Namespace) -> int:
    from . import onderhoud

    _json(onderhoud.voeg_samen(g, args.behoud, args.weg))
    return 0


@_met_geheugen
def cmd_vergeet(g, args: argparse.Namespace) -> int:
    _json(g.vergeet(args.id, args.reden))
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    import subprocess

    from . import update

    repo = _repo(args) or apply_mod.repo_map()
    if args.controleer:
        s = update.controleer(repo)
        if s.fout:
            print(f"✗ controleren mislukt: {s.fout}", file=sys.stderr)
            return 2
        print(f"Huidige versie: {s.versie.tekst}")
        if s.achter:
            print(f"Update beschikbaar: {s.achter} wijziging(en) op GitHub.")
            for titel in s.nieuw:
                print(f"  - {titel}")
            print("Bijwerken: vor update")
        else:
            print("Je hebt de nieuwste versie.")
        return 0
    try:
        res = update.terug(repo) if args.terug else update.werk_bij(repo)
    except update.UpdateFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    if res.van == res.naar:
        print(f"Je hebt de nieuwste versie ({res.naar}).")
        return 0
    print(f"{'Teruggezet' if args.terug else 'Bijgewerkt'}: {res.van} → {res.naar}")
    for titel in res.titels:
        print(f"  - {titel}")
    if args.terug:
        from . import migraties

        if migraties.draai_terug():
            print("  vor.yaml van vóór de migratie teruggezet")
    # Migraties, apply en check in een nieuw proces: dit proces draait nog de oude code.
    extra = ["--config", args.config] if args.config else []
    code = 0
    stappen = [["apply"], ["units", "--herstart-brug"], ["check"]]
    if not args.terug:
        stappen.insert(0, ["migreer"])
    for stap in stappen:
        print(f"\nvor {stap[0]}:")
        code |= subprocess.run([sys.executable, "-m", "vor_mcp.cli", *extra, *stap]).returncode
    if res.root_acties:
        print("\nOok gewijzigd, vraagt root:")
        for actie in res.root_acties:
            print(f"  → {actie}")
    print("\nTerug naar de vorige versie kan met: vor update --terug" if not args.terug else "")
    return code


def cmd_migreer(args: argparse.Namespace) -> int:
    from . import migraties

    try:
        gedaan = migraties.migreer(_config_pad(args))
    except (migraties.MigratieFout, OSError, ValueError) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    for omschrijving in gedaan:
        print(f"✓ {omschrijving}")
    if not gedaan:
        print("niets om te zetten")
    return 0


def cmd_units(args: argparse.Namespace) -> int:
    from . import units

    inst = instellingen.laad(_config_pad(args))
    repo = _repo(args) or apply_mod.repo_map()
    res = units.synchroniseer(repo, Path(inst["paden"]["runtime"]), herstart_brug=args.herstart_brug)
    if not res.gewijzigd:
        print("systemd-units: al bijgewerkt")
        if res.herstart:
            print(f"  opnieuw gestart: {', '.join(res.herstart)}")
        return 0
    if res.fout:
        print(f"✗ {res.fout}", file=sys.stderr)
        return 1
    if res.handmatig:
        print("! systemd-units zijn gewijzigd en sudo zonder wachtwoord is niet beschikbaar; als root:")
        for c in res.handmatig:
            print(f"  → {c}")
        return 0
    print(f"✓ systemd-units bijgewerkt: {', '.join(res.gewijzigd)}")
    if res.aangezet:
        print(f"  aangezet: {', '.join(res.aangezet)}")
    if res.herstart:
        print(f"  opnieuw gestart: {', '.join(res.herstart)}")
    return 0


def cmd_waak(args: argparse.Namespace) -> int:
    from . import waak

    inst = instellingen.laad(_config_pad(args))
    if args.mag_achtergrond:
        mag, reden = waak.mag_achtergrond(inst)
        print(reden)
        return 0 if mag else 1
    if not args.droog and inst["proactief"]["telegram"]:
        from . import taken

        for tekst in taken.lever_af(inst, waak.stuur_herinnering):
            print(f"herinnering verstuurd: {tekst}")
    waak.waak(inst, droog=args.droog)
    return 0


def cmd_leerbudget(args: argparse.Namespace) -> int:
    from . import leerbudget

    inst = instellingen.laad(_config_pad(args))
    staat = inst["paden"]["staat"]
    if args.actie == "start":
        leerbudget.start(staat, args.taak or "onbekend", args.soort)
    elif args.actie == "stop":
        r = leerbudget.stop(staat)
        print("niets liep" if r is None else f"geboekt: {r['taak']} {'onbekend' if r['punten'] is None else str(r['punten']) + ' punten'}")
    elif args.actie == "mag":
        mag, reden = leerbudget.mag_leren(inst)
        print(reden)
        return 0 if mag else 1
    else:
        print(leerbudget.overzicht(inst))
    return 0


def cmd_skill(args: argparse.Namespace) -> int:
    from . import skills

    inst = instellingen.laad(_config_pad(args))
    if args.actie in ("maak", "verbeter") and os.environ.get("VOR_LEERLUS") != "1":
        print("✗ skills maken en verbeteren kan alleen in de leerlus (`vor leer`), met toets en terugdraaien", file=sys.stderr)
        return 1
    try:
        if args.actie == "lijst":
            for soort in ("actief", "concepten", "archief"):
                for s in skills.lijst(inst, soort):
                    extra = f", proef tot {s['proef_tot'][:10]}" if s.get("proef_tot") else ""
                    print(f"{soort:<9} {s['naam']}  (klasse {s.get('klasse', '?')}{extra})")
        elif args.actie == "maak":
            tekst = sys.stdin.read()
            res = skills.maak(inst, args.naam, args.beschrijving, tekst, args.bewijs or [], args.tool or [])
            print(f"✓ {args.naam}: {res}")
        elif args.actie == "adopteer":
            r = skills.adopteer_url(inst, args.naam or "", args.pad or "")
            print(f"✓ {r['naam']} staat als concept klaar (beoordeling: {r['oordeel']}, {r['tekens']} tekens, tools: "
                  f"{', '.join(r['tools']) or 'geen'})")
            for b in r["bevindingen"]:
                print(f"  ! {b}")
            print(f"Stuur /bekijk {r['naam']} om hem te lezen, /goedkeur {r['naam']} om hem te activeren of /archiveer {r['naam']} om hem te laten vallen.")
        elif args.actie == "toon":
            pad = skills.winkel(inst) / "actief" / skills.geldige_naam(args.naam or "") / "SKILL.md"
            print(pad.read_text(encoding="utf-8") if pad.is_file() else "niet actief")
        elif args.actie == "verbeter":
            skills.verbeter(inst, args.naam, sys.stdin.read(), args.reden or "", args.bewijs or [], args.beschrijving)
            print(f"✓ {args.naam} verbeterd (proef opnieuw)")
        elif args.actie == "goedkeur":
            skills.goedkeur(inst, args.naam)
            print(f"✓ {args.naam} is actief")
        elif args.actie == "behoud":
            skills.behoud(inst, args.naam)
            print(f"✓ {args.naam} blijft")
        elif args.actie == "archiveer":
            skills.archiveer(inst, args.naam, args.reden or "op verzoek")
            print(f"✓ {args.naam} naar het archief")
        elif args.actie == "gebruik":
            print("gebruik geteld: " + (", ".join(f"{k} +{v}" for k, v in skills.verwerk_gebruik(inst).items()) or "niets nieuws"))
        elif args.actie == "verval":
            weg = skills.verval(inst)
            print("naar het archief: " + (", ".join(weg) if weg else "niets"))
        elif args.actie == "terugdraai":
            r = skills.terugdraaien(inst)
            print(f"teruggedraaid: {r}" if r else "niets om terug te draaien")
        else:
            print("actief gesynchroniseerd: " + (", ".join(skills.synchroniseer(inst)) or "geen"))
    except skills.SkillFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


def cmd_leer(args: argparse.Namespace) -> int:
    from . import leer

    inst = instellingen.laad(_config_pad(args))
    leer.draai_echt(inst)
    return 0


def cmd_briefing(args: argparse.Namespace) -> int:
    from . import proactief
    from .geheugen import Geheugen

    inst = instellingen.laad(_config_pad(args))
    if not inst["proactief"]["telegram"]:
        print("proactief.telegram staat uit")
        return 0
    g = Geheugen(inst["paden"]["brain"], kaders=None)
    try:
        proactief.briefing(inst, g)
    finally:
        g.sluit()
    return 0


def cmd_avondvraag(args: argparse.Namespace) -> int:
    from . import proactief

    inst = instellingen.laad(_config_pad(args))
    if not inst["proactief"]["telegram"]:
        print("proactief.telegram staat uit")
        return 0
    proactief.avondvraag(inst)
    return 0


def cmd_brain_reset(args: argparse.Namespace) -> int:
    from . import reset

    inst = instellingen.laad(_config_pad(args))
    repo = _repo(args) or apply_mod.repo_map()
    brain = inst["paden"]["brain"]
    if args.bevestig != "wis-alles":
        print(f"Dit wist ALLE notities, het dagboek en de geschiedenis in {brain} en begint opnieuw met een lege brain.\n"
              "Er komt eerst een back-up in <staat>/brain-backups/.\n"
              "Doorgaan: vor brain-reset --bevestig wis-alles", file=sys.stderr)
        return 1
    try:
        uit = reset.reset(inst, repo, ook_sessies=args.ook_sessies)
    except reset.ResetFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    print(f"✓ lege brain; back-up: {uit['backup']}" + (f"; ook gewist: {', '.join(uit['ook_gewist'])}" if uit["ook_gewist"] else ""))
    print("Draai nu: vor apply")
    return 0


@_met_geheugen
def cmd_kaart(g, args: argparse.Namespace) -> int:
    from . import kaart

    if args.actie == "toon":
        tekst, tijd = kaart.lees(g.brain)
        print(tekst or "Er is nog geen profielkaart.")
    elif args.actie == "nodig":
        ja, reden = kaart.nodig(g)
        print(reden)
        return 0 if ja else 1
    elif args.actie == "wis":
        print("✓ gewist" if kaart.wis(g.brain) else "Er was geen kaart.")
    else:
        if os.environ.get("VOR_LEERLUS") != "1":
            print("✗ de kaart schrijven kan alleen in de leerlus (`vor leer`)", file=sys.stderr)
            return 1
        try:
            kaart.schrijf(g.brain, sys.stdin.read())
        except kaart.KaartFout as e:
            print(f"✗ {e}", file=sys.stderr)
            return 1
        print("✓ kaart bijgewerkt")
    return 0


def cmd_specialist(args: argparse.Namespace) -> int:
    from . import specialisten

    inst = instellingen.laad(_config_pad(args))
    try:
        if args.actie == "voorstel":
            r = specialisten.voorstel(inst, args.naam, args.beschrijving or "", sys.stdin.read(), args.tool or [], args.model)
            print(f"✓ voorstel {r['naam']} ({r['model']}, tools: {', '.join(r['tools'])}"
                  + (f"; let op: {', '.join(r['risico'])}" if r["risico"] else "") + ")")
            print(f"Stuur /agent-goedkeur {r['naam']} om hem te activeren of /agent-archiveer {r['naam']} om hem te laten vallen.")
        elif args.actie == "lijst":
            for soort in ("concepten", "actief"):
                for n in specialisten.lijst(inst, soort):
                    print(f"{soort:<9} {n}")
        elif args.actie == "goedkeur":
            specialisten.goedkeur(inst, args.naam)
            print(f"✓ {args.naam} is actief")
        elif args.actie == "archiveer":
            specialisten.archiveer(inst, args.naam)
            print(f"✓ {args.naam} staat in het archief")
    except specialisten.SpecialistFout as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


def cmd_toets(args: argparse.Namespace) -> int:
    from . import toets, update
    from .brug import ClaudeUitvoerder
    from .geheugen import GeheugenFout

    inst = instellingen.laad(_config_pad(args))
    try:
        if args.actie == "nieuw":
            print(f"Voorbeeld gemaakt: {toets.maak_voorbeeld(inst)}\nPas het aan met je eigen vragen.")
            return 0
        if args.actie == "uitslag":
            return toets.uitslag(inst)
        vragen = toets.selecteer(toets.lees_vragen(inst), args.vraag)
        if args.actie == "lijst":
            for v in vragen:
                print(f"{v.nr:>2}. {v.vraag}" + (f"  [{v.notitie}]" if v.notitie else ""))
            return 0
        repo = _repo(args) or apply_mod.repo_map()
        versie = update.huidige_versie(repo).commit
        if args.actie == "zoek":
            rijen = toets.meet_zoeken(_geheugen(args), vragen)
            for r in rijen:
                tekst = "geen notitie opgegeven" if r["overgeslagen"] else (
                    f"{r['notitie']} op plaats {r['rang']}" if r["rang"] else f"{r['notitie']} NIET in de beste 10")
                print(f"{r['nr']:>2}. {r['vraag']}  → {tekst}")
            pad = toets.bewaar(inst, "zoek", rijen, versie, label=args.label)
            print(f"\n{toets.score({'modus': 'zoek', 'vragen': rijen})}  (bewaard: {pad.name})")
            return 0
        # draai
        def toon(r):
            print(f"vraag {r['nr']} gesteld ({r['duur']} s)", file=sys.stderr)

        rijen = toets.stel_vragen(inst, vragen, ClaudeUitvoerder(), log=toon)
        if not args.zonder_oordeel:
            toets.oordeel_vragen(rijen)
        pad = toets.bewaar(inst, "draai", rijen, versie, label=args.label)
        print(f"\n{toets.score({'modus': 'draai', 'vragen': rijen})}  (bewaard: {pad.name})")
        return 0
    except (toets.ToetsFout, GeheugenFout) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2


def cmd_niet_klaar(args: argparse.Namespace) -> int:
    print(f"'{args.commando}' is nog niet geïmplementeerd.", file=sys.stderr)
    return 2


def praat_opdracht(inst: dict, extra: list[str], omgeving: dict) -> tuple[str, list[str], dict, str]:
    """Wat `vor praat` start: Claude Code in de werkmap van Vör, met dezelfde omgeving als de brug en de nachtronde."""
    runtime = Path(inst["paden"]["runtime"])
    if not (runtime / "CLAUDE.md").exists():
        raise FileNotFoundError(f"{runtime} is nog niet klaargezet; draai eerst: vor apply")
    claude = shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
    if not Path(claude).exists():
        raise FileNotFoundError("Claude Code niet gevonden; installeer het eerst voor deze gebruiker")
    env = dict(omgeving)
    env["VOR_BRAIN"] = inst["paden"]["brain"]
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    env["PATH"] = f"{Path.home() / '.local' / 'bin'}:{env.get('PATH', '')}"
    meter = runtime / "mods" / "vor-meter"
    if meter.is_dir():
        env["CLAUDE_CODE_PLUGIN_DIRS"] = str(meter)
    return claude, [claude, *extra], env, str(runtime)


def cmd_praat(args: argparse.Namespace) -> int:
    """Praten met Vör in de terminal."""
    try:
        inst = instellingen.laad(_config_pad(args))
        claude, argv, env, runtime = praat_opdracht(inst, args.claude_opties, os.environ)
    except (FileNotFoundError, instellingen.OngeldigeInstellingen) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    os.chdir(runtime)
    os.execve(claude, argv, env)


# Engelse commando's zijn de officiële namen; de Nederlandse blijven als alias werken. Achter de schermen rekent de code
# nog met de Nederlandse namen van acties, dus vertaal een Engelse actie hier terug.
COMMANDO_NAMEN = {"admin": "beheer", "about": "over", "migrate": "migreer", "chat": "praat", "profile": "profiel", "bridge": "brug",
                  "rebuild": "herbouw", "index-text": "index-tekst", "search": "zoek", "read": "lees",
                  "sleep": "slaapfase", "watch": "waak", "evening-question": "avondvraag", "card": "kaart",
                  "learn": "leer", "learn-budget": "leerbudget", "eval": "toets", "forget": "vergeet",
                  "duplicates": "dubbelen", "conflicts": "conflicten", "merge": "samenvoegen"}
ACTIE_NAMEN = {
    "inbox": {"list": "lijst", "write": "schrijf", "done": "verwerkt"},
    "kaart": {"show": "toon", "write": "schrijf", "needed": "nodig", "clear": "wis"},
    "specialist": {"propose": "voorstel", "list": "lijst", "approve": "goedkeur", "archive": "archiveer"},
    "skill": {"list": "lijst", "create": "maak", "show": "toon", "adopt": "adopteer", "improve": "verbeter",
              "approve": "goedkeur", "keep": "behoud", "archive": "archiveer", "expire": "verval", "use": "gebruik",
              "revert": "terugdraai"},
    "leerbudget": {"show": "toon", "allowed": "mag"},
    "toets": {"new": "nieuw", "list": "lijst", "search": "zoek", "run": "draai", "results": "uitslag"},
    "profiel": {"list": "lijst", "add": "toevoegen", "remove": "verwijder", "link": "koppel", "approve": "akkoord",
                "reject": "afwijzen", "link-direct": "koppel-direct", "unlink": "loskoppel", "links": "koppelingen"},
    "brug": {"simulate": "simuleer"},
}


def _normaliseer(args: argparse.Namespace) -> None:
    args.commando = COMMANDO_NAMEN.get(args.commando, args.commando)
    vertaal = ACTIE_NAMEN.get(args.commando)
    if vertaal and getattr(args, "actie", None) in vertaal:
        args.actie = vertaal[args.actie]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vor", description="Vör: persoonlijke assistent met eigen geheugen")
    p.add_argument("--version", action="version", version=f"vor {__version__}")
    p.add_argument("--brain", help="pad naar vor-brain (standaard $VOR_BRAIN of /srv/vor-brain)")
    p.add_argument("--config", help="pad naar vor.yaml (standaard $VOR_CONFIG of vor.yaml in de repo)")
    sub = p.add_subparsers(dest="commando", required=True, metavar="command")

    sub.add_parser("status", help="korte status").set_defaults(func=cmd_status)
    sub.add_parser("about", aliases=["over"], help="wat is Vör?").set_defaults(func=cmd_over)
    sub.add_parser("migrate", aliases=["migreer"], help="vor.yaml en brain omzetten naar de huidige versie (vor update doet dit zelf)").set_defaults(
        func=cmd_migreer)
    pt = sub.add_parser("chat", aliases=["praat"], help="praten met Vör in deze terminal (opties erachter gaan naar claude, bijv. -c)")
    pt.set_defaults(func=cmd_praat)

    s = sub.add_parser("setup", help="wizard: Claude testen, instellen, toepassen en controleren")
    s.add_argument("--repo", help=argparse.SUPPRESS)
    s.add_argument("--skip-claude", "--zonder-claude", dest="zonder_claude", action="store_true", help="sla de Claude-test over")
    s.add_argument("--non-interactive", action="store_true", help="geen vragen; voor scripts")
    s.add_argument("--test-claude", action="store_true", help="(non-interactive) Claude-login testen")
    s.add_argument("--name", "--naam", dest="naam")
    s.add_argument("--language", "--taal", dest="taal")
    s.add_argument("--timezone", "--tijdzone", dest="tijdzone", help="bijv. Europe/Amsterdam")
    s.add_argument("--tone", "--toon", dest="toon", choices=instellingen.TOON_OPTIES)
    s.add_argument("--pushback", "--tegenspraak", dest="tegenspraak", choices=instellingen.TEGENSPRAAK_OPTIES)
    s.add_argument("--kaders", help="komma-gescheiden, bijv. gezin,homelab")
    s.add_argument("--telegram", choices=["aan", "uit"])
    s.add_argument("--brain-path", "--brain-pad", dest="brain_pad")
    s.add_argument("--runtime-path", "--runtime-pad", dest="runtime_pad")
    s.add_argument("--env-path", "--env-pad", dest="env_pad")
    s.set_defaults(func=cmd_setup)

    a = sub.add_parser("apply", help="genereer de werkmap van Vör uit vor.yaml")
    a.add_argument("--repo", help=argparse.SUPPRESS)
    a.add_argument("--dry-run", "--droog", dest="droog", action="store_true", help="alleen tonen wat er zou veranderen")
    a.add_argument("--diff", action="store_true", help="toon de wijzigingen per bestand")
    a.set_defaults(func=cmd_apply)

    c = sub.add_parser("check", help="controleer de installatie")
    c.add_argument("--repo", help=argparse.SUPPRESS)
    c.add_argument("--deep", "--diep", dest="diep", action="store_true", help="test ook de Claude-login met een echte vraag")
    c.set_defaults(func=cmd_check)

    persona = sub.add_parser("persona", help="persona's").add_subparsers(dest="actie", required=True)
    build = persona.add_parser("build")
    build.add_argument("--agents", default="agent/agents")
    build.add_argument("--out", "--uit", dest="uit", default=".claude/agents")
    build.set_defaults(func=cmd_persona_build)

    pr = sub.add_parser("profile", aliases=["profiel"], help="profielen: wie ziet welke kaders").add_subparsers(dest="actie", required=True)
    pr.add_parser("list", aliases=["lijst"]).set_defaults(func=cmd_profiel)
    pt = pr.add_parser("add", aliases=["toevoegen"])
    pt.add_argument("sleutel", help="korte naam, bijv. gezin")
    pt.add_argument("--name", "--naam", dest="naam", required=True, help="hoe Vör dit profiel aanspreekt")
    pt.add_argument("--kaders", required=True, help="komma-gescheiden, uit je kaders")
    pt.add_argument("--tone", "--toon", dest="toon")
    pt.add_argument("--language", "--taal", dest="taal")
    pt.add_argument("--about", "--over", dest="over")
    pt.set_defaults(func=cmd_profiel)
    pv = pr.add_parser("remove", aliases=["verwijder"])
    pv.add_argument("sleutel")
    pv.set_defaults(func=cmd_profiel)
    pk = pr.add_parser("link", aliases=["koppel"], help="open een koppelvenster: een nieuwe chat wordt aan dit profiel gekoppeld")
    pk.add_argument("profiel")
    pk.add_argument("--minutes", "--minuten", dest="minuten", type=int, default=10)
    pk.set_defaults(func=cmd_koppeling)
    pa = pr.add_parser("approve", aliases=["akkoord"], help="keur de wachtende chat goed met de code")
    pa.add_argument("code")
    pa.set_defaults(func=cmd_koppeling)
    pr.add_parser("reject", aliases=["afwijzen"], help="wijs de wachtende chat af").set_defaults(func=cmd_koppeling)
    pd = pr.add_parser("link-direct", aliases=["koppel-direct"], help="koppel een chat zonder koppelvenster, bijv. telegram:123")
    pd.add_argument("profiel")
    pd.add_argument("chat")
    pd.add_argument("--label")
    pd.set_defaults(func=cmd_koppeling)
    pl = pr.add_parser("unlink", aliases=["loskoppel"], help="koppel een chat (telegram:123) of alle chats van een profiel los")
    pl.add_argument("wat")
    pl.set_defaults(func=cmd_koppeling)
    pr.add_parser("links", aliases=["koppelingen"], help="welke chats hangen aan welk profiel").set_defaults(func=cmd_koppeling)

    br = sub.add_parser("bridge", aliases=["brug"], help="de brug tussen chats en profielen").add_subparsers(dest="actie", required=True)
    br.add_parser("start", help="draai de brug: Telegram ophalen en beantwoorden (voor de systemd-service)").set_defaults(
        func=cmd_brug)
    bs = br.add_parser("simulate", aliases=["simuleer"], help="stuur een bericht door de brug zonder Telegram (om te testen)")
    bs.add_argument("chat", help="bijv. telegram:123")
    bs.add_argument("tekst", nargs="+")
    bs.add_argument("--name", "--naam", dest="naam", default="Test")
    bs.add_argument("--label")
    bs.add_argument("--group", "--groep", dest="groep", action="store_true")
    bs.set_defaults(func=cmd_brug)

    sub.add_parser("rebuild", aliases=["herbouw"], help="bouw de zoekindex opnieuw op uit de notities").set_defaults(func=cmd_herbouw)
    sub.add_parser("index-text", aliases=["index-tekst"], help="druk de index af voor de kaders van deze sessie (VOR_KADERS)").set_defaults(
        func=cmd_index_tekst)
    z = sub.add_parser("search", aliases=["zoek"], help="zoek in het geheugen")
    z.add_argument("vraag", nargs="+")
    z.add_argument("--kader")
    z.add_argument("--max", type=int, default=10)
    z.set_defaults(func=cmd_zoek)
    le = sub.add_parser("read", aliases=["lees"], help="lees één notitie")
    le.add_argument("id")
    le.set_defaults(func=cmd_lees)

    br = sub.add_parser("brain", help="de geschiedenis van de brain bekijken of een commit terugdraaien")
    br.add_argument("actie", choices=["log", "revert"])
    br.add_argument("commit", nargs="?", help="(revert) commit uit `vor brain log`")
    br.add_argument("-n", type=int, default=20, help="(log) aantal commits")
    br.add_argument("--search", "--zoek", dest="zoek", help="(log) alleen commits met deze tekst in de boodschap, bijv. slaapfase")
    br.add_argument("--dry-run", action="store_true", help="(revert) alleen laten zien wat er terugdraait")
    br.add_argument("--json", action="store_true")
    br.set_defaults(func=cmd_brain)

    sf = sub.add_parser("sleep", aliases=["slaapfase"], help="nachtelijk onderhoud (archief, gebruik, INDEX.md) en werklijst")
    sf.add_argument("--json", action="store_true", help="volledige werklijst als JSON (voor de archivaris)")
    sf.set_defaults(func=cmd_slaapfase)
    for naam, functie, uitleg in (("export", cmd_export, "maak een .tar.gz van de brain (laatste zeven)"),
                                  ("admin", cmd_beheer, "maak de beheerpagina")):
        s2 = sub.add_parser(naam, help=uitleg, aliases=["beheer"] if naam == "admin" else [])
        s2.add_argument("--out", "--uit", dest="uit", help="map voor beheerpagina en exports (standaard paden.beheer)")
        s2.set_defaults(func=functie)
    ib = sub.add_parser("inbox", help="inbox bekijken of een bericht als verwerkt markeren")
    ib.add_argument("actie", nargs="?", default="lijst", choices=["list", "write", "done", "lijst", "schrijf", "verwerkt"], metavar="{list,write,done}")
    ib.add_argument("bestand", nargs="?", help="(verwerkt) bestandsnaam uit de inbox")
    ib.add_argument("tekst", nargs="*", help="(schrijf) tekst")
    ib.add_argument("--ids", nargs="*", help="(verwerkt) ID's die eruit zijn voortgekomen")
    ib.add_argument("--json", action="store_true")
    ib.set_defaults(func=cmd_inbox)
    up = sub.add_parser("update", help="werk Vör bij vanuit GitHub (alleen fast-forward op main)")
    up.add_argument("--repo", help=argparse.SUPPRESS)
    groep = up.add_mutually_exclusive_group()
    groep.add_argument("--check", "--controleer", dest="controleer", action="store_true", help="alleen kijken of er een update is")
    groep.add_argument("--back", "--terug", dest="terug", action="store_true", help="terug naar de versie van vóór de laatste update")
    up.set_defaults(func=cmd_update)
    un = sub.add_parser("units", help="systemd-units van Vör installeren of bijwerken (sudo zonder wachtwoord)")
    un.add_argument("--repo", help=argparse.SUPPRESS)
    un.add_argument("--restart-bridge", "--herstart-brug", dest="herstart_brug", action="store_true", help="herstart ook vor-brug (nieuwe code na een update)")
    un.set_defaults(func=cmd_units)
    wk = sub.add_parser("watch", aliases=["waak"], help="waakhond: meld limieten en storingen (gewone code, geen tokens)")
    wk.add_argument("--dry-run", "--droog", dest="droog", action="store_true", help="laat zien wat er gemeld zou worden, zonder te sturen")
    wk.add_argument("--allow-background", "--mag-achtergrond", dest="mag_achtergrond", action="store_true",
                    help="mag achtergrondwerk nu starten? exit 0 ja, 1 nee (voor vor-nacht)")
    wk.set_defaults(func=cmd_waak)
    sub.add_parser("briefing", help="ochtendbriefing via Telegram (alleen als er iets is)").set_defaults(func=cmd_briefing)
    sub.add_parser("evening-question", aliases=["avondvraag"], help="de avondvraag via Telegram").set_defaults(func=cmd_avondvraag)
    br = sub.add_parser("brain-reset", help="schone start: back-up, daarna een lege brain (voor de productiestart)")
    br.add_argument("--confirm", "--bevestig", dest="bevestig", help="typ wis-alles om echt te wissen")
    br.add_argument("--include-sessions", "--ook-sessies", dest="ook_sessies", action="store_true", help="wis ook de gespreksgeschiedenis van de brug")
    br.set_defaults(func=cmd_brain_reset)
    sp = sub.add_parser("specialist", help="nieuwe specialisten (subagents) op voorstel")
    sp.add_argument("actie", choices=["propose", "list", "approve", "archive", "voorstel", "lijst", "goedkeur", "archiveer"], metavar="{propose,list,approve,archive}")
    sp.add_argument("naam", nargs="?")
    sp.add_argument("--description", "--beschrijving", dest="beschrijving")
    sp.add_argument("--tool", action="append")
    sp.add_argument("--model", default="haiku")
    sp.set_defaults(func=cmd_specialist)
    ka = sub.add_parser("card", aliases=["kaart"], help="de profielkaart: korte samenvatting van de eigenaar (F-32)")
    ka.add_argument("actie", choices=["show", "write", "needed", "clear", "toon", "schrijf", "nodig", "wis"], metavar="{show,write,needed,clear}", nargs="?", default="toon")
    ka.set_defaults(func=cmd_kaart)
    le = sub.add_parser("learn", aliases=["leer"], help="de nachtelijke leerlus: een skill van klasse A, met toets, budget en terugdraaien")
    le.set_defaults(func=cmd_leer)
    sk = sub.add_parser("skill", help="skills die Vör zelf maakt (klasse A) en hun concepten")
    sk.add_argument("actie", choices=["list", "create", "show", "adopt", "improve", "approve", "keep", "archive", "expire", "use", "revert", "sync", "lijst", "maak", "toon", "adopteer", "verbeter", "goedkeur", "behoud", "archiveer", "verval", "gebruik", "terugdraai"], metavar="{list,create,show,adopt,improve,approve,keep,archive,expire,use,revert,sync}")
    sk.add_argument("naam", nargs="?")
    sk.add_argument("--description", "--beschrijving", dest="beschrijving", help="bij maak: wanneer moet deze skill gebruikt worden")
    sk.add_argument("--evidence", "--bewijs", dest="bewijs", action="append", help="bij maak: gesprek, les of correctie waaruit de skill volgt (herhaalbaar)")
    sk.add_argument("--tool", action="append", help="bij maak: een leestool die de skill mag gebruiken (herhaalbaar)")
    sk.add_argument("--reason", "--reden", dest="reden", help="bij archiveer")
    sk.add_argument("--path", "--pad", dest="pad", help="bij adopteer: de map met SKILL.md binnen de repository (standaard de hoofdmap)")
    sk.set_defaults(func=cmd_skill)
    lb = sub.add_parser("learn-budget", aliases=["leerbudget"], help="procentpunten van de zevendaagse limiet die het leren deze week kostte")
    lb.add_argument("actie", nargs="?", choices=["show", "start", "stop", "allowed", "toon", "mag"], metavar="{show,start,stop,allowed}", default="toon")
    lb.add_argument("--task", "--taak", dest="taak", help="naam van de taak (bij start)")
    lb.add_argument("--kind", "--soort", dest="soort", choices=["leren", "onderhoud"], default="leren")
    lb.set_defaults(func=cmd_leerbudget)
    t = sub.add_parser("eval", aliases=["toets"], help="het geheugen meten met eigen vragen (nulmeting)")
    t.add_argument("actie", choices=["new", "list", "search", "run", "results", "nieuw", "lijst", "zoek", "draai", "uitslag"], metavar="{new,list,search,run,results}",
                   help="nieuw: voorbeeldbestand; lijst: de vragen; zoek: alleen het zoeken meten (zonder model); "
                        "draai: de vragen aan Vör stellen en beoordelen; uitslag: bewaarde runs vergelijken")
    t.add_argument("--question", "--vraag", dest="vraag", type=int, action="append", help="alleen deze vraag (herhaalbaar)")
    t.add_argument("--label", default="", help="korte aanduiding bij de run, bijvoorbeeld 'hook uit'")
    t.add_argument("--no-judge", "--zonder-oordeel", dest="zonder_oordeel", action="store_true", help="bij draai: niet vragen om goed of fout")
    t.add_argument("--repo", help=argparse.SUPPRESS)
    t.set_defaults(func=cmd_toets)
    vg = sub.add_parser("forget", aliases=["vergeet"], help="zet notities in het archief op jouw woord (niets wordt gewist)")
    vg.add_argument("id", nargs="+")
    vg.add_argument("--reason", "--reden", dest="reden", required=True, help="wat je zei, bijvoorbeeld 'testinhoud'")
    vg.set_defaults(func=cmd_vergeet)
    sub.add_parser("duplicates", aliases=["dubbelen"], help="mogelijke dubbele notities").set_defaults(func=cmd_dubbelen)
    cf = sub.add_parser("conflicts", aliases=["conflicten"], help="notities die elkaar tegenspreken")
    cf.add_argument("--json", action="store_true")
    cf.set_defaults(func=cmd_conflicten)
    sv = sub.add_parser("merge", aliases=["samenvoegen"], help="voeg twee notities over hetzelfde samen (oudste ID blijft)")
    sv.add_argument("behoud")
    sv.add_argument("weg")
    sv.set_defaults(func=cmd_samenvoegen)

    args, over = p.parse_known_args(argv)
    _normaliseer(args)
    if args.func is cmd_praat:
        args.claude_opties = over
    elif over:
        p.error(f"onbekende opties: {' '.join(over)}")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
