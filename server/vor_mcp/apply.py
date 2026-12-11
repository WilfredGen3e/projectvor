"""`vor apply`: maak uit vor.yaml en de sjablonen in de repo een runtime-map voor Vör.

De runtime-map staat bewust buiten de repo. Claude Code laadt de `CLAUDE.md` van de map waarin het start;
draaide Vör in de repo, dan kreeg hij de ontwikkelinstructies van deze repo mee.

Inhoud van de runtime-map:

    CLAUDE.md               werkregels (uit agent/CLAUDE.md.template)
    SOUL.md                 persoonlijkheid (uit agent/agents/vor/SOUL.md)
    .mcp.json               koppeling met vor-mcp
    .claude/settings.json   rechten, hooks en VOR_BRAIN (uit agent/settings.json)
    .claude/agents/*.md     specialisten (uit agent/agents/*/)
    .claude/hooks/*.sh      hooks (uit agent/hooks/)
    systemd/vor-sleep-phase.timer   timer met jouw tijdzone (root kopieert hem naar /etc/systemd/system)
    workspace/              de enige map waarin Vör zelf bestanden mag schrijven

Daarnaast `<brain>/.vor/gegenereerd.yaml` met de kaders en proactieve instellingen, als de brain bestaat.
"""

from __future__ import annotations

import difflib
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .template import fill_in

MARKER = "Gegenereerd door `vor apply`"

WORKFLOW_SENTENCES = {
    "step_by_step": "Stap voor stap: geef één stap, wacht tot {name} \"gedaan\" zegt, en geef dan pas de volgende.",
    "honest_about_uncertainty": "Zeg eerlijk als je iets niet zeker weet en noem dan de zekerheid van wat je uit je geheugen haalt.",
    "make_connections": "Leg uit jezelf verbanden met eerdere ideeën, plannen en beslissingen.",
    "evening_layout": "Knip grote dingen op in stukken die in één avond passen.",
}

PUSHBACK_SENTENCES = {
    "always": "Spreek tegen als je het ergens niet mee eens bent of een betere aanpak ziet, ook ongevraagd.",
    "important": "Spreek tegen bij fouten, risico's en duidelijk betere alternatieven; laat kleinigheden gaan.",
    "on_request": "Geef je mening als {name} erom vraagt; wijs wel altijd op fouten en risico's.",
}


def repo_map() -> Path:
    """De repo waar dit pakket uit komt (bij `pip install -e server`), of $VOR_REPO."""
    if os.environ.get("VOR_REPO"):
        return Path(os.environ["VOR_REPO"])
    return Path(__file__).resolve().parents[2]


def _vor_mcp_commando() -> str:
    found = shutil.which("vor-mcp")
    if found:
        return found
    return str(Path(sys.executable).parent / "vor-mcp")


def values(inst: dict, profile: dict | None = None) -> dict[str, object]:
    """Variabelen voor de sjablonen. Met `profiel` (een extra profiel uit vor.yaml) alleen wat daarbij hoort."""
    p = profile or {}
    name = p.get("name", inst["name"])
    scopes = p.get("scopes", inst["scopes"])
    lines = [sentence.format(name=name) for key, sentence in WORKFLOW_SENTENCES.items() if inst["workflow"].get(key)]
    lines.append(PUSHBACK_SENTENCES[inst["pushback"]].format(name=name))
    pro = inst["proactive"]
    return {
        "name": name,
        "language": p.get("language", inst["language"]),
        "timezone": inst["timezone"],
        "units": inst["units"],
        "show": p.get("show", inst["show"]),
        "about_user": p.get("about", "").strip() if profile else inst["about_user"].strip(),
        "full": profile is None,
        "restricted": profile is not None,
        "scopes_items": ", ".join(scopes),
        "workflow": "\n".join(f"- {r}" for r in lines),
        "telegram": pro["telegram"] and profile is None,
        "briefing": pro["briefing"],
        "evening_question": pro["evening_question"],
        "quiet_from": pro["quiet_hours"][0],
        "quiet_until": pro["quiet_hours"][1],
        "max_messages": pro["max_messages_per_day"],
        "scopes": "\n".join(f"- `{k}`" for k in scopes),
        "brain": inst["paths"]["brain"],
        "knowledge_per_query": "on" if inst["knowledge_per_query"] else "out",
        "remember_reminder": str(inst["remember_reminder"]),
        "knowledge_hook": bool(inst["knowledge_per_query"]),
        "no_knowledge_hook": not inst["knowledge_per_query"],
        "state": inst["paths"]["state"],
        "env_map": str(Path(inst["paths"]["env"]).parent),
    }


