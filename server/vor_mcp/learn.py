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

from . import learn_budget, limit, skills, evals, watch

BASELINE_MAX_OLD = timedelta(days=3)
JUDGE_MODEL = "haiku"


# ---------------------------------------------------------------- meldingen voor de ochtend


def _queue(state) -> Path:
    return Path(state) / "learn-notifications.json"


def waiting(state) -> dict[str, str]:
    try:
        return {k: v for k, v in json.loads(_queue(state).read_text(encoding="utf-8")).items() if isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def announce(state, text: str, now: datetime | None = None) -> None:
    row = waiting(state)
    row[(now or datetime.now(timezone.utc)).strftime("%Y%m%d%H%M%S")] = text
    Path(state).mkdir(parents=True, exist_ok=True)
    _queue(state).write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")


def handled(state, key: str) -> None:
    row = waiting(state)
    if row.pop(key, None) is not None:
        _queue(state).write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- automatisch oordeel (Haiku, zonder tools)


def claude_judge(prompt: str, *, claude: str | None = None, workdir: Path, timeout: int = 120) -> str:
    """Een losse vraag aan Haiku, zonder tools en zonder Vörs eigen instructies. Geeft de tekst of ''."""
    if not claude:
        from .check import claude_path

        claude = claude_path()
    if not claude:
        return ""
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([claude, "-p", "--model", JUDGE_MODEL, "--output-format", "json", "--", prompt],
                           cwd=workdir, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return str(json.loads(r.stdout).get("result", ""))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""


def automatic_verdict(rows: list[dict], judge) -> None:
    """Zet `oordeel` (True/False/None) per rij; een onduidelijk antwoord blijft None en telt niet mee."""
    for r in rows:
        if r.get("error") or not r.get("answer"):
            r["verdict"] = False if r.get("error") else None
            continue
        answer = judge(
            "Je beoordeelt een antwoord. Zegt het antwoord inhoudelijk hetzelfde als het verwachte antwoord "
            "(extra woorden mogen, een andere of ontbrekende kernfeit niet)? Antwoord met alleen JA of NEE.\n\n"
            f"Vraag: {r['query']}\nVerwacht: {r['expected']}\nAntwoord: {r['answer']}").strip().upper()
        r["verdict"] = True if answer.startswith("YES") else False if answer.startswith("NO") else None
        r["judged_by"] = JUDGE_MODEL


def good(run: dict) -> tuple[int, int]:
    b = [r for r in run["questions"] if r.get("verdict") is not None]
    return sum(1 for r in b if r["verdict"]), len(b)


# ---------------------------------------------------------------- de lus


def baseline(inst: dict, now: datetime) -> dict | None:
    """De nieuwste beoordeelde draai-run van maximaal drie dagen oud."""
    for run in reversed(evals.runs(inst)):
        if run.get("mode") != "run":
            continue
        try:
            old = now - datetime.fromisoformat(run["time"]).astimezone(timezone.utc)
        except (KeyError, ValueError):
            continue
        if old <= BASELINE_MAX_OLD and good(run)[1] >= max(1, len(run["questions"]) - 1):
            return run
    return None


def learn_loop(inst: dict, *, run_eval, judge, teacher, curator=None, now: datetime | None = None, out=None) -> str:
    """Eén nacht. `draai_toets()` geeft rijen (zonder oordeel), `leraar()` doet de agent-aanroep. Geeft een regel terug."""
    now = now or datetime.now(timezone.utc)
    out = out or sys.stdout
    state = inst["paths"]["state"]

    def say(text: str) -> str:
        print(text, file=out)
        return text

    if inst.get("autonomy", "trial") == "out":
        return say("leren: autonomie staat uit")
    for name in skills.decay(inst, now):
        announce(state, f"Skill {name} is na de proefperiode naar het archief gegaan (niet gebruikt).", now)
    from . import specialists

    for name in specialists.decay(inst, now):
        announce(state, f"Het voorstel voor specialist {name} is verlopen (14 dagen zonder oordeel) en staat in het archief.", now)
    may, reason = watch.may_background(inst, now)
    if not may:
        return say(f"leren overgeslagen: {reason}")
    may, reason = learn_budget.may_learning(inst, now)
    if not may:
        return say(f"leren overgeslagen: {reason}")

    before_ = baseline(inst, now)
    if before_ is None:
        rows = run_eval()
        automatic_verdict(rows, judge)
        evals.store(inst, "run", rows, "learn_loop", now=now.astimezone(), label="learn-loop-baseline")
        before_ = {"questions": rows}
    sha_before = skills.header(inst)

    learn_budget.start(state, "teacher", "learning", now)
    try:
        teacher()
        if curator is not None and candidates_improve(inst, now):
            curator()
    finally:
        learn_budget.stop(state, datetime.now(timezone.utc))
    changes = skills.own_changes_since(inst, sha_before)
    if not changes:
        return say("leren: niets nieuws geleerd")
    names = sorted({re.sub(r"^skill [a-z]+: (\S+).*$", r"\1", w) for w in changes})
    what = ", ".join(names)

    if all(w.startswith("skill concept:") for w in changes):   # alleen concepten: niets actiefs om te toetsen
        announce(state, f"Concept-skill klaar voor jouw oordeel: {what}. Stuur /goedkeur {names[0]} of /archiveer {names[0]}.", now)
        return say(f"leren: concept {what}")

    after_rows = run_eval()
    automatic_verdict(after_rows, judge)
    evals.store(inst, "run", after_rows, "learn_loop", now=datetime.now().astimezone(), label="learn-loop-after-" + "+".join(names))
    g_before, n_before = good(before_)
    g_after, n_after = good({"questions": after_rows})
    if n_after and g_after < g_before:
        # bewaar het bewijs vóór het terugdraaien: daarna bestaan nieuwe skills niet meer
        evidence = {s["name"]: s.get("evidence", []) for s in skills.items(inst) if s["name"] in names}
        for _ in changes:
            skills.revert(inst)
        for name in names:
            skills.remember_refused(inst, name, evidence.get(name, []), "de toets werd slechter", now)
        announce(state, f"Ik wijzigde {what}, maar de toets werd slechter ({g_before}/{n_before} → {g_after}/{n_after}). "
                    "Ik heb het teruggedraaid.", now)
        return say(f"leren: {what} teruggedraaid ({g_before}/{n_before} → {g_after}/{n_after})")
    kind = "Verbeterde skill" if any(w.startswith("skill verbeterd:") for w in changes) else "Nieuwe skill"
    announce(state, f"{kind} op proef: {what} (toets {g_before}/{n_before} → {g_after}/{n_after}). Stuur /terug om de laatste wijziging terug te draaien.", now)
    return say(f"leren: {what} actief op proef (toets {g_before}/{n_before} → {g_after}/{n_after})")


def card_round(inst: dict, memory, *, cardmaker, now: datetime | None = None, out=None) -> str:
    """Houd de profielkaart bij (F-32): alleen bij genoeg nieuwe kennis en binnen de budgetten. Geeft een regel terug."""
    from . import card

    now = now or datetime.now(timezone.utc)
    out = out or sys.stdout
    state = inst["paths"]["state"]
    if inst.get("autonomy", "trial") == "out":
        return "kaart: autonomie staat uit"
    yes, reason = card.needed(memory, now)
    if not yes:
        print(f"kaart: niet nodig ({reason})", file=out)
        return "niet nodig"
    for port in (watch.may_background(inst, now), learn_budget.may_learning(inst, now)):
        if not port[0]:
            print(f"kaart overgeslagen: {port[1]}", file=out)
            return "skipped"
    before_, _ = card.read(memory.brain)
    learn_budget.start(state, "cardmaker", "learning", now)
    try:
        cardmaker()
    finally:
        learn_budget.stop(state, datetime.now(timezone.utc))
    after, _ = card.read(memory.brain)
    if after and after != before_:
        announce(state, f"Ik heb je profielkaart bijgewerkt ({len(after)} tekens). Bekijk hem met /kaart; /kaart wis haalt hem weg.", now)
        print("kaart: bijgewerkt", file=out)
        return "updated"
    print("kaart: ongewijzigd", file=out)
    return "unchanged"


def candidates_improve(inst: dict, now: datetime) -> list[str]:
    """Skills die vaak genoeg zijn gebruikt om te verbeteren en niet net zijn verbeterd (F-33)."""
    out = []
    for s in skills.items(inst):
        if s.get("tier") != "A" or int(s.get("used", 0)) < skills.MIN_USAGE_IMPROVE:
            continue
        if s.get("improved") and now - datetime.fromisoformat(s["improved"]) < skills.IMPROVE_PAUSE:
            continue
        out.append(s["name"])
    return out


def run_real(inst: dict) -> str:
    """De lus met de echte onderdelen: Claude voor de toets, de oordelaar en de leraar."""
    from .bridge import ClaudeRunner
    from .check import claude_path

    claude = claude_path()
    runner = ClaudeRunner()
    runtime = Path(inst["paths"]["runtime"])
    work = Path(inst["paths"]["state"]) / "evals" / "verdict"

    def eval_run():
        return evals.set_questions(inst, evals.read_questions(inst), runner)

    def judge(prompt: str) -> str:
        return claude_judge(prompt, claude=claude, workdir=work)

    def teacher():
        from . import limit

        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("TELEGRAM_")}
        env.update(limit.plugin_env(runtime))
        env["VOR_LEARN_LOOP"] = "1"
        subprocess.run([claude or "claude", "-p", "--model", "sonnet", "--allowedTools",
                        "mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts",
                        "Bash(vor skill create:*)", "Bash(vor skill list)", "Bash(vor search:*)", "Bash(vor read:*)",
                        "--", "Laat de subagent leraar kijken of er uit de lessen en correcties een skill volgt."],
                       cwd=runtime, env=env, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)

    def curator():
        from . import limit

        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("TELEGRAM_")}
        env.update(limit.plugin_env(runtime))
        env["VOR_LEARN_LOOP"] = "1"
        subprocess.run([claude or "claude", "-p", "--model", "sonnet", "--allowedTools",
                        "mcp__vor__search", "mcp__vor__read", "mcp__vor__search_conversations",
                        "Bash(vor skill improve:*)", "Bash(vor skill list)", "Bash(vor skill show:*)",
                        "Bash(vor search:*)", "Bash(vor read:*)",
                        "--", "Laat de subagent curator kijken of een vaak gebruikte skill beter kan."],
                       cwd=runtime, env=env, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)

    def cardmaker():
        from . import limit

        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("TELEGRAM_")}
        env.update(limit.plugin_env(runtime))
        env["VOR_LEARN_LOOP"] = "1"
        subprocess.run([claude or "claude", "-p", "--model", "sonnet", "--allowedTools",
                        "mcp__vor__search", "mcp__vor__read", "Bash(vor card show)", "Bash(vor card write)",
                        "Bash(vor search:*)", "Bash(vor read:*)",
                        "--", "Laat de subagent kaartmaker de profielkaart bijwerken."],
                       cwd=runtime, env=env, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)

    result = learn_loop(inst, run_eval=eval_run, judge=judge, teacher=teacher, curator=curator)
    from .memory import Memory

    g = Memory(inst["paths"]["brain"], scopes=None)
    try:
        card_round(inst, g, cardmaker=cardmaker)
    finally:
        g.close()
    return result


def overview(inst: dict) -> dict:
    """Wat de beheerpagina over het leren toont (alleen lezen, gewone code)."""
    state = inst["paths"]["state"]
    measurement = limit.read(state)
    runs = [r for r in evals.runs(inst) if r.get("mode") == "run"]
    g, n = good(runs[-1]) if runs else (0, 0)
    return {
        "skills": {kind: skills.items(inst, kind) for kind in ("active", "drafts", "archive")},
        "learn_budget": learn_budget.may_learning(inst)[1],
        "limits": limit.summary(measurement) if measurement and not limit.is_old(measurement) else "",
        "evals": f"{g}/{n} goed ({runs[-1]['time'][:10]})" if runs else "nog niet gedraaid",
        "autonomy": inst.get("autonomy", "trial"),
    }
