"""`vor eval`: measure the memory with your own questions, before and after a change (baseline, PRD §13).

- Questions live in `<state>/evals/questions.yaml` (personal, so outside the repo, and unreadable for the model:
  `/var/lib/vor` is on deny). Per question: `query`, `expected` (for you, the model never sees it) and optionally
  `note` (the ID of the note that contains the answer).
- `vor eval search` measures only the search, in code, without a model: is the note in the best 1 / 5?
- `vor eval run` asks every question in a fresh session as the owner, with only read tools (an eval never writes
  to the memory), and has you mark each question right or wrong.
- `vor eval results` shows the saved runs and what has changed compared to the previous one.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from . import limit

READ_TOOLS = {"mcp__vor__search", "mcp__vor__read", "mcp__vor__conflicts"}
READ_BASH = ("Bash(vor search", "Bash(vor read")
EXAMPLE = """# Questions for `vor eval`. This file is personal and lives outside the repo.
# query:    what you ask Vör, as you would type it in Telegram
# expected: what a good answer contains (only for you; the model never sees this)
# note:     (optional) ID of the note with the answer, for `vor eval search`
- query: "How do I drink my coffee?"
  expected: "With milk, no sugar"
  note: ""
"""


class EvalError(RuntimeError):
    pass


@dataclass
class Query:
    nr: int
    query: str
    expected: str
    note: str = ""


def eval_map(inst: dict) -> Path:
    return Path(inst["paths"]["state"]) / "evals"


def read_questions(inst: dict) -> list[Query]:
    path = eval_map(inst) / "questions.yaml"
    if not path.exists():
        raise EvalError(f"{path} does not exist; create it with `vor eval new`")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except yaml.YAMLError as e:
        raise EvalError(f"{path} is not valid YAML: {e}") from e
    if not isinstance(data, list):
        raise EvalError(f"{path}: expected a list of questions")
    out = []
    for i, r in enumerate(data, 1):
        if not isinstance(r, dict) or not str(r.get("query", "")).strip() or not str(r.get("expected", "")).strip():
            raise EvalError(f"{path}: question {i} lacks `query` or `expected`")
        out.append(Query(i, str(r["query"]).strip(), str(r["expected"]).strip(), str(r.get("note") or "").strip()))
    return out


def create_example(inst: dict) -> Path:
    path = eval_map(inst) / "questions.yaml"
    if path.exists():
        raise EvalError(f"{path} already exists; I overwrite nothing")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(EXAMPLE, encoding="utf-8")
    path.chmod(0o600)
    return path


def select(questions: list[Query], nrs: list[int] | None) -> list[Query]:
    if not nrs:
        return questions
    unknown = [n for n in nrs if n not in {v.nr for v in questions}]
    if unknown:
        raise EvalError(f"unknown question number: {', '.join(map(str, unknown))}")
    return [v for v in questions if v.nr in nrs]


# ---------------------------------------------------------------- search (without model)


def measure_searching(memory, questions: list[Query]) -> list[dict]:
    out = []
    for v in questions:
        if not v.note:
            out.append({"nr": v.nr, "query": v.query, "note": "", "rank": None, "skipped": True})
            continue
        ids = [t["id"] for t in memory.search(v.query, max_=10)["hits"]]
        rank = ids.index(v.note) + 1 if v.note in ids else None
        out.append({"nr": v.nr, "query": v.query, "note": v.note, "rank": rank, "skipped": False})
    return out


# ---------------------------------------------------------------- asking the model


def read_tools(allow: list[str]) -> list[str]:
    """Read only: no remember, journal, web or writing files during an eval."""
    return [t for t in allow if t in READ_TOOLS or t.startswith(READ_BASH)]


def environment(inst: dict, basis_env: dict[str, str] | None = None) -> tuple[Path, dict[str, str], list[str]]:
    """The same workdir and environment as an owner message via the bridge, with only read tools."""
    paths = inst["paths"]
    cwd = Path(paths["runtime"])
    settings = cwd / ".claude" / "settings.json"
    try:
        allow = list(json.loads(settings.read_text(encoding="utf-8"))["permissions"]["allow"])
    except (OSError, ValueError, KeyError) as e:
        raise EvalError(f"the workdir is not ready ({settings}); run `vor apply`") from e
    env = {k: v for k, v in (basis_env if basis_env is not None else os.environ).items()
           if not k.startswith("TELEGRAM_") and k != "VOR_SCOPES"}
    env["VOR_BRAIN"] = paths["brain"]
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    env.update(limit.plugin_env(paths["runtime"]))
    return cwd, env, read_tools(allow)


def set_questions(inst: dict, questions: list[Query], runner, *, basis_env=None, log=None) -> list[dict]:
    cwd, env, allowed = environment(inst, basis_env)
    out = []
    for v in questions:
        start = datetime.now()
        prompt = f"[eval · eval · private]\n{v.query}"
        res = runner.execute(cwd=cwd, env=env, prompt=prompt, session=None, allowed=allowed)
        duration = round((datetime.now() - start).total_seconds(), 1)
        row = {"nr": v.nr, "query": v.query, "expected": v.expected, "answer": res.text, "error": res.error,
               "duration": duration, "verdict": None, "consumption": res.meta}
        if log:
            log(row)
        out.append(row)
    return out


def verdict_questions(rows: list[dict], *, entry=input, out=None) -> None:
    out = out or sys.stdout
    for r in rows:
        print(f"\nQuestion {r['nr']}: {r['query']}", file=out)
        print(f"  Expected:  {r['expected']}", file=out)
        print(f"  Answer:    {r['error'] and '(error: ' + r['error'] + ')' or r['answer']}", file=out)
        while True:
            a = entry("  Right? [y/n/s=skip] ").strip().lower()
            if a in ("j", "n", "s", ""):
                break
        r["verdict"] = {"j": True, "n": False}.get(a)


# ---------------------------------------------------------------- saving and comparing


def store(inst: dict, mode: str, rows: list[dict], version: str, *, now: datetime | None = None,
           label: str = "") -> Path:
    now = now or datetime.now().astimezone()
    path = eval_map(inst) / "results" / f"{now:%Y%m%d-%H%M%S}-{mode}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"time": now.isoformat(timespec="seconds"), "version": version, "mode": mode,
                               "label": label, "questions": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    path.chmod(0o600)
    return path


def runs(inst: dict) -> list[dict]:
    out = []
    for path in sorted((eval_map(inst) / "results").glob("*.json")):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        d["file"] = path.name
        out.append(d)
    return out


def score(run: dict) -> str:
    v = run["questions"]
    if run["mode"] == "search":
        along = [r for r in v if not r.get("skipped")]
        b1 = sum(1 for r in along if r["rank"] == 1)
        b5 = sum(1 for r in along if r["rank"] is not None and r["rank"] <= 5)
        return f"best 1: {b1}/{len(along)}, best 5: {b5}/{len(along)}"
    judged = [r for r in v if r["verdict"] is not None]
    good = sum(1 for r in judged if r["verdict"])
    return f"right: {good}/{len(judged)}" + (f" ({len(v) - len(judged)} not judged)" if len(judged) < len(v) else "")


def consumption_total(run: dict) -> dict | None:
    """Average consumption per question of a run, or None if that was not recorded."""
    metas = [r["consumption"] for r in run["questions"] if r.get("consumption")]
    if not metas:
        return None

    def avg(key: str) -> float | None:
        values = [m[key] for m in metas if m.get(key) is not None]
        return round(sum(values) / len(values), 4) if values else None

    return {k: avg(k) for k in ("turns", "output", "cache_read", "cache_made", "entry", "cost")} | {"n": len(metas)}


def consumption_text(run: dict) -> str:
    v = consumption_total(run)
    if not v:
        return ""
    parts = [f"turns {v['turns']:.1f}" if v["turns"] is not None else "",
             f"out {v['output']:.0f} tok" if v["output"] is not None else "",
             f"cost ${v['cost']:.4f}" if v["cost"] is not None else ""]
    return "  per question: " + ", ".join(d for d in parts if d)


def _good(mode: str, r: dict) -> bool | None:
    if mode == "search":
        return None if r.get("skipped") else (r["rank"] is not None and r["rank"] <= 5)
    return r["verdict"]


def difference(old: dict, new: dict) -> list[str]:
    """Per question what changed between two runs of the same mode."""
    previous = {r["nr"]: _good(old["mode"], r) for r in old["questions"]}
    lines = []
    for r in new["questions"]:
        a, b = previous.get(r["nr"]), _good(new["mode"], r)
        if a is None or b is None or a == b:
            continue
        lines.append(f"  question {r['nr']}: {'wrong → right' if b else 'right → wrong'}  ({r['query']})")
    return lines


def outcome(inst: dict, out=None) -> int:
    out = out or sys.stdout
    all_runs = runs(inst)
    if not all_runs:
        print("No runs yet. Start with `vor eval search` or `vor eval run`.", file=out)
        return 0
    for run in all_runs:
        label = f"  [{run['label']}]" if run.get("label") else ""
        print(f"{run['time'][:16]}  {run['mode']:5}  {run['version']:9}  {score(run)}{consumption_text(run)}{label}", file=out)
    for mode in ("search", "run"):
        same = [r for r in all_runs if r["mode"] == mode]
        if len(same) >= 2:
            lines = difference(same[-2], same[-1])
            print(f"\nDifference last two runs ({mode}): " + ("no changes" if not lines else ""), file=out)
            for r in lines:
                print(r, file=out)
    return 0