def personas(agents_map: Path) -> dict[str, str]:
    """Zet agent/agents/<naam>/{SOUL.md,config.yaml} om naar Claude Code-subagents (bestandsnaam → tekst)."""
    out: dict[str, str] = {}
    for dir_ in sorted(p for p in agents_map.iterdir() if p.is_dir()):
        soul, conf = dir_ / "SOUL.md", dir_ / "config.yaml"
        if not (soul.exists() and conf.exists()):
            continue
        c = yaml.safe_load(conf.read_text(encoding="utf-8"))
        if c.get("main_persona"):
            continue  # Vör zelf wordt via CLAUDE.md geladen, niet als subagent.
        frontmatter = {
            "name": c["name"],
            "description": c["description"],
            "tools": ", ".join(c.get("claude_tools", [])),
            "model": c.get("model", "inherit"),
        }
        text = "---\n" + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False, width=1000) + "---\n\n"
        text += f"<!-- {MARKER}. Niet met de hand bewerken. -->\n\n"
        text += soul.read_text(encoding="utf-8")
        out[f"{c['name']}.md"] = text
    return out


# Een beperkt profiel krijgt alleen de geheugentools: geen opdrachtregel, geen werkmap, geen web, geen git.
_RESTRICTED_ALLOWED = ("mcp__vor__search", "mcp__vor__read", "mcp__vor__remember", "mcp__vor__confirm",
                       "mcp__vor__relate", "mcp__vor__conflicts", "mcp__vor__resolve_conflict", "mcp__vor__inbox",
                       "mcp__vor__journal")


def _settings(repo: Path, w: dict, scopes: list[str] | None = None, profile: str | None = None) -> str:
    text = fill_in((repo / "agent" / "settings.json").read_text(encoding="utf-8"), w, source="agent/settings.json")
    data = json.loads(text)  # geldige JSON afdwingen
    if scopes is not None:
        data["env"]["VOR_SCOPES"] = ",".join(scopes)
        data["env"]["VOR_PROFILE"] = profile or ""
        data["permissions"]["allow"] = [r for r in data["permissions"]["allow"] if r in _RESTRICTED_ALLOWED]
        data["permissions"]["ask"] = []
        # De Telegram-plugin (gebruikersniveau) mag in een profielsessie niet meedraaien: twee lezers van één bot.
        data["enabledPlugins"] = {"telegram@claude-plugins-official": False}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _mcp(inst: dict, scopes: list[str] | None = None, profile: str | None = None) -> str:
    env = {"VOR_BRAIN": inst["paths"]["brain"]}
    if scopes is not None:
        env["VOR_SCOPES"] = ",".join(scopes)
        env["VOR_PROFILE"] = profile or ""
    data = {"mcpServers": {"vor": {"command": _vor_mcp_commando(), "args": [], "env": env}}}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _generated_yaml(inst: dict) -> str:
    data = {"scopes": inst["scopes"], "proactive": inst["proactive"]}
    header = f"# {MARKER} uit vor.yaml. Niet met de hand bewerken; wijzig vor.yaml en draai `vor apply`.\n"
    return header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000)


