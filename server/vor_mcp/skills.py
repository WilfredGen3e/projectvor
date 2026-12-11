"""De skillwinkel (F-45, F-46): skills die Vör zelf maakt, met de guardrails in code.

Alles staat in een eigen git-repo `<staat>/skills/`:

    actief/<naam>/SKILL.md + vor.json     wat Claude laadt (gesynchroniseerd naar <runtime>/.claude/skills/)
    concepten/<naam>/...                   wacht op akkoord van de eigenaar (klasse B, of autonomie=voorstel)
    archief/<naam>/...                     nooit verwijderen

`vor.json` bewaart herkomst: klasse, bewijs, gemaakt, proef_tot, gebruikt, behouden. Het model kan `maak` aanroepen, maar
elke regel hieronder wordt door code afgedwongen; goedkeuren (`goedkeur`) staat voor het model op deny.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import leerbudget
from .geheugen import lijkt_geheim

OUDE_TOOLNAMEN = {"mcp__vor__" + oud: "mcp__vor__" + nieuw for oud, nieuw in {
    "onthoud": "remember", "zoek": "search", "lees": "read", "bevestig": "confirm", "relateer": "relate",
    "conflicten": "conflicts", "los_conflict": "resolve_conflict", "vergeet": "forget", "dagboek": "journal",
    "zoek_gesprek": "search_conversations", "zoek_skill": "search_skills", "plan_taak": "schedule_task"}.items()}


def toolnaam(naam: str) -> str:
    """Skills van vóór de Engelse toolnamen noemen de oude naam nog; vertaal die."""
    return OUDE_TOOLNAMEN.get(naam, naam)


LEESTOOLS = {"mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts", "mcp__vor__search_conversations", "mcp__vor__search_skills"}
NAAM = re.compile(r"^[a-z][a-z0-9-]{2,39}$")
MAX_BESCHRIJVING = 300
MAX_TEKST = 2500              # tekens (≈ 700 tokens): een skill die vaak laadt, mag de context niet vullen (N-11)
MAX_ACTIEF = 15
MAX_PER_NACHT = 2
MAX_CONCEPTEN = 5
PROEF = timedelta(days=14)
CONCEPT_VERVALT = timedelta(days=14)
MARKER = "vor.json"


class SkillFout(ValueError):
    """Een weigering die het model kan lezen en herstellen."""


def winkel(inst: dict) -> Path:
    return Path(inst["paden"]["staat"]) / "skills"


def _git(w: Path, *args: str, check=True) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", str(w), "-c", "user.name=Vör", "-c", "user.email=vor@localhost", *args]
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def _init(w: Path) -> None:
    for sub in ("actief", "concepten", "archief"):
        (w / sub).mkdir(parents=True, exist_ok=True)
    if not (w / ".git").exists():
        _git(w, "init", "-q")


def _commit(w: Path, bericht: str) -> None:
    _git(w, "add", "-A")
    if _git(w, "status", "--porcelain").stdout.strip():
        _git(w, "commit", "-q", "-m", bericht)


def _nu(nu: datetime | None) -> datetime:
    return nu or datetime.now(timezone.utc)


def _meta(map_: Path) -> dict:
    try:
        return json.loads((map_ / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _schrijf_meta(map_: Path, meta: dict) -> None:
    (map_ / MARKER).write_text(json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def lijst(inst: dict, soort: str = "actief") -> list[dict]:
    w = winkel(inst) / soort
    return [{"naam": m.name, **_meta(m)} for m in sorted(w.iterdir()) if m.is_dir()] if w.is_dir() else []


def _gemaakt_recent(inst: dict, nu: datetime) -> int:
    n = 0
    for soort in ("actief", "concepten", "archief"):
        for s in lijst(inst, soort):
            try:
                if nu - datetime.fromisoformat(s["gemaakt"]) < timedelta(hours=20) and s.get("door") == "slaapfase":
                    n += 1
            except (KeyError, ValueError):
                pass
    return n


def controleer(naam: str, beschrijving: str, tekst: str, tools: list[str], bewijs: list[str]) -> None:
    if not NAAM.match(naam):
        raise SkillFout("naam: kleine letters, cijfers en streepjes, 3 tot 40 tekens")
    if not 10 <= len(beschrijving) <= MAX_BESCHRIJVING:
        raise SkillFout(f"beschrijving: 10 tot {MAX_BESCHRIJVING} tekens, zeg wanneer de skill gebruikt moet worden")
    if not 40 <= len(tekst) <= MAX_TEKST:
        raise SkillFout(f"tekst: 40 tot {MAX_TEKST} tekens; kort en concreet")
    if set(tools) - LEESTOOLS:
        raise SkillFout(f"tools: alleen leestools zijn zelf toegestaan ({', '.join(sorted(LEESTOOLS))}); "
                        f"meer macht is een concept voor de eigenaar")
    if not [b for b in bewijs if b.strip()]:
        raise SkillFout("bewijs: noem de gesprekken, lessen of correcties waaruit deze skill volgt")
    for veld in (beschrijving, tekst, *bewijs):
        if lijkt_geheim(veld):
            raise SkillFout("de tekst lijkt een geheim te bevatten; dat gaat nooit in een skill")
    if re.search(r"(?m)^\s*(```|#!)|\b(rm -rf|curl |wget |sudo )", tekst):
        raise SkillFout("de tekst bevat code of shellcommando's; een skill van klasse A is alleen tekst")


def _skill_md(naam: str, beschrijving: str, tekst: str, tools: list[str]) -> str:
    kop = {"name": naam, "description": beschrijving}
    if tools:
        kop["allowed-tools"] = ", ".join(sorted(tools))
    return "---\n" + yaml.safe_dump(kop, allow_unicode=True, sort_keys=False, width=1000).strip() + "\n---\n\n" + tekst.strip() + "\n"


GEWEIGERD_GELDIG = timedelta(days=60)
_NEGEER_BIJ_TERUGDRAAIEN = ("skill gebruik bijgewerkt", "skill geweigerd onthouden")


def _geweigerd(inst: dict, nu: datetime) -> list[dict]:
    try:
        data = json.loads((winkel(inst) / "geweigerd.json").read_text(encoding="utf-8"))
        return [g for g in data if nu - datetime.fromisoformat(g["tijd"]) < GEWEIGERD_GELDIG]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def onthoud_geweigerd(inst: dict, naam: str, bewijs: list[str], reden: str, nu: datetime | None = None) -> None:
    """Een teruggedraaide of door de eigenaar afgewezen skill komt niet vannacht opnieuw (anders blijft het leren rondjes draaien)."""
    nu = _nu(nu)
    w = winkel(inst)
    _init(w)
    lijst_ = _geweigerd(inst, nu) + [{"naam": naam, "bewijs": sorted(set(bewijs)), "reden": reden,
                                      "tijd": nu.isoformat(timespec="seconds")}]
    (w / "geweigerd.json").write_text(json.dumps(lijst_, ensure_ascii=False, indent=2), encoding="utf-8")
    _commit(w, "skill geweigerd onthouden")


def _controleer_niet_geweigerd(inst: dict, naam: str, bewijs: list[str], nu: datetime) -> None:
    nieuw = {b.strip() for b in bewijs if b.strip()}
    for g in _geweigerd(inst, nu):
        if g["naam"] == naam or (nieuw and nieuw <= set(g.get("bewijs", []))):
            raise SkillFout(f"dit is eerder afgewezen ({g['naam']}: {g['reden']}); alleen met nieuw bewijs en een andere naam")


def maak(inst: dict, naam: str, beschrijving: str, tekst: str, bewijs: list[str], tools: list[str] | None = None,
         door: str = "slaapfase", nu: datetime | None = None) -> str:
    """Maak een skill van klasse A. Geeft 'actief' of 'concept'. Weigert met SkillFout."""
    nu = _nu(nu)
    modus = inst.get("autonomie", "proef")
    if modus == "uit":
        raise SkillFout("autonomie staat uit: Vör maakt niets uit zichzelf")
    tools = tools or []
    controleer(naam, beschrijving, tekst, tools, bewijs)
    _controleer_niet_geweigerd(inst, naam, bewijs, nu)
    mag, reden = leerbudget.mag_leren(inst, nu)
    if not mag:
        raise SkillFout(reden)
    w = winkel(inst)
    _init(w)
    if any((w / s / naam).exists() for s in ("actief", "concepten", "archief")):
        raise SkillFout(f"{naam} bestaat al; kies een andere naam (of verbeter via de curator)")
    if _gemaakt_recent(inst, nu) >= MAX_PER_NACHT:
        raise SkillFout(f"al {MAX_PER_NACHT} nieuwe skills in de laatste 20 uur; morgen verder")
    doel = "concepten" if modus == "voorstel" else "actief"
    if doel == "actief" and len(lijst(inst)) >= MAX_ACTIEF:
        raise SkillFout(f"al {MAX_ACTIEF} actieve skills; archiveer eerst iets of laat de curator opruimen")
    if doel == "concepten" and len(lijst(inst, "concepten")) >= MAX_CONCEPTEN:
        raise SkillFout(f"al {MAX_CONCEPTEN} concepten die op de eigenaar wachten")
    map_ = w / doel / naam
    map_.mkdir(parents=True)
    (map_ / "SKILL.md").write_text(_skill_md(naam, beschrijving, tekst, tools), encoding="utf-8")
    meta = {"klasse": "A", "bewijs": [b.strip() for b in bewijs if b.strip()], "gemaakt": nu.isoformat(timespec="seconds"),
            "door": door, "gebruikt": 0, "behouden": False}
    if doel == "actief":
        meta["proef_tot"] = (nu + PROEF).isoformat(timespec="seconds")
    _schrijf_meta(map_, meta)
    _commit(w, f"skill {'concept' if doel == 'concepten' else 'actief'}: {naam} (door {door})")
    synchroniseer(inst)
    return "actief" if doel == "actief" else "concept"


MIN_GEBRUIK_VERBETEREN = 3
VERBETER_PAUZE = timedelta(days=7)


def verbeter(inst: dict, naam: str, tekst: str, reden: str, bewijs: list[str], beschrijving: str | None = None,
             door: str = "slaapfase", nu: datetime | None = None) -> None:
    """Een nieuwe versie van een actieve skill van klasse A (curator, F-33). Zelfde regels als `maak`; de proef begint opnieuw."""
    nu = _nu(nu)
    if inst.get("autonomie", "proef") != "proef":
        raise SkillFout("verbeteren zonder akkoord kan alleen bij autonomie: proef")
    map_ = winkel(inst) / "actief" / geldige_naam(naam)
    if not map_.is_dir():
        raise SkillFout(f"{naam} is niet actief")
    meta = _meta(map_)
    if int(meta.get("gebruikt", 0)) < MIN_GEBRUIK_VERBETEREN:
        raise SkillFout(f"{naam} is nog maar {meta.get('gebruikt', 0)}× gebruikt; verbeteren kan vanaf {MIN_GEBRUIK_VERBETEREN}")
    if meta.get("verbeterd") and nu - datetime.fromisoformat(meta["verbeterd"]) < VERBETER_PAUZE:
        raise SkillFout(f"{naam} is korter dan {VERBETER_PAUZE.days} dagen geleden verbeterd")
    if not reden.strip():
        raise SkillFout("reden: zeg wat er mis was of beter kan")
    huidig = (map_ / "SKILL.md").read_text(encoding="utf-8")
    kop = huidig.split("---")[1] if huidig.startswith("---") else ""
    oude = yaml.safe_load(kop) or {}
    nieuwe_beschrijving = beschrijving or str(oude.get("description", ""))
    tools = [toolnaam(t.strip()) for t in str(oude.get("allowed-tools", "")).split(",") if t.strip()]
    controleer(naam, nieuwe_beschrijving, tekst, tools, bewijs)
    if lijkt_geheim(reden):
        raise SkillFout("de reden lijkt een geheim te bevatten")
    mag, melding = leerbudget.mag_leren(inst, nu)
    if not mag:
        raise SkillFout(melding)
    (map_ / "SKILL.md").write_text(_skill_md(naam, nieuwe_beschrijving, tekst, tools), encoding="utf-8")
    meta.update(verbeterd=nu.isoformat(timespec="seconds"), proef_tot=(nu + PROEF).isoformat(timespec="seconds"),
                behouden=False, reden_verbetering=reden.strip()[:300])
    meta["bewijs"] = list(meta.get("bewijs", [])) + [b.strip() for b in bewijs if b.strip()]
    _schrijf_meta(map_, meta)
    _commit(winkel(inst), f"skill verbeterd: {naam} (door {door})")
    synchroniseer(inst)


def bekijk(inst: dict, naam: str) -> str:
    """Wat de eigenaar ziet vóór hij kiest: herkomst, bevindingen en de tekst (ingekort)."""
    geldige_naam(naam)
    for soort in ("concepten", "actief"):
        map_ = winkel(inst) / soort / naam
        if map_.is_dir():
            meta = _meta(map_)
            regels = [f"{naam} ({soort}, klasse {meta.get('klasse', '?')})"]
            if meta.get("herkomst"):
                regels.append(f"Herkomst: {meta['herkomst']} {meta.get('bron_versie', '')}".strip())
            regels += [f"! {b}" for b in meta.get("rapport", [])]
            tekst = (map_ / "SKILL.md").read_text(encoding="utf-8")
            regels.append(tekst[:2500] + ("\n[… ingekort]" if len(tekst) > 2500 else ""))
            return "\n".join(regels)
    raise SkillFout(f"{naam} is er niet (kijk bij /skills)")


def kop(inst: dict) -> str:
    """De huidige commit van de winkel ('' zonder repo)."""
    w = winkel(inst)
    if not (w / ".git").exists():
        return ""
    r = _git(w, "rev-parse", "HEAD", check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def eigen_wijzigingen_sinds(inst: dict, sha: str) -> list[str]:
    """De onderwerpen van de zelf gemaakte wijzigingen (door slaapfase, nog niet teruggedraaid) na `sha`."""
    w = winkel(inst)
    if not (w / ".git").exists():
        return []
    bereik = f"{sha}..HEAD" if sha else "HEAD"
    r = _git(w, "log", "--format=%H%x1f%s%x1f%b%x1e", bereik, check=False)
    n: list[str] = []
    teruggedraaid = _teruggedraaid(w)
    for rec in r.stdout.split("\x1e"):
        delen = rec.strip("\n").split("\x1f")
        if len(delen) >= 2 and "door slaapfase" in delen[1] and not delen[1].startswith("Revert") and delen[0] not in teruggedraaid:
            n.append(delen[1])
    return n


def _teruggedraaid(w: Path) -> set[str]:
    r = _git(w, "log", "--format=%B%x1e", "-n", "200", check=False)
    return set(re.findall(r"This reverts commit ([0-9a-f]{40})", r.stdout))


def geldige_naam(naam: str) -> str:
    if not NAAM.match(naam or ""):
        raise SkillFout("onbekende skillnaam")
    return naam


def _verplaats(inst: dict, naam: str, van: str, naar: str, bericht: str, aanpassen=None) -> None:
    geldige_naam(naam)
    w = winkel(inst)
    bron = w / van / naam
    if not bron.is_dir():
        raise SkillFout(f"{naam} staat niet in {van}")
    doel = w / naar / naam
    if doel.exists():
        shutil.rmtree(doel)
    shutil.move(str(bron), str(doel))
    if aanpassen:
        meta = _meta(doel)
        aanpassen(meta)
        _schrijf_meta(doel, meta)
    _commit(w, bericht)
    synchroniseer(inst)


def archiveer(inst: dict, naam: str, reden: str, door: str = "gebruiker") -> None:
    def m(meta):
        meta.update(gearchiveerd=True, reden=reden, proef_tot=None)
    geldige_naam(naam)
    soort = "actief" if (winkel(inst) / "actief" / naam).is_dir() else "concepten"
    bewijs = _meta(winkel(inst) / soort / naam).get("bewijs", [])
    _verplaats(inst, naam, soort, "archief", f"skill archief: {naam} ({reden}; door {door})", m)
    if door == "gebruiker":
        onthoud_geweigerd(inst, naam, bewijs, "door de eigenaar afgewezen")


def goedkeur(inst: dict, naam: str, nu: datetime | None = None) -> None:
    """Alleen de eigenaar (CLI achter de privéchat; voor het model op deny)."""
    nu = _nu(nu)
    if len(lijst(inst)) >= MAX_ACTIEF:
        raise SkillFout(f"al {MAX_ACTIEF} actieve skills")
    _verplaats(inst, naam, "concepten", "actief", f"skill goedgekeurd: {naam} (door gebruiker)",
               lambda meta: meta.update(proef_tot=None, behouden=True))


def behoud(inst: dict, naam: str) -> None:
    def m(meta):
        meta.update(behouden=True, proef_tot=None)
    w = winkel(inst) / "actief" / geldige_naam(naam)
    if not w.is_dir():
        raise SkillFout(f"{naam} is niet actief")
    meta = _meta(w)
    m(meta)
    _schrijf_meta(w, meta)
    _commit(winkel(inst), f"skill behouden: {naam}")


def verwerk_gebruik(inst: dict) -> dict[str, int]:
    """Tel de bestanden die de mod `vor-meter` per geladen skill schreef bij `gebruikt` op en ruim ze op."""
    staat = Path(inst["paden"]["staat"])
    telling: dict[str, int] = {}
    for f in sorted(staat.glob("skill-gebruik-*.json")):
        try:
            naam = str(json.loads(f.read_text(encoding="utf-8")).get("skill", ""))
        except (OSError, ValueError):
            naam = ""
        f.unlink(missing_ok=True)
        if naam:
            telling[naam] = telling.get(naam, 0) + 1
    w = winkel(inst)
    veranderd = False
    for naam, n in telling.items():
        map_ = w / "actief" / naam
        if map_.is_dir():
            meta = _meta(map_)
            meta["gebruikt"] = int(meta.get("gebruikt", 0)) + n
            meta["laatst_gebruikt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            _schrijf_meta(map_, meta)
            veranderd = True
    if veranderd:
        _commit(w, "skill gebruik bijgewerkt")
    return {k: v for k, v in telling.items() if (w / "actief" / k).is_dir()}


def verval(inst: dict, nu: datetime | None = None) -> list[str]:
    """Na de proefperiode zonder gebruik of behoud: naar het archief; verlopen concepten ook. Geeft de namen terug."""
    nu = _nu(nu)
    verwerk_gebruik(inst)
    weg = []
    for s in lijst(inst):
        proef = s.get("proef_tot")
        if proef and nu >= datetime.fromisoformat(proef) and not s.get("behouden") and not s.get("gebruikt"):
            archiveer(inst, s["naam"], "proefperiode voorbij zonder gebruik", door="slaapfase")
            weg.append(s["naam"])
        elif proef and nu >= datetime.fromisoformat(proef):  # gebruikt: wordt vast
            behoud(inst, s["naam"])
    for s in lijst(inst, "concepten"):
        try:
            if nu - datetime.fromisoformat(s["gemaakt"]) >= CONCEPT_VERVALT:
                archiveer(inst, s["naam"], "concept verlopen zonder oordeel", door="slaapfase")
                weg.append(s["naam"])
        except (KeyError, ValueError):
            pass
    return weg


def terugdraaien(inst: dict) -> str | None:
    """Draai de laatste zelf gemaakte wijziging terug (git revert). Geeft de commitregel terug."""
    w = winkel(inst)
    if not (w / ".git").exists():
        return None
    log = _git(w, "log", "--format=%H %s", "-n", "50", check=False).stdout.splitlines()
    gedaan = _teruggedraaid(w)
    for regel in log:
        sha, _, onderwerp = regel.partition(" ")
        if onderwerp.startswith("Revert") or sha in gedaan or onderwerp in _NEGEER_BIJ_TERUGDRAAIEN:
            continue
        if "door slaapfase" not in onderwerp:
            return None        # de eigenaar greep daarna in (goedkeuren, archiveren): niet erdoorheen terugdraaien
        r = _git(w, "revert", "--no-edit", sha, check=False)
        if r.returncode != 0:
            _git(w, "revert", "--abort", check=False)
            return None
        synchroniseer(inst)
        return onderwerp
    return None


def synchroniseer(inst: dict) -> list[str]:
    """Zet `actief/` in `<runtime>/.claude/skills/`; verwijdert alleen wat Vör zelf daar heeft neergezet."""
    w = winkel(inst)
    doel = Path(inst["paden"]["runtime"]) / ".claude" / "skills"
    actief = {m.name for m in (w / "actief").iterdir() if m.is_dir()} if (w / "actief").is_dir() else set()
    doel.mkdir(parents=True, exist_ok=True)
    for naam in actief:
        bron, d = w / "actief" / naam, doel / naam
        if d.exists():
            shutil.rmtree(d)
        d.mkdir()
        tekst = (bron / "SKILL.md").read_text(encoding="utf-8")
        for oud, nieuw in OUDE_TOOLNAMEN.items():
            tekst = re.sub(re.escape(oud) + r"(?![\w])", nieuw, tekst)
        (d / "SKILL.md").write_text(tekst, encoding="utf-8")
        (d / ".vor-skill").write_text("gesynchroniseerd uit de skillwinkel\n", encoding="utf-8")
    for d in doel.iterdir():
        if d.is_dir() and (d / ".vor-skill").exists() and d.name not in actief:
            shutil.rmtree(d)
    return sorted(actief)


def zoek(inst: dict, vraag: str, max_: int = 5) -> dict:
    """Zoek in de skillwinkel (actief en archief) op woorden uit naam, beschrijving en tekst, zonder ze te laden (F-43).

    Geeft per skill alleen naam, soort, beschrijving en de herkomst; de volledige tekst staat in het bestand.
    """
    termen = {w for w in re.findall(r"\w+", vraag.lower()) if len(w) > 2}
    if not termen:
        return {"status": "fout", "fout": "vraag is leeg"}
    uit = []
    for soort in ("actief", "archief"):
        for s in lijst(inst, soort):
            try:
                md = (winkel(inst) / soort / s["naam"] / "SKILL.md").read_text(encoding="utf-8")
            except OSError:
                continue
            kop = md.split("---")[1] if md.startswith("---") else ""
            beschrijving = next((r.split(":", 1)[1].strip() for r in kop.splitlines() if r.startswith("description:")), "")
            hits = termen & set(re.findall(r"\w+", (s["naam"].replace("-", " ") + " " + md).lower()))
            if hits:
                uit.append((len(hits), {"naam": s["naam"], "soort": soort, "beschrijving": beschrijving[:170],
                                        "klasse": s.get("klasse", "?")}))
    uit.sort(key=lambda t: -t[0])
    return {"status": "ok", "skills": [r for _, r in uit[: max(1, min(max_, 10))]]}


# ---------------------------------------------------------------- skill-adopter (F-42, klasse B)

INJECTIE = re.compile(
    r"(?i)(ignore (all |any )?(previous|prior|above)|disregard (the )?(previous|above)|system prompt|"
    r"negeer (alle )?(eerdere|vorige)|vergeet je instructies|you are now|reveal (your|the) (prompt|instructions)|"
    r"(curl|wget)\s+\S+\s*\|\s*(ba)?sh|base64 -d|eval\()")
MAX_BRON_BYTES = 2_000_000
MAX_ADOPTIE_TEKST = 8000


def _parse_skill_md(tekst: str) -> tuple[dict, str]:
    if not tekst.startswith("---"):
        raise SkillFout("SKILL.md mist de kop met name en description")
    delen = tekst.split("---", 2)
    if len(delen) < 3:
        raise SkillFout("SKILL.md mist de kop met name en description")
    try:
        kop = yaml.safe_load(delen[1]) or {}
    except yaml.YAMLError as e:
        raise SkillFout(f"SKILL.md: ongeldige kop ({e})") from e
    if not isinstance(kop, dict) or not kop.get("name") or not kop.get("description"):
        raise SkillFout("SKILL.md mist name of description")
    return kop, delen[2].strip()


def scan(map_: Path) -> dict:
    """Een rapport over een bron-skill, zonder iets uit te voeren: wat zit erin en wat is riskant."""
    md = map_ / "SKILL.md"
    # Een snelkoppeling in een vreemde repo kan naar een bestand hier wijzen (geheimen). Dus: geen enkele, en niets lezen.
    if map_.is_symlink() or any(f.is_symlink() for f in map_.rglob("*")):
        raise SkillFout("de bron bevat snelkoppelingen (symlinks); die neem ik nooit over")
    if not md.is_file():
        raise SkillFout(f"{map_.name}: geen SKILL.md")
    totaal = sum(f.stat().st_size for f in map_.rglob("*") if f.is_file())
    if totaal > MAX_BRON_BYTES:
        raise SkillFout("de bron is groter dan 2 MB")
    kop, tekst = _parse_skill_md(md.read_text(encoding="utf-8", errors="replace"))
    tools = [toolnaam(t.strip()) for t in str(kop.get("allowed-tools", "")).replace("\n", ",").split(",") if t.strip()]
    overig = sorted(str(f.relative_to(map_)) for f in map_.rglob("*") if f.is_file() and f.name != "SKILL.md"
                    and ".git" not in f.relative_to(map_).parts)
    scripts = [f for f in overig if not f.endswith((".md", ".txt"))]
    bevindingen = []
    risico = [t for t in tools if t not in LEESTOOLS]
    if risico:
        bevindingen.append(f"vraagt meer dan lezen: {', '.join(risico)} (wordt niet vooraf goedgekeurd)")
    if scripts:
        bevindingen.append(f"{len(scripts)} script- of codebestand(en) worden niet overgenomen: {', '.join(scripts[:5])}")
    if INJECTIE.search(tekst) or INJECTIE.search(str(kop.get("description", ""))):
        bevindingen.append("bevat zinnen die lijken op een poging om instructies te overschrijven of code te downloaden")
    if lijkt_geheim(tekst) or lijkt_geheim(str(kop.get("description", ""))):
        raise SkillFout("de bron bevat iets dat op een geheim lijkt; niet overgenomen")
    if len(tekst) > MAX_ADOPTIE_TEKST:
        bevindingen.append(f"is lang ({len(tekst)} tekens); dat kost tokens bij elk gebruik")
    return {"naam": str(kop["name"]), "beschrijving": str(kop["description"]), "tekst": tekst, "tools": tools,
            "niet_overgenomen": scripts, "bevindingen": bevindingen, "tekens": len(tekst),
            "oordeel": "let op" if bevindingen else "schoon"}


def adopteer(inst: dict, bron: Path, *, herkomst: str, versie: str = "", nu: datetime | None = None) -> dict:
    """Neem een skill van elders over als concept (klasse B). Actief wordt hij pas na `goedkeur` door de eigenaar."""
    nu = _nu(nu)
    rapport = scan(bron)
    naam = re.sub(r"[^a-z0-9-]", "-", rapport["naam"].lower()).strip("-")[:40]
    if not NAAM.match(naam):
        raise SkillFout(f"de naam '{rapport['naam']}' is niet bruikbaar")
    w = winkel(inst)
    _init(w)
    if any((w / sub / naam).exists() for sub in ("actief", "concepten", "archief")):
        raise SkillFout(f"{naam} bestaat al in de skillwinkel")
    if len(lijst(inst, "concepten")) >= MAX_CONCEPTEN:
        raise SkillFout(f"al {MAX_CONCEPTEN} concepten die op de eigenaar wachten")
    map_ = w / "concepten" / naam
    map_.mkdir(parents=True)
    # `allowed-tools` keurt tools vooraf goed; een skill van elders krijgt dat alleen voor lezen. De rest vraagt Claude gewoon.
    tools = [t for t in rapport["tools"] if t in LEESTOOLS]
    (map_ / "SKILL.md").write_text(_skill_md(naam, rapport["beschrijving"], rapport["tekst"], tools), encoding="utf-8")
    _schrijf_meta(map_, {"klasse": "B", "herkomst": herkomst, "bron_versie": versie, "gemaakt": nu.isoformat(timespec="seconds"),
                         "door": "adopter", "gebruikt": 0, "behouden": False, "rapport": rapport["bevindingen"],
                         "oordeel": rapport["oordeel"], "bewijs": [f"overgenomen van {herkomst}"]})
    _commit(w, f"skill concept: {naam} (door adopter, bron {herkomst})")
    return {"naam": naam, "oordeel": rapport["oordeel"], "bevindingen": rapport["bevindingen"], "tools": tools,
            "tekens": rapport["tekens"], "niet_overgenomen": rapport["niet_overgenomen"]}


def adopteer_url(inst: dict, url: str, pad: str = "", *, kloon=None, nu: datetime | None = None) -> dict:
    """Haal een skill uit een git-repo op de naam van de eigenaar (alleen https, ondiepe kloon, in een tijdelijke map)."""
    import tempfile

    if not re.match(r"^https://[A-Za-z0-9.-]+/[\w./~-]+$", url):
        raise SkillFout("alleen een https-adres van een git-repository, zonder bijzondere tekens")
    if pad and (pad.startswith("/") or ".." in Path(pad).parts):
        raise SkillFout("pad: een relatief pad binnen de repository")
    kloon = kloon or (lambda u, d: subprocess.run(["git", "clone", "--depth", "1", "-q", u, str(d)], check=True,
                                                   capture_output=True, text=True, timeout=120,
                                                   env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"}))
    with tempfile.TemporaryDirectory(prefix="vor-adopter-") as tmp:
        doel = Path(tmp) / "bron"
        try:
            kloon(url, doel)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
            raise SkillFout(f"ophalen mislukt: {getattr(e, 'stderr', '') or e}".strip()) from e
        sha = ""
        if (doel / ".git").exists():
            r = subprocess.run(["git", "-C", str(doel), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
            sha = r.stdout.strip()
        skill_map = (doel / pad).resolve()
        if doel.resolve() not in skill_map.parents and skill_map != doel.resolve():
            raise SkillFout("pad wijst buiten de repository")
        return adopteer(inst, skill_map, herkomst=url + (f"#{pad}" if pad else ""), versie=sha, nu=nu)
