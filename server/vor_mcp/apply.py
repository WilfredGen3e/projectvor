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
    systemd/vor-slaapfase.timer   timer met jouw tijdzone (root kopieert hem naar /etc/systemd/system)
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

from .sjabloon import vul_in

MARKER = "Gegenereerd door `vor apply`"

WERKWIJZE_ZINNEN = {
    "stap_voor_stap": "Stap voor stap: geef één stap, wacht tot {naam} \"gedaan\" zegt, en geef dan pas de volgende.",
    "eerlijk_over_onzekerheid": "Zeg eerlijk als je iets niet zeker weet en noem dan de zekerheid van wat je uit je geheugen haalt.",
    "verbanden_leggen": "Leg uit jezelf verbanden met eerdere ideeën, plannen en beslissingen.",
    "avond_formaat": "Knip grote dingen op in stukken die in één avond passen.",
}

TEGENSPRAAK_ZINNEN = {
    "altijd": "Spreek tegen als je het ergens niet mee eens bent of een betere aanpak ziet, ook ongevraagd.",
    "belangrijk": "Spreek tegen bij fouten, risico's en duidelijk betere alternatieven; laat kleinigheden gaan.",
    "op_verzoek": "Geef je mening als {naam} erom vraagt; wijs wel altijd op fouten en risico's.",
}


def repo_map() -> Path:
    """De repo waar dit pakket uit komt (bij `pip install -e server`), of $VOR_REPO."""
    if os.environ.get("VOR_REPO"):
        return Path(os.environ["VOR_REPO"])
    return Path(__file__).resolve().parents[2]


def _vor_mcp_commando() -> str:
    gevonden = shutil.which("vor-mcp")
    if gevonden:
        return gevonden
    return str(Path(sys.executable).parent / "vor-mcp")


def waarden(inst: dict, profiel: dict | None = None) -> dict[str, object]:
    """Variabelen voor de sjablonen. Met `profiel` (een extra profiel uit vor.yaml) alleen wat daarbij hoort."""
    p = profiel or {}
    naam = p.get("naam", inst["naam"])
    kaders = p.get("kaders", inst["kaders"])
    regels = [zin.format(naam=naam) for sleutel, zin in WERKWIJZE_ZINNEN.items() if inst["werkwijze"].get(sleutel)]
    regels.append(TEGENSPRAAK_ZINNEN[inst["tegenspraak"]].format(naam=naam))
    pro = inst["proactief"]
    return {
        "naam": naam,
        "taal": p.get("taal", inst["taal"]),
        "tijdzone": inst["tijdzone"],
        "eenheden": inst["eenheden"],
        "toon": p.get("toon", inst["toon"]),
        "over_gebruiker": p.get("over", "").strip() if profiel else inst["over_gebruiker"].strip(),
        "volledig": profiel is None,
        "beperkt": profiel is not None,
        "kaders_lijst": ", ".join(kaders),
        "werkwijze": "\n".join(f"- {r}" for r in regels),
        "telegram": pro["telegram"] and profiel is None,
        "briefing": pro["briefing"],
        "avondvraag": pro["avondvraag"],
        "stilte_van": pro["stilte"][0],
        "stilte_tot": pro["stilte"][1],
        "max_berichten": pro["max_berichten_per_dag"],
        "kaders": "\n".join(f"- `{k}`" for k in kaders),
        "brain": inst["paden"]["brain"],
        "kennis_per_vraag": "aan" if inst["kennis_per_vraag"] else "uit",
        "onthoud_herinnering": str(inst["onthoud_herinnering"]),
        "kennis_hook": bool(inst["kennis_per_vraag"]),
        "geen_kennis_hook": not inst["kennis_per_vraag"],
        "staat": inst["paden"]["staat"],
        "env_map": str(Path(inst["paden"]["env"]).parent),
    }


