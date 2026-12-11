"""De leerlus (F-45, F-46): de nachtelijke stap waarin Vör zelf een skill van klasse A maakt, met alle remmen in code.

Volgorde (alles behalve de leraar zelf is gewone code):
  0. autonomie uit? budget (N-12) of leerbudget op? dan niets.
  1. skills die de proef niet halen, gaan naar het archief.
  2. basislijn: de laatste volledig beoordeelde toets (niet ouder dan 3 dagen), anders een nieuwe run.
  3. leerbudget start, de leraar draait, leerbudget stop.
  4. is er een skill bij gekomen: toets opnieuw. Slechter dan de basislijn? Dan draait code de wijziging terug.
  5. een korte melding voor de ochtend (wachtrij, door de waakhond verstuurd zodra de stille uren voorbij zijn).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import leerbudget, limiet, skills, toets, waak

BASISLIJN_MAX_OUD = timedelta(days=3)
OORDELAAR_MODEL = "haiku"


# ---------------------------------------------------------------- meldingen voor de ochtend


def _wachtrij(staat) -> Path:
    return Path(staat) / "leer-meldingen.json"


def wachtend(staat) -> dict[str, str]:
    try:
        return {k: v for k, v in json.loads(_wachtrij(staat).read_text(encoding="utf-8")).items() if isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def meld(staat, tekst: str, nu: datetime | None = None) -> None:
    rij = wachtend(staat)
    rij[(nu or datetime.now(timezone.utc)).strftime("%Y%m%d%H%M%S")] = tekst
    Path(staat).mkdir(parents=True, exist_ok=True)
    _wachtrij(staat).write_text(json.dumps(rij, ensure_ascii=False, indent=2), encoding="utf-8")


def afgehandeld(staat, sleutel: str) -> None:
    rij = wachtend(staat)
    if rij.pop(sleutel, None) is not None:
        _wachtrij(staat).write_text(json.dumps(rij, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- automatisch oordeel (Haiku, zonder tools)


def claude_oordelaar(prompt: str, *, claude: str | None = None, werkmap: Path, timeout: int = 120) -> str:
    """Een losse vraag aan Haiku, zonder tools en zonder Vörs eigen instructies. Geeft de tekst of ''."""
    if not claude:
        from .check import claude_pad

        claude = claude_pad()
    if not claude:
        return ""
    werkmap.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([claude, "-p", "--model", OORDELAAR_MODEL, "--output-format", "json", "--", prompt],
                           cwd=werkmap, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return str(json.loads(r.stdout).get("result", ""))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""


def automatisch_oordeel(rijen: list[dict], oordelaar) -> None:
    """Zet `oordeel` (True/False/None) per rij; een onduidelijk antwoord blijft None en telt niet mee."""
    for r in rijen:
        if r.get("fout") or not r.get("antwoord"):
            r["oordeel"] = False if r.get("fout") else None
            continue
        antwoord = oordelaar(
            "Je beoordeelt een antwoord. Zegt het antwoord inhoudelijk hetzelfde als het verwachte antwoord "
            "(extra woorden mogen, een andere of ontbrekende kernfeit niet)? Antwoord met alleen JA of NEE.\n\n"
            f"Vraag: {r['vraag']}\nVerwacht: {r['verwacht']}\nAntwoord: {r['antwoord']}").strip().upper()
        r["oordeel"] = True if antwoord.startswith("JA") else False if antwoord.startswith("NEE") else None
        r["beoordeeld_door"] = OORDELAAR_MODEL


def goed(run: dict) -> tuple[int, int]:
    b = [r for r in run["vragen"] if r.get("oordeel") is not None]
    return sum(1 for r in b if r["oordeel"]), len(b)


# ---------------------------------------------------------------- de lus


def basislijn(inst: dict, nu: datetime) -> dict | None:
    """De nieuwste beoordeelde draai-run van maximaal drie dagen oud."""
    for run in reversed(toets.runs(inst)):
        if run.get("modus") != "draai":
            continue
        try:
            oud = nu - datetime.fromisoformat(run["tijd"]).astimezone(timezone.utc)
        except (KeyError, ValueError):
            continue
        if oud <= BASISLIJN_MAX_OUD and goed(run)[1] >= max(1, len(run["vragen"]) - 1):
            return run
    return None


def leerlus(inst: dict, *, draai_toets, oordelaar, leraar, curator=None, nu: datetime | None = None, uit=None) -> str:
    """Eén nacht. `draai_toets()` geeft rijen (zonder oordeel), `leraar()` doet de agent-aanroep. Geeft een regel terug."""
    nu = nu or datetime.now(timezone.utc)
    uit = uit or sys.stdout
    staat = inst["paden"]["staat"]

    def zeg(tekst: str) -> str:
        print(tekst, file=uit)
        return tekst

    if inst.get("autonomie", "proef") == "uit":
        return zeg("leren: autonomie staat uit")
    for naam in skills.verval(inst, nu):
        meld(staat, f"Skill {naam} is na de proefperiode naar het archief gegaan (niet gebruikt).", nu)
    from . import specialisten

    for naam in specialisten.verval(inst, nu):
        meld(staat, f"Het voorstel voor specialist {naam} is verlopen (14 dagen zonder oordeel) en staat in het archief.", nu)
    mag, reden = waak.mag_achtergrond(inst, nu)
    if not mag:
        return zeg(f"leren overgeslagen: {reden}")
    mag, reden = leerbudget.mag_leren(inst, nu)
    if not mag:
        return zeg(f"leren overgeslagen: {reden}")

    voor = basislijn(inst, nu)
    if voor is None:
        rijen = draai_toets()
        automatisch_oordeel(rijen, oordelaar)
        toets.bewaar(inst, "draai", rijen, "leerlus", nu=nu.astimezone(), label="leerlus-basislijn")
        voor = {"vragen": rijen}
    sha_voor = skills.kop(inst)

    leerbudget.start(staat, "leraar", "leren", nu)
    try:
        leraar()
        if curator is not None and kandidaten_verbeteren(inst, nu):
            curator()
    finally:
        leerbudget.stop(staat, datetime.now(timezone.utc))
    wijzigingen = skills.eigen_wijzigingen_sinds(inst, sha_voor)
    if not wijzigingen:
        return zeg("leren: niets nieuws geleerd")
    namen = sorted({re.sub(r"^skill [a-z]+: (\S+).*$", r"\1", w) for w in wijzigingen})
    wat = ", ".join(namen)

    if all(w.startswith("skill concept:") for w in wijzigingen):   # alleen concepten: niets actiefs om te toetsen
        meld(staat, f"Concept-skill klaar voor jouw oordeel: {wat}. Stuur /goedkeur {namen[0]} of /archiveer {namen[0]}.", nu)
        return zeg(f"leren: concept {wat}")

    na_rijen = draai_toets()
    automatisch_oordeel(na_rijen, oordelaar)
    toets.bewaar(inst, "draai", na_rijen, "leerlus", nu=datetime.now().astimezone(), label="leerlus-na-" + "+".join(namen))
    g_voor, n_voor = goed(voor)
    g_na, n_na = goed({"vragen": na_rijen})
    if n_na and g_na < g_voor:
        # bewaar het bewijs vóór het terugdraaien: daarna bestaan nieuwe skills niet meer
        bewijs = {s["naam"]: s.get("bewijs", []) for s in skills.lijst(inst) if s["naam"] in namen}
        for _ in wijzigingen:
            skills.terugdraaien(inst)
        for naam in namen:
            skills.onthoud_geweigerd(inst, naam, bewijs.get(naam, []), "de toets werd slechter", nu)
        meld(staat, f"Ik wijzigde {wat}, maar de toets werd slechter ({g_voor}/{n_voor} → {g_na}/{n_na}). "
                    "Ik heb het teruggedraaid.", nu)
        return zeg(f"leren: {wat} teruggedraaid ({g_voor}/{n_voor} → {g_na}/{n_na})")
    soort = "Verbeterde skill" if any(w.startswith("skill verbeterd:") for w in wijzigingen) else "Nieuwe skill"
    meld(staat, f"{soort} op proef: {wat} (toets {g_voor}/{n_voor} → {g_na}/{n_na}). Stuur /terug om de laatste wijziging terug te draaien.", nu)
    return zeg(f"leren: {wat} actief op proef (toets {g_voor}/{n_voor} → {g_na}/{n_na})")


def kaartronde(inst: dict, geheugen, *, kaartmaker, nu: datetime | None = None, uit=None) -> str:
    """Houd de profielkaart bij (F-32): alleen bij genoeg nieuwe kennis en binnen de budgetten. Geeft een regel terug."""
    from . import kaart

    nu = nu or datetime.now(timezone.utc)
    uit = uit or sys.stdout
    staat = inst["paden"]["staat"]
    if inst.get("autonomie", "proef") == "uit":
        return "kaart: autonomie staat uit"
    ja, reden = kaart.nodig(geheugen, nu)
    if not ja:
        print(f"kaart: niet nodig ({reden})", file=uit)
        return "niet nodig"
    for poort in (waak.mag_achtergrond(inst, nu), leerbudget.mag_leren(inst, nu)):
        if not poort[0]:
            print(f"kaart overgeslagen: {poort[1]}", file=uit)
            return "overgeslagen"
    voor, _ = kaart.lees(geheugen.brain)
    leerbudget.start(staat, "kaartmaker", "leren", nu)
    try:
        kaartmaker()
    finally:
        leerbudget.stop(staat, datetime.now(timezone.utc))
    na, _ = kaart.lees(geheugen.brain)
    if na and na != voor:
        meld(staat, f"Ik heb je profielkaart bijgewerkt ({len(na)} tekens). Bekijk hem met /kaart; /kaart wis haalt hem weg.", nu)
        print("kaart: bijgewerkt", file=uit)
        return "bijgewerkt"
    print("kaart: ongewijzigd", file=uit)
    return "ongewijzigd"


def kandidaten_verbeteren(inst: dict, nu: datetime) -> list[str]:
    """Skills die vaak genoeg zijn gebruikt om te verbeteren en niet net zijn verbeterd (F-33)."""
    uit = []
    for s in skills.lijst(inst):
        if s.get("klasse") != "A" or int(s.get("gebruikt", 0)) < skills.MIN_GEBRUIK_VERBETEREN:
            continue
        if s.get("verbeterd") and nu - datetime.fromisoformat(s["verbeterd"]) < skills.VERBETER_PAUZE:
            continue
        uit.append(s["naam"])
    return uit


def draai_echt(inst: dict) -> str:
    """De lus met de echte onderdelen: Claude voor de toets, de oordelaar en de leraar."""
    from .brug import ClaudeUitvoerder
    from .check import claude_pad

    claude = claude_pad()
    uitvoerder = ClaudeUitvoerder()
    runtime = Path(inst["paden"]["runtime"])
    werk = Path(inst["paden"]["staat"]) / "toets" / "oordeel"

    def toets_draai():
        return toets.stel_vragen(inst, toets.lees_vragen(inst), uitvoerder)

    def oordelaar(prompt: str) -> str:
        return claude_oordelaar(prompt, claude=claude, werkmap=werk)

    def leraar():
        from . import limiet

        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("TELEGRAM_")}
        env.update(limiet.plugin_env(runtime))
        env["VOR_LEERLUS"] = "1"
        subprocess.run([claude or "claude", "-p", "--model", "sonnet", "--allowedTools",
                        "mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts",
                        "Bash(vor skill create:*)", "Bash(vor skill list)", "Bash(vor search:*)", "Bash(vor read:*)",
                        "--", "Laat de subagent leraar kijken of er uit de lessen en correcties een skill volgt."],
                       cwd=runtime, env=env, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)

    def curator():
        from . import limiet

        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("TELEGRAM_")}
        env.update(limiet.plugin_env(runtime))
        env["VOR_LEERLUS"] = "1"
        subprocess.run([claude or "claude", "-p", "--model", "sonnet", "--allowedTools",
                        "mcp__vor__search", "mcp__vor__read", "mcp__vor__search_conversations",
                        "Bash(vor skill improve:*)", "Bash(vor skill list)", "Bash(vor skill show:*)",
                        "Bash(vor search:*)", "Bash(vor read:*)",
                        "--", "Laat de subagent curator kijken of een vaak gebruikte skill beter kan."],
                       cwd=runtime, env=env, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)

    def kaartmaker():
        from . import limiet

        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("TELEGRAM_")}
        env.update(limiet.plugin_env(runtime))
        env["VOR_LEERLUS"] = "1"
        subprocess.run([claude or "claude", "-p", "--model", "sonnet", "--allowedTools",
                        "mcp__vor__search", "mcp__vor__read", "Bash(vor card show)", "Bash(vor card write)",
                        "Bash(vor search:*)", "Bash(vor read:*)",
                        "--", "Laat de subagent kaartmaker de profielkaart bijwerken."],
                       cwd=runtime, env=env, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)

    resultaat = leerlus(inst, draai_toets=toets_draai, oordelaar=oordelaar, leraar=leraar, curator=curator)
    from .geheugen import Geheugen

    g = Geheugen(inst["paden"]["brain"], kaders=None)
    try:
        kaartronde(inst, g, kaartmaker=kaartmaker)
    finally:
        g.sluit()
    return resultaat


def overzicht(inst: dict) -> dict:
    """Wat de beheerpagina over het leren toont (alleen lezen, gewone code)."""
    staat = inst["paden"]["staat"]
    meting = limiet.lees(staat)
    runs = [r for r in toets.runs(inst) if r.get("modus") == "draai"]
    g, n = goed(runs[-1]) if runs else (0, 0)
    return {
        "skills": {soort: skills.lijst(inst, soort) for soort in ("actief", "concepten", "archief")},
        "leerbudget": leerbudget.mag_leren(inst)[1],
        "limieten": limiet.samenvatting(meting) if meting and not limiet.is_oud(meting) else "",
        "toets": f"{g}/{n} goed ({runs[-1]['tijd'][:10]})" if runs else "nog niet gedraaid",
        "autonomie": inst.get("autonomie", "proef"),
    }
