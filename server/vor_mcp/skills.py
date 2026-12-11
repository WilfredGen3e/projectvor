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

from . import learn_budget
from .memory import looks_secret

FORMER_TOOL_NAMES = {"mcp__vor__" + old: "mcp__vor__" + new for old, new in {
    "remember": "remember", "search": "search", "read": "read", "confirm": "confirm", "relate": "relate",
    "conflicts": "conflicts", "resolve_conflict": "resolve_conflict", "forget": "forget", "journal": "journal",
    "search_conversations": "search_conversations", "search_skills": "search_skills", "schedule_task": "schedule_task"}.items()}


def tool_name(name: str) -> str:
    """Skills van vóór de Engelse toolnamen noemen de oude naam nog; vertaal die."""
    return FORMER_TOOL_NAMES.get(name, name)


READ_TOOLS = {"mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts", "mcp__vor__search_conversations", "mcp__vor__search_skills"}
NAME = re.compile(r"^[a-z][a-z0-9-]{2,39}$")
MAX_DESCRIPTION = 300
MAX_TEXT = 2500              # tekens (≈ 700 tokens): een skill die vaak laadt, mag de context niet vullen (N-11)
MAX_ACTIVE = 15
MAX_PER_NIGHT = 2
MAX_DRAFTS = 5
TRIAL = timedelta(days=14)
DRAFT_EXPIRES = timedelta(days=14)
MARKER = "vor.json"


class SkillError(ValueError):
    """Een weigering die het model kan lezen en herstellen."""


def skill_store(inst: dict) -> Path:
    return Path(inst["paths"]["state"]) / "skills"


def _git(w: Path, *args: str, check=True) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", str(w), "-c", "user.name=Vör", "-c", "user.email=vor@localhost", *args]
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def _init(w: Path) -> None:
    for sub in ("active", "drafts", "archive"):
        (w / sub).mkdir(parents=True, exist_ok=True)
    if not (w / ".git").exists():
        _git(w, "init", "-q")