def _plan_profile(plan: "Plan", inst: dict, repo: Path, dir_: Path, p: dict) -> None:
    """De werkmap van een beperkt profiel: eigen werkregels, alleen de toegestane kaders, geen specialisten."""
    agent = repo / "agent"
    scopes = list(p["scopes"])
    w = values(inst, p)
    plan.files[dir_ / "SOUL.md"] = (
        f"<!-- {MARKER} uit agent/agents/vor/SOUL.md. Niet met de hand bewerken. -->\n\n"
        + fill_in((agent / "agents" / "vor" / "SOUL.md").read_text(encoding="utf-8"), w, source="SOUL.md"), False)
    plan.files[dir_ / "CLAUDE.md"] = (
        fill_in((agent / "CLAUDE.md.template").read_text(encoding="utf-8"), w, source="CLAUDE.md.template"), False)
    plan.files[dir_ / ".claude" / "settings.json"] = (_settings(repo, w, scopes, dir_.name), False)
    plan.files[dir_ / ".mcp.json"] = (_mcp(inst, scopes, dir_.name), False)
    for hook in sorted((agent / "hooks").glob("*.sh")):
        plan.files[dir_ / ".claude" / "hooks" / hook.name] = (hook.read_text(encoding="utf-8"), True)


@dataclass
class Plan:
    """Wat `vor apply` gaat doen: doelpad → (nieuwe inhoud, uitvoerbaar)."""

    files: dict[Path, tuple[str, bool]] = field(default_factory=dict)
    remove: list[Path] = field(default_factory=list)
    dirs: list[Path] = field(default_factory=list)
    notifications: list[str] = field(default_factory=list)


def _within(path: Path, older: Path) -> bool:
    path, older = path.resolve(), older.resolve()
    return path == older or older in path.parents


def create_plan(inst: dict, repo: Path | None = None) -> Plan:
    repo = repo or repo_map()
    runtime = Path(inst["paths"]["runtime"])
    brain = Path(inst["paths"]["brain"])
    if _within(runtime, repo):
        raise ValueError(f"paden.runtime ({runtime}) mag niet in de repo staan; kies bijv. /home/vor/runtime")
    if _within(runtime, brain) or _within(brain, runtime):
        raise ValueError("paden.runtime en paden.brain moeten los van elkaar staan")

    w = values(inst)
    plan = Plan()
    agent = repo / "agent"

    plan.files[runtime / "SOUL.md"] = (
        f"<!-- {MARKER} uit agent/agents/vor/SOUL.md. Niet met de hand bewerken. -->\n\n"
        + fill_in((agent / "agents" / "vor" / "SOUL.md").read_text(encoding="utf-8"), w, source="SOUL.md"),
        False,
    )
    plan.files[runtime / "CLAUDE.md"] = (
        fill_in((agent / "CLAUDE.md.template").read_text(encoding="utf-8"), w, source="CLAUDE.md.template"),
        False,
    )
    plan.files[runtime / ".claude" / "settings.json"] = (_settings(repo, w), False)
    plan.files[runtime / ".mcp.json"] = (_mcp(inst), False)

    agents_target = runtime / ".claude" / "agents"
    new = personas(agent / "agents")
    for name, text in new.items():
        plan.files[agents_target / name] = (text, False)
    if agents_target.exists():
        for old in sorted(agents_target.glob("*.md")):
            if old.name not in new and MARKER in old.read_text(encoding="utf-8", errors="replace"):
                plan.remove.append(old)

    for hook in sorted((agent / "hooks").glob("*.sh")):
        plan.files[runtime / ".claude" / "hooks" / hook.name] = (hook.read_text(encoding="utf-8"), True)

    # Mods (zoals `vor-meter`) staan in de runtime-map en worden per sessie geladen via CLAUDE_CODE_PLUGIN_DIRS.
    mods = agent / "mods"
    if mods.is_dir():
        for f in sorted(p for p in mods.rglob("*") if p.is_file() and not p.name.endswith(".test.ts")):
            plan.files[runtime / "mods" / f.relative_to(mods)] = (f.read_text(encoding="utf-8"), False)

    # De timer van de slaapfase volgt de tijdzone uit vor.yaml. Root installeert hem (zie `vor check`).
    timer = repo / "deploy" / "systemd" / "vor-sleep-phase.timer.template"
    plan.files[runtime / "systemd" / "vor-sleep-phase.timer"] = (
        fill_in(timer.read_text(encoding="utf-8"), w, source=timer.name), False)

    for name in ("briefing", "evening_question"):
        template = repo / "deploy" / "systemd" / f"vor-{name.replace('_', '-')}.timer.template"
        plan.files[runtime / "systemd" / f"vor-{name.replace('_', '-')}.timer"] = (
            fill_in(template.read_text(encoding="utf-8"), w, source=template.name), False)

    plan.dirs.append(runtime / "workspace")

    profile_dir = Path(inst["paths"]["profiles"])
    if inst["profiles"] and (
        _within(profile_dir, repo) or _within(profile_dir, brain) or _within(profile_dir, runtime)
        or _within(runtime, profile_dir)
    ):
        raise ValueError(f"paden.profielen ({profile_dir}) moet los staan van de repo, de brain en de werkmap van "
                         "Vör; een werkmap erbinnen zou de werkregels van de eigenaar erven")
    for key, p in inst["profiles"].items():
        _plan_profile(plan, inst, repo, profile_dir / key, p)
    if profile_dir.is_dir():
        for dir_ in sorted(m for m in profile_dir.iterdir() if m.is_dir() and m.name not in inst["profiles"]):
            plan.notifications.append(f"{dir_} hoort bij een profiel dat niet meer in vor.yaml staat; verwijder het met de hand")

    if (brain / ".vor").is_dir():
        plan.files[brain / ".vor" / "generated.yaml"] = (_generated_yaml(inst), False)
    else:
        plan.notifications.append(f"brain {brain} bestaat nog niet; kaders worden pas weggeschreven na `vor setup`")
    return plan