def personas(agents_map: Path) -> dict[str, str]:
    """Zet agent/agents/<naam>/{SOUL.md,config.yaml} om naar Claude Code-subagents (bestandsnaam → tekst)."""
    uit: dict[str, str] = {}
    for map_ in sorted(p for p in agents_map.iterdir() if p.is_dir()):
        soul, conf = map_ / "SOUL.md", map_ / "config.yaml"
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
        tekst += f"<!-- {MARKER}. Niet met de hand bewerken. -->\n\n"
        tekst += soul.read_text(encoding="utf-8")
        uit[f"{c['naam']}.md"] = tekst
    return uit


# Een beperkt profiel krijgt alleen de geheugentools: geen opdrachtregel, geen werkmap, geen web, geen git.
_BEPERKT_TOEGESTAAN = ("mcp__vor__search", "mcp__vor__read", "mcp__vor__remember", "mcp__vor__confirm",
                       "mcp__vor__relate", "mcp__vor__conflicts", "mcp__vor__resolve_conflict", "mcp__vor__inbox",
                       "mcp__vor__journal")


def _settings(repo: Path, w: dict, kaders: list[str] | None = None, profiel: str | None = None) -> str:
    tekst = vul_in((repo / "agent" / "settings.json").read_text(encoding="utf-8"), w, bron="agent/settings.json")
    data = json.loads(tekst)  # geldige JSON afdwingen
    if kaders is not None:
        data["env"]["VOR_KADERS"] = ",".join(kaders)
        data["env"]["VOR_PROFIEL"] = profiel or ""
        data["permissions"]["allow"] = [r for r in data["permissions"]["allow"] if r in _BEPERKT_TOEGESTAAN]
        data["permissions"]["ask"] = []
        # De Telegram-plugin (gebruikersniveau) mag in een profielsessie niet meedraaien: twee lezers van één bot.
        data["enabledPlugins"] = {"telegram@claude-plugins-official": False}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _mcp(inst: dict, kaders: list[str] | None = None, profiel: str | None = None) -> str:
    env = {"VOR_BRAIN": inst["paden"]["brain"]}
    if kaders is not None:
        env["VOR_KADERS"] = ",".join(kaders)
        env["VOR_PROFIEL"] = profiel or ""
    data = {"mcpServers": {"vor": {"command": _vor_mcp_commando(), "args": [], "env": env}}}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _gegenereerd_yaml(inst: dict) -> str:
    data = {"kaders": inst["kaders"], "proactief": inst["proactief"]}
    kop = f"# {MARKER} uit vor.yaml. Niet met de hand bewerken; wijzig vor.yaml en draai `vor apply`.\n"
    return kop + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000)


def _plan_profiel(plan: "Plan", inst: dict, repo: Path, map_: Path, p: dict) -> None:
    """De werkmap van een beperkt profiel: eigen werkregels, alleen de toegestane kaders, geen specialisten."""
    agent = repo / "agent"
    kaders = list(p["kaders"])
    w = waarden(inst, p)
    plan.bestanden[map_ / "SOUL.md"] = (
        f"<!-- {MARKER} uit agent/agents/vor/SOUL.md. Niet met de hand bewerken. -->\n\n"
        + vul_in((agent / "agents" / "vor" / "SOUL.md").read_text(encoding="utf-8"), w, bron="SOUL.md"), False)
    plan.bestanden[map_ / "CLAUDE.md"] = (
        vul_in((agent / "CLAUDE.md.template").read_text(encoding="utf-8"), w, bron="CLAUDE.md.template"), False)
    plan.bestanden[map_ / ".claude" / "settings.json"] = (_settings(repo, w, kaders, map_.name), False)
    plan.bestanden[map_ / ".mcp.json"] = (_mcp(inst, kaders, map_.name), False)
    for hook in sorted((agent / "hooks").glob("*.sh")):
        plan.bestanden[map_ / ".claude" / "hooks" / hook.name] = (hook.read_text(encoding="utf-8"), True)