def _commit(w: Path, message: str) -> None:
    _git(w, "add", "-A")
    if _git(w, "status", "--porcelain").stdout.strip():
        _git(w, "commit", "-q", "-m", message)


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def _meta(dir_: Path) -> dict:
    try:
        return json.loads((dir_ / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_meta(dir_: Path, meta: dict) -> None:
    (dir_ / MARKER).write_text(json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def items(inst: dict, kind: str = "active") -> list[dict]:
    w = skill_store(inst) / kind
    return [{"name": m.name, **_meta(m)} for m in sorted(w.iterdir()) if m.is_dir()] if w.is_dir() else []


def _made_recent(inst: dict, now: datetime) -> int:
    n = 0
    for kind in ("active", "drafts", "archive"):
        for s in items(inst, kind):
            try:
                if now - datetime.fromisoformat(s["made"]) < timedelta(hours=20) and s.get("by") == "sleep_phase":
                    n += 1
            except (KeyError, ValueError):
                pass
    return n


def check(name: str, description: str, text: str, tools: list[str], evidence: list[str]) -> None:
    if not NAME.match(name):
        raise SkillError("naam: kleine letters, cijfers en streepjes, 3 tot 40 tekens")
    if not 10 <= len(description) <= MAX_DESCRIPTION:
        raise SkillError(f"beschrijving: 10 tot {MAX_DESCRIPTION} tekens, zeg wanneer de skill gebruikt moet worden")
    if not 40 <= len(text) <= MAX_TEXT:
        raise SkillError(f"tekst: 40 tot {MAX_TEXT} tekens; kort en concreet")
    if set(tools) - READ_TOOLS:
        raise SkillError(f"tools: alleen leestools zijn zelf toegestaan ({', '.join(sorted(READ_TOOLS))}); "
                        f"meer macht is een concept voor de eigenaar")
    if not [b for b in evidence if b.strip()]:
        raise SkillError("bewijs: noem de gesprekken, lessen of correcties waaruit deze skill volgt")
    for field in (description, text, *evidence):
        if looks_secret(field):
            raise SkillError("de tekst lijkt een geheim te bevatten; dat gaat nooit in een skill")
    if re.search(r"(?m)^\s*(```|#!)|\b(rm -rf|curl |wget |sudo )", text):
        raise SkillError("de tekst bevat code of shellcommando's; een skill van klasse A is alleen tekst")


def _skill_md(name: str, description: str, text: str, tools: list[str]) -> str:
    header = {"name": name, "description": description}
    if tools:
        header["allowed-tools"] = ", ".join(sorted(tools))
    return "---\n" + yaml.safe_dump(header, allow_unicode=True, sort_keys=False, width=1000).strip() + "\n---\n\n" + text.strip() + "\n"


REFUSED_VALID = timedelta(days=60)
_NEGEER_UPDATE_REVERT = ("skill gebruik bijgewerkt", "skill geweigerd onthouden")


def _refused(inst: dict, now: datetime) -> list[dict]:
    try:
        data = json.loads((skill_store(inst) / "refused.json").read_text(encoding="utf-8"))
        return [g for g in data if now - datetime.fromisoformat(g["time"]) < REFUSED_VALID]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def remember_refused(inst: dict, name: str, evidence: list[str], reason: str, now: datetime | None = None) -> None:
    """Een teruggedraaide of door de eigenaar afgewezen skill komt niet vannacht opnieuw (anders blijft het leren rondjes draaien)."""
    now = _now(now)
    w = skill_store(inst)
    _init(w)
    items_ = _refused(inst, now) + [{"name": name, "evidence": sorted(set(evidence)), "reason": reason,
                                      "time": now.isoformat(timespec="seconds")}]
    (w / "refused.json").write_text(json.dumps(items_, ensure_ascii=False, indent=2), encoding="utf-8")
    _commit(w, "skill geweigerd onthouden")


def _check_not_refused(inst: dict, name: str, evidence: list[str], now: datetime) -> None:
    new = {b.strip() for b in evidence if b.strip()}
    for g in _refused(inst, now):
        if g["name"] == name or (new and new <= set(g.get("evidence", []))):
            raise SkillError(f"dit is eerder afgewezen ({g['name']}: {g['reason']}); alleen met nieuw bewijs en een andere naam")


def create(inst: dict, name: str, description: str, text: str, evidence: list[str], tools: list[str] | None = None,
         by: str = "sleep_phase", now: datetime | None = None) -> str:
    """Maak een skill van klasse A. Geeft 'actief' of 'concept'. Weigert met SkillFout."""
    now = _now(now)
    mode = inst.get("autonomy", "trial")
    if mode == "out":
        raise SkillError("autonomie staat uit: Vör maakt niets uit zichzelf")
    tools = tools or []
    check(name, description, text, tools, evidence)
    _check_not_refused(inst, name, evidence, now)
    may, reason = learn_budget.may_learning(inst, now)
    if not may:
        raise SkillError(reason)
    w = skill_store(inst)
    _init(w)
    if any((w / s / name).exists() for s in ("active", "drafts", "archive")):
        raise SkillError(f"{name} bestaat al; kies een andere naam (of verbeter via de curator)")
    if _made_recent(inst, now) >= MAX_PER_NIGHT:
        raise SkillError(f"al {MAX_PER_NIGHT} nieuwe skills in de laatste 20 uur; morgen verder")
    target = "drafts" if mode == "proposal" else "active"
    if target == "active" and len(items(inst)) >= MAX_ACTIVE:
        raise SkillError(f"al {MAX_ACTIVE} actieve skills; archiveer eerst iets of laat de curator opruimen")
    if target == "drafts" and len(items(inst, "drafts")) >= MAX_DRAFTS:
        raise SkillError(f"al {MAX_DRAFTS} concepten die op de eigenaar wachten")
    dir_ = w / target / name
    dir_.mkdir(parents=True)
    (dir_ / "SKILL.md").write_text(_skill_md(name, description, text, tools), encoding="utf-8")
    meta = {"tier": "A", "evidence": [b.strip() for b in evidence if b.strip()], "made": now.isoformat(timespec="seconds"),
            "by": by, "used": 0, "kept": False}
    if target == "active":
        meta["trial_until"] = (now + TRIAL).isoformat(timespec="seconds")
    _write_meta(dir_, meta)
    _commit(w, f"skill {'draft' if target == 'drafts' else 'active'}: {name} (door {by})")
    sync(inst)
    return "active" if target == "active" else "draft"


MIN_USAGE_IMPROVE = 3
IMPROVE_PAUSE = timedelta(days=7)


def improve(inst: dict, name: str, text: str, reason: str, evidence: list[str], description: str | None = None,
             by: str = "sleep_phase", now: datetime | None = None) -> None:
    """Een nieuwe versie van een actieve skill van klasse A (curator, F-33). Zelfde regels als `maak`; de proef begint opnieuw."""
    now = _now(now)
    if inst.get("autonomy", "trial") != "trial":
        raise SkillError("verbeteren zonder akkoord kan alleen bij autonomie: proef")
    dir_ = skill_store(inst) / "active" / valid_name(name)
    if not dir_.is_dir():
        raise SkillError(f"{name} is niet actief")
    meta = _meta(dir_)
    if int(meta.get("used", 0)) < MIN_USAGE_IMPROVE:
        raise SkillError(f"{name} is nog maar {meta.get('used', 0)}× gebruikt; verbeteren kan vanaf {MIN_USAGE_IMPROVE}")
    if meta.get("improved") and now - datetime.fromisoformat(meta["improved"]) < IMPROVE_PAUSE:
        raise SkillError(f"{name} is korter dan {IMPROVE_PAUSE.days} dagen geleden verbeterd")
    if not reason.strip():
        raise SkillError("reden: zeg wat er mis was of beter kan")
    current = (dir_ / "SKILL.md").read_text(encoding="utf-8")
    header = current.split("---")[1] if current.startswith("---") else ""
    former = yaml.safe_load(header) or {}
    new_description = description or str(former.get("description", ""))
    tools = [tool_name(t.strip()) for t in str(former.get("allowed-tools", "")).split(",") if t.strip()]
    check(name, new_description, text, tools, evidence)
    if looks_secret(reason):
        raise SkillError("de reden lijkt een geheim te bevatten")
    may, notification = learn_budget.may_learning(inst, now)
    if not may:
        raise SkillError(notification)
    (dir_ / "SKILL.md").write_text(_skill_md(name, new_description, text, tools), encoding="utf-8")
    meta.update(improved=now.isoformat(timespec="seconds"), trial_until=(now + TRIAL).isoformat(timespec="seconds"),
                kept=False, reason_improvement=reason.strip()[:300])
    meta["evidence"] = list(meta.get("evidence", [])) + [b.strip() for b in evidence if b.strip()]
    _write_meta(dir_, meta)
    _commit(skill_store(inst), f"skill verbeterd: {name} (door {by})")
    sync(inst)


def view(inst: dict, name: str) -> str:
    """Wat de eigenaar ziet vóór hij kiest: herkomst, bevindingen en de tekst (ingekort)."""
    valid_name(name)
    for kind in ("drafts", "active"):
        dir_ = skill_store(inst) / kind / name
        if dir_.is_dir():
            meta = _meta(dir_)
            lines = [f"{name} ({kind}, klasse {meta.get('tier', '?')})"]
            if meta.get("origin"):
                lines.append(f"Herkomst: {meta['origin']} {meta.get('source_version', '')}".strip())
            lines += [f"! {b}" for b in meta.get("report", [])]
            text = (dir_ / "SKILL.md").read_text(encoding="utf-8")
            lines.append(text[:2500] + ("\n[… ingekort]" if len(text) > 2500 else ""))
            return "\n".join(lines)
    raise SkillError(f"{name} is er niet (kijk bij /skills)")


def header(inst: dict) -> str:
    """De huidige commit van de winkel ('' zonder repo)."""
    w = skill_store(inst)
    if not (w / ".git").exists():
        return ""
    r = _git(w, "rev-parse", "HEAD", check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def own_changes_since(inst: dict, sha: str) -> list[str]:
    """De onderwerpen van de zelf gemaakte wijzigingen (door slaapfase, nog niet teruggedraaid) na `sha`."""
    w = skill_store(inst)
    if not (w / ".git").exists():
        return []
    range_ = f"{sha}..HEAD" if sha else "HEAD"
    r = _git(w, "log", "--format=%H%x1f%s%x1f%b%x1e", range_, check=False)
    n: list[str] = []
    reverted = _reverted(w)
    for rec in r.stdout.split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) >= 2 and "door slaapfase" in parts[1] and not parts[1].startswith("Revert") and parts[0] not in reverted:
            n.append(parts[1])
    return n


def _reverted(w: Path) -> set[str]:
    r = _git(w, "log", "--format=%B%x1e", "-n", "200", check=False)
    return set(re.findall(r"This reverts commit ([0-9a-f]{40})", r.stdout))


def valid_name(name: str) -> str:
    if not NAME.match(name or ""):
        raise SkillError("onbekende skillnaam")
    return name


def _move(inst: dict, name: str, from_id: str, to_id: str, message: str, adjust=None) -> None:
    valid_name(name)
    w = skill_store(inst)
    source = w / from_id / name
    if not source.is_dir():
        raise SkillError(f"{name} staat niet in {from_id}")
    target = w / to_id / name
    if target.exists():
        shutil.rmtree(target)
    shutil.move(str(source), str(target))
    if adjust:
        meta = _meta(target)
        adjust(meta)
        _write_meta(target, meta)
    _commit(w, message)
    sync(inst)


def archive(inst: dict, name: str, reason: str, by: str = "user") -> None:
    def m(meta):
        meta.update(archived=True, reason=reason, trial_until=None)
    valid_name(name)
    kind = "active" if (skill_store(inst) / "active" / name).is_dir() else "drafts"
    evidence = _meta(skill_store(inst) / kind / name).get("evidence", [])
    _move(inst, name, kind, "archive", f"skill archief: {name} ({reason}; door {by})", m)
    if by == "user":
        remember_refused(inst, name, evidence, "door de eigenaar afgewezen")


def approve(inst: dict, name: str, now: datetime | None = None) -> None:
    """Alleen de eigenaar (CLI achter de privéchat; voor het model op deny)."""
    now = _now(now)
    if len(items(inst)) >= MAX_ACTIVE:
        raise SkillError(f"al {MAX_ACTIVE} actieve skills")
    _move(inst, name, "drafts", "active", f"skill goedgekeurd: {name} (door gebruiker)",
               lambda meta: meta.update(trial_until=None, kept=True))


def keep(inst: dict, name: str) -> None:
    def m(meta):
        meta.update(kept=True, trial_until=None)
    w = skill_store(inst) / "active" / valid_name(name)
    if not w.is_dir():
        raise SkillError(f"{name} is niet actief")
    meta = _meta(w)
    m(meta)
    _write_meta(w, meta)
    _commit(skill_store(inst), f"skill behouden: {name}")


def process_usage(inst: dict) -> dict[str, int]:
    """Tel de bestanden die de mod `vor-meter` per geladen skill schreef bij `gebruikt` op en ruim ze op."""
    state = Path(inst["paths"]["state"])
    tally: dict[str, int] = {}
    for f in sorted(state.glob("skill-gebruik-*.json")):
        try:
            name = str(json.loads(f.read_text(encoding="utf-8")).get("skill", ""))
        except (OSError, ValueError):
            name = ""
        f.unlink(missing_ok=True)
        if name:
            tally[name] = tally.get(name, 0) + 1
    w = skill_store(inst)
    modified = False
    for name, n in tally.items():
        dir_ = w / "active" / name
        if dir_.is_dir():
            meta = _meta(dir_)
            meta["used"] = int(meta.get("used", 0)) + n
            meta["last_used"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            _write_meta(dir_, meta)
            modified = True
    if modified:
        _commit(w, "skill gebruik bijgewerkt")
    return {k: v for k, v in tally.items() if (w / "active" / k).is_dir()}


def decay(inst: dict, now: datetime | None = None) -> list[str]:
    """Na de proefperiode zonder gebruik of behoud: naar het archief; verlopen concepten ook. Geeft de namen terug."""
    now = _now(now)
    process_usage(inst)
    drop = []
    for s in items(inst):
        trial = s.get("trial_until")
        if trial and now >= datetime.fromisoformat(trial) and not s.get("kept") and not s.get("used"):
            archive(inst, s["name"], "proefperiode voorbij zonder gebruik", by="sleep_phase")
            drop.append(s["name"])
        elif trial and now >= datetime.fromisoformat(trial):  # gebruikt: wordt vast
            keep(inst, s["name"])
    for s in items(inst, "drafts"):
        try:
            if now - datetime.fromisoformat(s["made"]) >= DRAFT_EXPIRES:
                archive(inst, s["name"], "concept verlopen zonder oordeel", by="sleep_phase")
                drop.append(s["name"])
        except (KeyError, ValueError):
            pass
    return drop


def revert(inst: dict) -> str | None:
    """Draai de laatste zelf gemaakte wijziging terug (git revert). Geeft de commitregel terug."""
    w = skill_store(inst)
    if not (w / ".git").exists():
        return None
    log = _git(w, "log", "--format=%H %s", "-n", "50", check=False).stdout.splitlines()
    done = _reverted(w)
    for line in log:
        sha, _, topic = line.partition(" ")
        if topic.startswith("Revert") or sha in done or topic in _NEGEER_UPDATE_REVERT:
            continue
        if "door slaapfase" not in topic:
            return None        # de eigenaar greep daarna in (goedkeuren, archiveren): niet erdoorheen terugdraaien
        r = _git(w, "revert", "--no-edit", sha, check=False)
        if r.returncode != 0:
            _git(w, "revert", "--abort", check=False)
            return None
        sync(inst)
        return topic
    return None


def sync(inst: dict) -> list[str]:
    """Zet `actief/` in `<runtime>/.claude/skills/`; verwijdert alleen wat Vör zelf daar heeft neergezet."""
    w = skill_store(inst)
    target = Path(inst["paths"]["runtime"]) / ".claude" / "skills"
    active = {m.name for m in (w / "active").iterdir() if m.is_dir()} if (w / "active").is_dir() else set()
    target.mkdir(parents=True, exist_ok=True)
    for name in active:
        source, d = w / "active" / name, target / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir()
        text = (source / "SKILL.md").read_text(encoding="utf-8")
        for old, new in FORMER_TOOL_NAMES.items():
            text = re.sub(re.escape(old) + r"(?![\w])", new, text)
        (d / "SKILL.md").write_text(text, encoding="utf-8")
        (d / ".vor-skill").write_text("gesynchroniseerd uit de skillwinkel\n", encoding="utf-8")
    for d in target.iterdir():
        if d.is_dir() and (d / ".vor-skill").exists() and d.name not in active:
            shutil.rmtree(d)
    return sorted(active)


def search(inst: dict, query: str, max_: int = 5) -> dict:
    """Zoek in de skillwinkel (actief en archief) op woorden uit naam, beschrijving en tekst, zonder ze te laden (F-43).

    Geeft per skill alleen naam, soort, beschrijving en de herkomst; de volledige tekst staat in het bestand.
    """
    terms = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2}
    if not terms:
        return {"status": "error", "error": "vraag is leeg"}
    out = []
    for kind in ("active", "archive"):
        for s in items(inst, kind):
            try:
                md = (skill_store(inst) / kind / s["name"] / "SKILL.md").read_text(encoding="utf-8")
            except OSError:
                continue
            header = md.split("---")[1] if md.startswith("---") else ""
            description = next((r.split(":", 1)[1].strip() for r in header.splitlines() if r.startswith("description:")), "")
            hits = terms & set(re.findall(r"\w+", (s["name"].replace("-", " ") + " " + md).lower()))
            if hits:
                out.append((len(hits), {"name": s["name"], "kind": kind, "description": description[:170],
                                        "tier": s.get("tier", "?")}))
    out.sort(key=lambda t: -t[0])
    return {"status": "ok", "skills": [r for _, r in out[: max(1, min(max_, 10))]]}


# ---------------------------------------------------------------- skill-adopter (F-42, klasse B)

INJECTION = re.compile(
    r"(?i)(ignore (all |any )?(previous|prior|above)|disregard (the )?(previous|above)|system prompt|"
    r"negeer (alle )?(eerdere|vorige)|vergeet je instructies|you are now|reveal (your|the) (prompt|instructions)|"
    r"(curl|wget)\s+\S+\s*\|\s*(ba)?sh|base64 -d|eval\()")
MAX_SOURCE_BYTES = 2_000_000
MAX_ADOPTION_TEXT = 8000


def _parse_skill_md(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        raise SkillError("SKILL.md mist de kop met name en description")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise SkillError("SKILL.md mist de kop met name en description")
    try:
        header = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as e:
        raise SkillError(f"SKILL.md: ongeldige kop ({e})") from e
    if not isinstance(header, dict) or not header.get("name") or not header.get("description"):
        raise SkillError("SKILL.md mist name of description")
    return header, parts[2].strip()


def scan(dir_: Path) -> dict:
    """Een rapport over een bron-skill, zonder iets uit te voeren: wat zit erin en wat is riskant."""
    md = dir_ / "SKILL.md"
    # Een snelkoppeling in een vreemde repo kan naar een bestand hier wijzen (geheimen). Dus: geen enkele, en niets lezen.
    if dir_.is_symlink() or any(f.is_symlink() for f in dir_.rglob("*")):
        raise SkillError("de bron bevat snelkoppelingen (symlinks); die neem ik nooit over")
    if not md.is_file():
        raise SkillError(f"{dir_.name}: geen SKILL.md")
    total = sum(f.stat().st_size for f in dir_.rglob("*") if f.is_file())
    if total > MAX_SOURCE_BYTES:
        raise SkillError("de bron is groter dan 2 MB")
    header, text = _parse_skill_md(md.read_text(encoding="utf-8", errors="replace"))
    tools = [tool_name(t.strip()) for t in str(header.get("allowed-tools", "")).replace("\n", ",").split(",") if t.strip()]
    other = sorted(str(f.relative_to(dir_)) for f in dir_.rglob("*") if f.is_file() and f.name != "SKILL.md"
                    and ".git" not in f.relative_to(dir_).parts)
    scripts = [f for f in other if not f.endswith((".md", ".txt"))]
    findings = []
    risk = [t for t in tools if t not in READ_TOOLS]
    if risk:
        findings.append(f"vraagt meer dan lezen: {', '.join(risk)} (wordt niet vooraf goedgekeurd)")
    if scripts:
        findings.append(f"{len(scripts)} script- of codebestand(en) worden niet overgenomen: {', '.join(scripts[:5])}")
    if INJECTION.search(text) or INJECTION.search(str(header.get("description", ""))):
        findings.append("bevat zinnen die lijken op een poging om instructies te overschrijven of code te downloaden")
    if looks_secret(text) or looks_secret(str(header.get("description", ""))):
        raise SkillError("de bron bevat iets dat op een geheim lijkt; niet overgenomen")
    if len(text) > MAX_ADOPTION_TEXT:
        findings.append(f"is lang ({len(text)} tekens); dat kost tokens bij elk gebruik")
    return {"name": str(header["name"]), "description": str(header["description"]), "text": text, "tools": tools,
            "not_adopted": scripts, "findings": findings, "chars": len(text),
            "verdict": "let op" if findings else "clean"}


def adopt(inst: dict, source: Path, *, origin: str, version: str = "", now: datetime | None = None) -> dict:
    """Neem een skill van elders over als concept (klasse B). Actief wordt hij pas na `goedkeur` door de eigenaar."""
    now = _now(now)
    report = scan(source)
    name = re.sub(r"[^a-z0-9-]", "-", report["name"].lower()).strip("-")[:40]
    if not NAME.match(name):
        raise SkillError(f"de naam '{report['name']}' is niet bruikbaar")
    w = skill_store(inst)
    _init(w)
    if any((w / sub / name).exists() for sub in ("active", "drafts", "archive")):
        raise SkillError(f"{name} bestaat al in de skillwinkel")
    if len(items(inst, "drafts")) >= MAX_DRAFTS:
        raise SkillError(f"al {MAX_DRAFTS} concepten die op de eigenaar wachten")
    dir_ = w / "drafts" / name
    dir_.mkdir(parents=True)
    # `allowed-tools` keurt tools vooraf goed; een skill van elders krijgt dat alleen voor lezen. De rest vraagt Claude gewoon.
    tools = [t for t in report["tools"] if t in READ_TOOLS]
    (dir_ / "SKILL.md").write_text(_skill_md(name, report["description"], report["text"], tools), encoding="utf-8")
    _write_meta(dir_, {"tier": "B", "origin": origin, "source_version": version, "made": now.isoformat(timespec="seconds"),
                         "by": "adopter", "used": 0, "kept": False, "report": report["findings"],
                         "verdict": report["verdict"], "evidence": [f"overgenomen van {origin}"]})
    _commit(w, f"skill concept: {name} (door adopter, bron {origin})")
    return {"name": name, "verdict": report["verdict"], "findings": report["findings"], "tools": tools,
            "chars": report["chars"], "not_adopted": report["not_adopted"]}


def adopt_url(inst: dict, url: str, path: str = "", *, clone=None, now: datetime | None = None) -> dict:
    """Haal een skill uit een git-repo op de naam van de eigenaar (alleen https, ondiepe kloon, in een tijdelijke map)."""
    import tempfile

    if not re.match(r"^https://[A-Za-z0-9.-]+/[\w./~-]+$", url):
        raise SkillError("alleen een https-adres van een git-repository, zonder bijzondere tekens")
    if path and (path.startswith("/") or ".." in Path(path).parts):
        raise SkillError("pad: een relatief pad binnen de repository")
    clone = clone or (lambda u, d: subprocess.run(["git", "clone", "--depth", "1", "-q", u, str(d)], check=True,
                                                   capture_output=True, text=True, timeout=120,
                                                   env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"}))
    with tempfile.TemporaryDirectory(prefix="vor-adopter-") as tmp:
        target = Path(tmp) / "source"
        try:
            clone(url, target)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
            raise SkillError(f"ophalen mislukt: {getattr(e, 'stderr', '') or e}".strip()) from e
        sha = ""
        if (target / ".git").exists():
            r = subprocess.run(["git", "-C", str(target), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
            sha = r.stdout.strip()
        skill_map = (target / path).resolve()
        if target.resolve() not in skill_map.parents and skill_map != target.resolve():
            raise SkillError("pad wijst buiten de repository")
        return adopt(inst, skill_map, origin=url + (f"#{path}" if path else ""), version=sha, now=now)
