"""The skill store (F-45, F-46): skills that Vör makes itself, with the guardrails in code.

Everything lives in its own git repo `<state>/skills/`:

    active/<name>/SKILL.md + vor.json     what Claude loads (synchronised to <runtime>/.claude/skills/)
    drafts/<name>/...                      waits for the owner's approval (tier B, or autonomy=proposal)
    archive/<name>/...                     never delete

`vor.json` keeps provenance: tier, evidence, created, trial_until, used, kept. The model can call `create`, but
every rule below is enforced by code; approving (`approve`) is on deny for the model.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import learn_budget, legacy
from .memory import looks_secret

FORMER_TOOL_NAMES = {"mcp__vor__" + old: "mcp__vor__" + new for old, new in legacy.TOOL_NAMES.items()}


def tool_name(name: str) -> str:
    """Skills from before the English tool names still name the old name; translate it."""
    return FORMER_TOOL_NAMES.get(name, name)


READ_TOOLS = {"mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts", "mcp__vor__search_conversations", "mcp__vor__search_skills"}
NAME = re.compile(r"^[a-z][a-z0-9-]{2,39}$")
MAX_DESCRIPTION = 300
MAX_TEXT = 2500              # characters (≈ 700 tokens): a skill that loads often must not fill the context (N-11)
MAX_ACTIVE = 15
MAX_PER_NIGHT = 2
MAX_DRAFTS = 5
TRIAL = timedelta(days=14)
DRAFT_EXPIRES = timedelta(days=14)
MARKER = "vor.json"


class SkillError(ValueError):
    """A refusal that the model can read and repair."""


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
        raise SkillError("name: lowercase letters, digits and hyphens, 3 to 40 characters")
    if not 10 <= len(description) <= MAX_DESCRIPTION:
        raise SkillError(f"description: 10 to {MAX_DESCRIPTION} characters, say when the skill should be used")
    if not 40 <= len(text) <= MAX_TEXT:
        raise SkillError(f"text: 40 to {MAX_TEXT} characters; short and concrete")
    if set(tools) - READ_TOOLS:
        raise SkillError(f"tools: only read tools are allowed on its own ({', '.join(sorted(READ_TOOLS))}); "
                        f"more power is a draft for the owner")
    if not [b for b in evidence if b.strip()]:
        raise SkillError("evidence: name the conversations, lessons or corrections this skill follows from")
    for field in (description, text, *evidence):
        if looks_secret(field):
            raise SkillError("the text seems to contain a secret; that never goes into a skill")
    if re.search(r"(?m)^\s*(```|#!)|\b(rm -rf|curl |wget |sudo )", text):
        raise SkillError("the text contains code or shell commands; a tier-A skill is text only")


def _skill_md(name: str, description: str, text: str, tools: list[str]) -> str:
    header = {"name": name, "description": description}
    if tools:
        header["allowed-tools"] = ", ".join(sorted(tools))
    return "---\n" + yaml.safe_dump(header, allow_unicode=True, sort_keys=False, width=1000).strip() + "\n---\n\n" + text.strip() + "\n"


REFUSED_VALID = timedelta(days=60)
_NEGEER_UPDATE_REVERT = ("skill usage updated", "skill refusal remembered")


def _refused(inst: dict, now: datetime) -> list[dict]:
    try:
        data = json.loads((skill_store(inst) / "refused.json").read_text(encoding="utf-8"))
        return [g for g in data if now - datetime.fromisoformat(g["time"]) < REFUSED_VALID]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def remember_refused(inst: dict, name: str, evidence: list[str], reason: str, now: datetime | None = None) -> None:
    """A reverted skill or one refused by the owner does not come back tonight (otherwise learning goes in circles)."""
    now = _now(now)
    w = skill_store(inst)
    _init(w)
    items_ = _refused(inst, now) + [{"name": name, "evidence": sorted(set(evidence)), "reason": reason,
                                      "time": now.isoformat(timespec="seconds")}]
    (w / "refused.json").write_text(json.dumps(items_, ensure_ascii=False, indent=2), encoding="utf-8")
    _commit(w, "skill refusal remembered")


def _check_not_refused(inst: dict, name: str, evidence: list[str], now: datetime) -> None:
    new = {b.strip() for b in evidence if b.strip()}
    for g in _refused(inst, now):
        if g["name"] == name or (new and new <= set(g.get("evidence", []))):
            raise SkillError(f"this was refused earlier ({g['name']}: {g['reason']}); only with new evidence and another name")


def create(inst: dict, name: str, description: str, text: str, evidence: list[str], tools: list[str] | None = None,
         by: str = "sleep_phase", now: datetime | None = None) -> str:
    """Make a tier-A skill. Returns 'active' or 'draft'. Refuses with SkillError."""
    now = _now(now)
    mode = inst.get("autonomy", "trial")
    if mode == "off":
        raise SkillError("autonomy is off: Vör makes nothing on its own")
    tools = tools or []
    check(name, description, text, tools, evidence)
    _check_not_refused(inst, name, evidence, now)
    may, reason = learn_budget.may_learning(inst, now)
    if not may:
        raise SkillError(reason)
    w = skill_store(inst)
    _init(w)
    if any((w / s / name).exists() for s in ("active", "drafts", "archive")):
        raise SkillError(f"{name} already exists; choose another name (or improve via the curator)")
    if _made_recent(inst, now) >= MAX_PER_NIGHT:
        raise SkillError(f"already {MAX_PER_NIGHT} new skills in the last 20 hours; continue tomorrow")
    target = "drafts" if mode == "proposal" else "active"
    if target == "active" and len(items(inst)) >= MAX_ACTIVE:
        raise SkillError(f"already {MAX_ACTIVE} active skills; archive something first or let the curator clean up")
    if target == "drafts" and len(items(inst, "drafts")) >= MAX_DRAFTS:
        raise SkillError(f"already {MAX_DRAFTS} drafts waiting for the owner")
    dir_ = w / target / name
    dir_.mkdir(parents=True)
    (dir_ / "SKILL.md").write_text(_skill_md(name, description, text, tools), encoding="utf-8")
    meta = {"tier": "A", "evidence": [b.strip() for b in evidence if b.strip()], "made": now.isoformat(timespec="seconds"),
            "by": by, "used": 0, "kept": False}
    if target == "active":
        meta["trial_until"] = (now + TRIAL).isoformat(timespec="seconds")
    _write_meta(dir_, meta)
    _commit(w, f"skill {'draft' if target == 'drafts' else 'active'}: {name} (by {by})")
    sync(inst)
    return "active" if target == "active" else "draft"


MIN_USAGE_IMPROVE = 3
IMPROVE_PAUSE = timedelta(days=7)


def improve(inst: dict, name: str, text: str, reason: str, evidence: list[str], description: str | None = None,
             by: str = "sleep_phase", now: datetime | None = None) -> None:
    """A new version of an active tier-A skill (curator, F-33). Same rules as `create`; the trial starts again."""
    now = _now(now)
    if inst.get("autonomy", "trial") != "trial":
        raise SkillError("improving without approval is only possible with autonomy: trial")
    dir_ = skill_store(inst) / "active" / valid_name(name)
    if not dir_.is_dir():
        raise SkillError(f"{name} is not active")
    meta = _meta(dir_)
    if int(meta.get("used", 0)) < MIN_USAGE_IMPROVE:
        raise SkillError(f"{name} has only been used {meta.get('used', 0)}×; improving is possible from {MIN_USAGE_IMPROVE}")
    if meta.get("improved") and now - datetime.fromisoformat(meta["improved"]) < IMPROVE_PAUSE:
        raise SkillError(f"{name} was improved less than {IMPROVE_PAUSE.days} days ago")
    if not reason.strip():
        raise SkillError("reason: say what was wrong or could be better")
    current = (dir_ / "SKILL.md").read_text(encoding="utf-8")
    header = current.split("---")[1] if current.startswith("---") else ""
    former = yaml.safe_load(header) or {}
    new_description = description or str(former.get("description", ""))
    tools = [tool_name(t.strip()) for t in str(former.get("allowed-tools", "")).split(",") if t.strip()]
    check(name, new_description, text, tools, evidence)
    if looks_secret(reason):
        raise SkillError("the reason seems to contain a secret")
    may, notification = learn_budget.may_learning(inst, now)
    if not may:
        raise SkillError(notification)
    (dir_ / "SKILL.md").write_text(_skill_md(name, new_description, text, tools), encoding="utf-8")
    meta.update(improved=now.isoformat(timespec="seconds"), trial_until=(now + TRIAL).isoformat(timespec="seconds"),
                kept=False, reason_improvement=reason.strip()[:300])
    meta["evidence"] = list(meta.get("evidence", [])) + [b.strip() for b in evidence if b.strip()]
    _write_meta(dir_, meta)
    _commit(skill_store(inst), f"skill improved: {name} (by {by})")
    sync(inst)


def view(inst: dict, name: str) -> str:
    """What the owner sees before choosing: origin, findings and the text (shortened)."""
    valid_name(name)
    for kind in ("drafts", "active"):
        dir_ = skill_store(inst) / kind / name
        if dir_.is_dir():
            meta = _meta(dir_)
            lines = [f"{name} ({kind}, tier {meta.get('tier', '?')})"]
            if meta.get("origin"):
                lines.append(f"Origin: {meta['origin']} {meta.get('source_version', '')}".strip())
            lines += [f"! {b}" for b in meta.get("report", [])]
            text = (dir_ / "SKILL.md").read_text(encoding="utf-8")
            lines.append(text[:2500] + ("\n[… shortened]" if len(text) > 2500 else ""))
            return "\n".join(lines)
    raise SkillError(f"{name} does not exist (see /skills)")


def header(inst: dict) -> str:
    """The current commit of the store ('' without repo)."""
    w = skill_store(inst)
    if not (w / ".git").exists():
        return ""
    r = _git(w, "rev-parse", "HEAD", check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def own_changes_since(inst: dict, sha: str) -> list[str]:
    """The subjects of the self-made changes (by sleep phase, not yet reverted) after `sha`."""
    w = skill_store(inst)
    if not (w / ".git").exists():
        return []
    range_ = f"{sha}..HEAD" if sha else "HEAD"
    r = _git(w, "log", "--format=%H%x1f%s%x1f%b%x1e", range_, check=False)
    n: list[str] = []
    reverted = _reverted(w)
    for rec in r.stdout.split("\x1e"):
        parts = rec.strip("\n").split("\x1f")
        if len(parts) >= 2 and "by sleep_phase" in parts[1] and not parts[1].startswith("Revert") and parts[0] not in reverted:
            n.append(parts[1])
    return n


def _reverted(w: Path) -> set[str]:
    r = _git(w, "log", "--format=%B%x1e", "-n", "200", check=False)
    return set(re.findall(r"This reverts commit ([0-9a-f]{40})", r.stdout))


def valid_name(name: str) -> str:
    if not NAME.match(name or ""):
        raise SkillError("unknown skill name")
    return name


def _move(inst: dict, name: str, from_id: str, to_id: str, message: str, adjust=None) -> None:
    valid_name(name)
    w = skill_store(inst)
    source = w / from_id / name
    if not source.is_dir():
        raise SkillError(f"{name} is not in {from_id}")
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
    _move(inst, name, kind, "archive", f"skill archive: {name} ({reason}; by {by})", m)
    if by == "user":
        remember_refused(inst, name, evidence, "refused by the owner")


def approve(inst: dict, name: str, now: datetime | None = None) -> None:
    """Only the owner (CLI behind the private chat; on deny for the model)."""
    now = _now(now)
    if len(items(inst)) >= MAX_ACTIVE:
        raise SkillError(f"already {MAX_ACTIVE} active skills")
    _move(inst, name, "drafts", "active", f"skill approved: {name} (by user)",
               lambda meta: meta.update(trial_until=None, kept=True))


def keep(inst: dict, name: str) -> None:
    def m(meta):
        meta.update(kept=True, trial_until=None)
    w = skill_store(inst) / "active" / valid_name(name)
    if not w.is_dir():
        raise SkillError(f"{name} is not active")
    meta = _meta(w)
    m(meta)
    _write_meta(w, meta)
    _commit(skill_store(inst), f"skill kept: {name}")


def process_usage(inst: dict) -> dict[str, int]:
    """Add the files the `vor-meter` mod wrote per loaded skill to `used` and clean them up."""
    state = Path(inst["paths"]["state"])
    tally: dict[str, int] = {}
    for f in sorted(state.glob("skill-usage-*.json")):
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
        _commit(w, "skill usage updated")
    return {k: v for k, v in tally.items() if (w / "active" / k).is_dir()}


def decay(inst: dict, now: datetime | None = None) -> list[str]:
    """After the trial period without use or keeping: to the archive; expired drafts too. Returns the names."""
    now = _now(now)
    process_usage(inst)
    drop = []
    for s in items(inst):
        trial = s.get("trial_until")
        if trial and now >= datetime.fromisoformat(trial) and not s.get("kept") and not s.get("used"):
            archive(inst, s["name"], "trial period over without use", by="sleep_phase")
            drop.append(s["name"])
        elif trial and now >= datetime.fromisoformat(trial):  # used: becomes permanent
            keep(inst, s["name"])
    for s in items(inst, "drafts"):
        try:
            if now - datetime.fromisoformat(s["made"]) >= DRAFT_EXPIRES:
                archive(inst, s["name"], "draft expired without verdict", by="sleep_phase")
                drop.append(s["name"])
        except (KeyError, ValueError):
            pass
    return drop


def revert(inst: dict) -> str | None:
    """Revert the latest self-made change (git revert). Returns the commit line."""
    w = skill_store(inst)
    if not (w / ".git").exists():
        return None
    log = _git(w, "log", "--format=%H %s", "-n", "50", check=False).stdout.splitlines()
    done = _reverted(w)
    for line in log:
        sha, _, topic = line.partition(" ")
        if topic.startswith("Revert") or sha in done or topic in _NEGEER_UPDATE_REVERT:
            continue
        if "by sleep_phase" not in topic:
            return None        # the owner intervened afterwards (approving, archiving): do not revert through that
        r = _git(w, "revert", "--no-edit", sha, check=False)
        if r.returncode != 0:
            _git(w, "revert", "--abort", check=False)
            return None
        sync(inst)
        return topic
    return None


def sync(inst: dict) -> list[str]:
    """Put `active/` into `<runtime>/.claude/skills/`; removes only what Vör itself put there."""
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
        (d / ".vor-skill").write_text("synchronised from the skill store\n", encoding="utf-8")
    for d in target.iterdir():
        if d.is_dir() and (d / ".vor-skill").exists() and d.name not in active:
            shutil.rmtree(d)
    return sorted(active)


def search(inst: dict, query: str, max_: int = 5) -> dict:
    """Search the skill store (active and archive) by words from name, description and text, without loading them (F-43).

    Returns per skill only name, kind, description and origin; the full text is in the file.
    """
    terms = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2}
    if not terms:
        return {"status": "error", "error": "query is empty"}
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


# ---------------------------------------------------------------- skill adopter (F-42, tier B)

INJECTION = re.compile(
    r"(?i)(ignore (all |any )?(previous|prior|above)|disregard (the )?(previous|above)|system prompt|"
    r"ignore (all )?(previous|earlier|prior)|forget your instructions|negeer (alle )?(eerdere|vorige)|vergeet je instructies|you are now|reveal (your|the) (prompt|instructions)|"
    r"(curl|wget)\s+\S+\s*\|\s*(ba)?sh|base64 -d|eval\()")
MAX_SOURCE_BYTES = 2_000_000
MAX_ADOPTION_TEXT = 8000


def _parse_skill_md(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        raise SkillError("SKILL.md lacks the header with name and description")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise SkillError("SKILL.md lacks the header with name and description")
    try:
        header = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as e:
        raise SkillError(f"SKILL.md: invalid header ({e})") from e
    if not isinstance(header, dict) or not header.get("name") or not header.get("description"):
        raise SkillError("SKILL.md lacks name or description")
    return header, parts[2].strip()


def scan(dir_: Path) -> dict:
    """A report on a source skill, without executing anything: what is in it and what is risky."""
    md = dir_ / "SKILL.md"
    # A symlink in a foreign repo can point to a file here (secrets). So: none at all, and read nothing.
    if dir_.is_symlink() or any(f.is_symlink() for f in dir_.rglob("*")):
        raise SkillError("the source contains symlinks; I never adopt those")
    if not md.is_file():
        raise SkillError(f"{dir_.name}: no SKILL.md")
    total = sum(f.stat().st_size for f in dir_.rglob("*") if f.is_file())
    if total > MAX_SOURCE_BYTES:
        raise SkillError("the source is larger than 2 MB")
    header, text = _parse_skill_md(md.read_text(encoding="utf-8", errors="replace"))
    tools = [tool_name(t.strip()) for t in str(header.get("allowed-tools", "")).replace("\n", ",").split(",") if t.strip()]
    other = sorted(str(f.relative_to(dir_)) for f in dir_.rglob("*") if f.is_file() and f.name != "SKILL.md"
                    and ".git" not in f.relative_to(dir_).parts)
    scripts = [f for f in other if not f.endswith((".md", ".txt"))]
    findings = []
    risk = [t for t in tools if t not in READ_TOOLS]
    if risk:
        findings.append(f"asks for more than reading: {', '.join(risk)} (is not pre-approved)")
    if scripts:
        findings.append(f"{len(scripts)} script or code file(s) are not adopted: {', '.join(scripts[:5])}")
    if INJECTION.search(text) or INJECTION.search(str(header.get("description", ""))):
        findings.append("contains sentences that look like an attempt to override instructions or download code")
    if looks_secret(text) or looks_secret(str(header.get("description", ""))):
        raise SkillError("the source contains something that looks like a secret; not adopted")
    if len(text) > MAX_ADOPTION_TEXT:
        findings.append(f"is long ({len(text)} characters); that costs tokens at every use")
    return {"name": str(header["name"]), "description": str(header["description"]), "text": text, "tools": tools,
            "not_adopted": scripts, "findings": findings, "chars": len(text),
            "verdict": "caution" if findings else "clean"}


def adopt(inst: dict, source: Path, *, origin: str, version: str = "", now: datetime | None = None) -> dict:
    """Adopt a skill from elsewhere as a draft (tier B). It only becomes active after `approve` by the owner."""
    now = _now(now)
    report = scan(source)
    name = re.sub(r"[^a-z0-9-]", "-", report["name"].lower()).strip("-")[:40]
    if not NAME.match(name):
        raise SkillError(f"the name '{report['name']}' is not usable")
    w = skill_store(inst)
    _init(w)
    if any((w / sub / name).exists() for sub in ("active", "drafts", "archive")):
        raise SkillError(f"{name} already exists in the skill store")
    if len(items(inst, "drafts")) >= MAX_DRAFTS:
        raise SkillError(f"already {MAX_DRAFTS} drafts waiting for the owner")
    dir_ = w / "drafts" / name
    dir_.mkdir(parents=True)
    # `allowed-tools` pre-approves tools; a skill from elsewhere gets that only for reading. Claude simply asks for the rest.
    tools = [t for t in report["tools"] if t in READ_TOOLS]
    (dir_ / "SKILL.md").write_text(_skill_md(name, report["description"], report["text"], tools), encoding="utf-8")
    _write_meta(dir_, {"tier": "B", "origin": origin, "source_version": version, "made": now.isoformat(timespec="seconds"),
                         "by": "adopter", "used": 0, "kept": False, "report": report["findings"],
                         "verdict": report["verdict"], "evidence": [f"adopted from {origin}"]})
    _commit(w, f"skill draft: {name} (by adopter, source {origin})")
    return {"name": name, "verdict": report["verdict"], "findings": report["findings"], "tools": tools,
            "chars": report["chars"], "not_adopted": report["not_adopted"]}


def adopt_url(inst: dict, url: str, path: str = "", *, clone=None, now: datetime | None = None) -> dict:
    """Fetch a skill from a git repo on the owner's behalf (https only, shallow clone, in a temporary folder)."""
    import tempfile

    if not re.match(r"^https://[A-Za-z0-9.-]+/[\w./~-]+$", url):
        raise SkillError("only an https address of a git repository, without special characters")
    if path and (path.startswith("/") or ".." in Path(path).parts):
        raise SkillError("path: a relative path inside the repository")
    clone = clone or (lambda u, d: subprocess.run(["git", "clone", "--depth", "1", "-q", u, str(d)], check=True,
                                                   capture_output=True, text=True, timeout=120,
                                                   env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"}))
    with tempfile.TemporaryDirectory(prefix="vor-adopter-") as tmp:
        target = Path(tmp) / "source"
        try:
            clone(url, target)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
            raise SkillError(f"fetching failed: {getattr(e, 'stderr', '') or e}".strip()) from e
        sha = ""
        if (target / ".git").exists():
            r = subprocess.run(["git", "-C", str(target), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
            sha = r.stdout.strip()
        skill_dir = (target / path).resolve()
        if target.resolve() not in skill_dir.parents and skill_dir != target.resolve():
            raise SkillError("path points outside the repository")
        return adopt(inst, skill_dir, origin=url + (f"#{path}" if path else ""), version=sha, now=now)