@dataclass
class Plan:
    """Wat `vor apply` gaat doen: doelpad → (nieuwe inhoud, uitvoerbaar)."""

    bestanden: dict[Path, tuple[str, bool]] = field(default_factory=dict)
    verwijderen: list[Path] = field(default_factory=list)
    mappen: list[Path] = field(default_factory=list)
    meldingen: list[str] = field(default_factory=list)


def _binnen(pad: Path, ouder: Path) -> bool:
    pad, ouder = pad.resolve(), ouder.resolve()
    return pad == ouder or ouder in pad.parents


def maak_plan(inst: dict, repo: Path | None = None) -> Plan:
    repo = repo or repo_map()
    runtime = Path(inst["paden"]["runtime"])
    brain = Path(inst["paden"]["brain"])
    if _binnen(runtime, repo):
        raise ValueError(f"paden.runtime ({runtime}) mag niet in de repo staan; kies bijv. /home/vor/runtime")
    if _binnen(runtime, brain) or _binnen(brain, runtime):
        raise ValueError("paden.runtime en paden.brain moeten los van elkaar staan")

    w = waarden(inst)
    plan = Plan()
    agent = repo / "agent"

    plan.bestanden[runtime / "SOUL.md"] = (
        f"<!-- {MARKER} uit agent/agents/vor/SOUL.md. Niet met de hand bewerken. -->\n\n"
        + vul_in((agent / "agents" / "vor" / "SOUL.md").read_text(encoding="utf-8"), w, bron="SOUL.md"),
        False,
    )
    plan.bestanden[runtime / "CLAUDE.md"] = (
        vul_in((agent / "CLAUDE.md.template").read_text(encoding="utf-8"), w, bron="CLAUDE.md.template"),
        False,
    )
    plan.bestanden[runtime / ".claude" / "settings.json"] = (_settings(repo, w), False)
    plan.bestanden[runtime / ".mcp.json"] = (_mcp(inst), False)

    agents_doel = runtime / ".claude" / "agents"
    nieuw = personas(agent / "agents")
    for naam, tekst in nieuw.items():
        plan.bestanden[agents_doel / naam] = (tekst, False)
    if agents_doel.exists():
        for oud in sorted(agents_doel.glob("*.md")):
            if oud.name not in nieuw and MARKER in oud.read_text(encoding="utf-8", errors="replace"):
                plan.verwijderen.append(oud)

    for hook in sorted((agent / "hooks").glob("*.sh")):
        plan.bestanden[runtime / ".claude" / "hooks" / hook.name] = (hook.read_text(encoding="utf-8"), True)

    # Mods (zoals `vor-meter`) staan in de runtime-map en worden per sessie geladen via CLAUDE_CODE_PLUGIN_DIRS.
    mods = agent / "mods"
    if mods.is_dir():
        for f in sorted(p for p in mods.rglob("*") if p.is_file() and not p.name.endswith(".test.ts")):
            plan.bestanden[runtime / "mods" / f.relative_to(mods)] = (f.read_text(encoding="utf-8"), False)

    # De timer van de slaapfase volgt de tijdzone uit vor.yaml. Root installeert hem (zie `vor check`).
    timer = repo / "deploy" / "systemd" / "vor-slaapfase.timer.sjabloon"
    plan.bestanden[runtime / "systemd" / "vor-slaapfase.timer"] = (
        vul_in(timer.read_text(encoding="utf-8"), w, bron=timer.name), False)

    for naam in ("briefing", "avondvraag"):
        sjabloon = repo / "deploy" / "systemd" / f"vor-{naam}.timer.sjabloon"
        plan.bestanden[runtime / "systemd" / f"vor-{naam}.timer"] = (
            vul_in(sjabloon.read_text(encoding="utf-8"), w, bron=sjabloon.name), False)

    plan.mappen.append(runtime / "workspace")

    profielmap = Path(inst["paden"]["profielen"])
    if inst["profielen"] and (
        _binnen(profielmap, repo) or _binnen(profielmap, brain) or _binnen(profielmap, runtime)
        or _binnen(runtime, profielmap)
    ):
        raise ValueError(f"paden.profielen ({profielmap}) moet los staan van de repo, de brain en de werkmap van "
                         "Vör; een werkmap erbinnen zou de werkregels van de eigenaar erven")
    for sleutel, p in inst["profielen"].items():
        _plan_profiel(plan, inst, repo, profielmap / sleutel, p)
    if profielmap.is_dir():
        for map_ in sorted(m for m in profielmap.iterdir() if m.is_dir() and m.name not in inst["profielen"]):
            plan.meldingen.append(f"{map_} hoort bij een profiel dat niet meer in vor.yaml staat; verwijder het met de hand")

    if (brain / ".vor").is_dir():
        plan.bestanden[brain / ".vor" / "gegenereerd.yaml"] = (_gegenereerd_yaml(inst), False)
    else:
        plan.meldingen.append(f"brain {brain} bestaat nog niet; kaders worden pas weggeschreven na `vor setup`")
    return plan