@dataclass
class Result:
    new: list[Path] = field(default_factory=list)
    changed: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    diffs: dict[Path, str] = field(default_factory=dict)
    notifications: list[str] = field(default_factory=list)

    @property
    def changes(self) -> int:
        return len(self.new) + len(self.changed) + len(self.removed)


def run_out(plan: Plan, *, dry: bool = False) -> Result:
    res = Result(notifications=list(plan.notifications))
    for path, (content, executable) in plan.files.items():
        if path.exists():
            old = path.read_text(encoding="utf-8", errors="replace")
            if old == content:
                res.unchanged.append(path)
                if not dry and executable:
                    path.chmod(0o755)
                continue
            res.changed.append(path)
            res.diffs[path] = "".join(
                difflib.unified_diff(old.splitlines(True), content.splitlines(True), f"{path} (nu)", f"{path} (nieuw)")
            )
        else:
            res.new.append(path)
        if not dry:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text(content, encoding="utf-8")
            temporary.chmod(0o755 if executable else 0o644)
            os.replace(temporary, path)
    for path in plan.remove:
        res.removed.append(path)
        if not dry:
            path.unlink()
    if not dry:
        for m in plan.dirs:
            m.mkdir(parents=True, exist_ok=True)
    return res


def show(res: Result, *, diff: bool = False, dry: bool = False, out=None) -> None:
    out = out or sys.stdout
    for path in res.new:
        print(f"  + {path}", file=out)
    for path in res.changed:
        print(f"  ~ {path}", file=out)
        if diff:
            print(res.diffs[path], file=out)
    for path in res.removed:
        print(f"  - {path}", file=out)
    for m in res.notifications:
        print(f"  ! {m}", file=out)
    if res.changes == 0:
        print("Alles is al bijgewerkt.", file=out)
    else:
        if dry:
            print(f"{res.changes} wijziging(en) klaar; draai zonder --droog om toe te passen.", file=out)
        else:
            print(f"{res.changes} wijziging(en) doorgevoerd, {len(res.unchanged)} bestand(en) ongewijzigd.", file=out)