@dataclass
class Resultaat:
    nieuw: list[Path] = field(default_factory=list)
    gewijzigd: list[Path] = field(default_factory=list)
    ongewijzigd: list[Path] = field(default_factory=list)
    verwijderd: list[Path] = field(default_factory=list)
    diffs: dict[Path, str] = field(default_factory=dict)
    meldingen: list[str] = field(default_factory=list)

    @property
    def wijzigingen(self) -> int:
        return len(self.nieuw) + len(self.gewijzigd) + len(self.verwijderd)


def voer_uit(plan: Plan, *, droog: bool = False) -> Resultaat:
    res = Resultaat(meldingen=list(plan.meldingen))
    for pad, (inhoud, uitvoerbaar) in plan.bestanden.items():
        if pad.exists():
            oud = pad.read_text(encoding="utf-8", errors="replace")
            if oud == inhoud:
                res.ongewijzigd.append(pad)
                if not droog and uitvoerbaar:
                    pad.chmod(0o755)
                continue
            res.gewijzigd.append(pad)
            res.diffs[pad] = "".join(
                difflib.unified_diff(oud.splitlines(True), inhoud.splitlines(True), f"{pad} (nu)", f"{pad} (nieuw)")
            )
        else:
            res.nieuw.append(pad)
        if not droog:
            pad.parent.mkdir(parents=True, exist_ok=True)
            tijdelijk = pad.with_name(pad.name + ".tmp")
            tijdelijk.write_text(inhoud, encoding="utf-8")
            tijdelijk.chmod(0o755 if uitvoerbaar else 0o644)
            os.replace(tijdelijk, pad)
    for pad in plan.verwijderen:
        res.verwijderd.append(pad)
        if not droog:
            pad.unlink()
    if not droog:
        for m in plan.mappen:
            m.mkdir(parents=True, exist_ok=True)
    return res


def toon(res: Resultaat, *, diff: bool = False, droog: bool = False, uit=None) -> None:
    uit = uit or sys.stdout
    for pad in res.nieuw:
        print(f"  + {pad}", file=uit)
    for pad in res.gewijzigd:
        print(f"  ~ {pad}", file=uit)
        if diff:
            print(res.diffs[pad], file=uit)
    for pad in res.verwijderd:
        print(f"  - {pad}", file=uit)
    for m in res.meldingen:
        print(f"  ! {m}", file=uit)
    if res.wijzigingen == 0:
        print("Alles is al bijgewerkt.", file=uit)
    else:
        if droog:
            print(f"{res.wijzigingen} wijziging(en) klaar; draai zonder --droog om toe te passen.", file=uit)
        else:
            print(f"{res.wijzigingen} wijziging(en) doorgevoerd, {len(res.ongewijzigd)} bestand(en) ongewijzigd.", file=uit)
