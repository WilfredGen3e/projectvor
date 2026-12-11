"""Migration to version 2: from the Dutch to the English data format (ADR 0013).

Converts `vor.yaml`, the brain (notes, folders, config, log), Vör's state directory and the user state
directory, and retires the Dutch systemd units. All Dutch words live in `legacy.py`.

Every step only changes what still has an old name, so running it twice (or on an installation that was
English from the start) changes nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import yaml

from . import legacy
from .note import FIELD_ORDER

DESCRIPTION = "English data format: vor.yaml, brain, state files and unit names (ADR 0013)"


# ---------------------------------------------------------------- helpers

def rename_keys(obj, table: dict[str, str]):
    """Rename dict keys at any depth. Values stay as they are."""
    if isinstance(obj, dict):
        return {table.get(k, k) if isinstance(k, str) else k: rename_keys(v, table) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rename_keys(v, table) for v in obj]
    return obj


def _move(src: Path, dst: Path | None) -> None:
    """Rename a file or directory; with dst None remove it. Never overwrites something that already exists."""
    if not src.exists() and not src.is_symlink():
        return
    if dst is None:
        shutil.rmtree(src) if src.is_dir() else src.unlink()
    elif dst.exists():
        shutil.rmtree(src) if src.is_dir() else src.unlink()   # the new name wins; the old one is leftover
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data, *, indent: int | None = 2) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")


def _convert_json(path: Path, convert) -> None:
    data = _read_json(path)
    if data is not None:
        _write_json(path, convert(data))


def _convert_jsonl(path: Path, convert) -> None:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.dumps(convert(json.loads(line)), ensure_ascii=False))
        except ValueError:
            out.append(line)
    path.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")


# ---------------------------------------------------------------- vor.yaml

def yaml_v2(raw: dict) -> dict:
    new = dict(raw)
    for old, key in legacy.YAML_KEYS.items():
        if old in new and key not in new:
            new[key] = new.pop(old)
    sections = (("workflow", legacy.WORKFLOW_KEYS), ("proactive", legacy.PROACTIVE_KEYS), ("paths", legacy.PATH_KEYS))
    for section, table in sections:
        if isinstance(new.get(section), dict):
            new[section] = rename_keys(new[section], table)
    if isinstance(new.get("budget"), dict):
        new["budget"] = rename_keys(new["budget"], legacy.BUDGET_KEYS)
    if isinstance(new.get("profiles"), dict):
        new["profiles"] = {k: rename_keys(v, legacy.PROFILE_KEYS) for k, v in new["profiles"].items()}
    for key, table in (("tone", legacy.TONES), ("pushback", legacy.PUSHBACK), ("autonomy", legacy.AUTONOMY),
                       ("language", legacy.LANGUAGES)):
        if isinstance(new.get(key), str):
            new[key] = table.get(new[key], new[key])
    return new


# ---------------------------------------------------------------- brain

_FRONT = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)


def _convert_header(header: dict) -> dict:
    out = {}
    for key, value in header.items():
        out[legacy.NOTE_KEYS.get(key, key)] = value
    out["type"] = legacy.TYPES.get(out.get("type"), out.get("type"))
    out["status"] = legacy.STATUSES.get(out.get("status"), out.get("status"))
    if "origin" in out:
        out["origin"] = legacy.ORIGINS.get(out["origin"], out["origin"])
    if isinstance(out.get("sources"), list):
        out["sources"] = [_source(s) for s in out["sources"]]
    if isinstance(out.get("relations"), list):
        out["relations"] = [
            {**rename_keys(r, legacy.RELATION_KEYS), "kind": legacy.RELATION_KINDS.get(
                r.get("soort", r.get("kind")), r.get("soort", r.get("kind")))} if isinstance(r, dict) else r
            for r in out["relations"]]
    if isinstance(out.get("title"), str) and out["title"].startswith("Dagboek "):
        out["title"] = "Journal " + out["title"][len("Dagboek "):]
    return {k: out[k] for k in sorted(out, key=lambda k: FIELD_ORDER.index(k) if k in FIELD_ORDER else 99)}


def _source(value):
    if isinstance(value, str):
        for old, new in legacy.SOURCE_PREFIXES.items():
            if value.startswith(old):
                return new + value[len(old):]
    return value


def _convert_note(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    m = _FRONT.match(text)
    if not m:
        return
    try:
        header = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return
    if not isinstance(header, dict):
        return
    body = m.group(2)
    if body.startswith("# Dagboek "):
        body = "# Journal " + body[len("# Dagboek "):]
    body = body.replace("<!-- bijgewerkt:", "<!-- updated:")
    converted = _convert_header(header)
    if converted == header and body == m.group(2):
        return   # already in the new format
    dump = yaml.safe_dump(converted, allow_unicode=True, sort_keys=False, default_flow_style=None, width=1000)
    path.write_text(f"---\n{dump}---\n{body}", encoding="utf-8")


def _convert_inbox_file(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    m = _FRONT.match(text)
    if not m:
        return
    lines = []
    for line in m.group(1).splitlines():
        key, sep, rest = line.partition(":")
        lines.append(f"{legacy.INBOX_KEYS.get(key, key)}{sep}{rest}")
    if lines == m.group(1).splitlines():
        return
    path.write_text("---\n" + "\n".join(lines) + "\n---\n" + m.group(2), encoding="utf-8")


def _convert_log(record: dict) -> dict:
    out = {legacy.LOG_KEYS.get(k, k): v for k, v in record.items()}
    out["action"] = legacy.LOG_ACTIONS.get(out.get("action"), out.get("action"))
    if "by" in out:
        out["by"] = legacy.LOG_ACTORS.get(out["by"], out["by"])
    return out


def _convert_config(path: Path) -> None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return
    converted = rename_keys(data, legacy.CONFIG_KEYS)
    if converted == data:
        return
    path.write_text(
        "# Settings of the memory. Only the user changes this file.\n"
        "# All numbers are starting values; adjust after the baseline measurement.\n"
        + yaml.safe_dump(converted, allow_unicode=True, sort_keys=False), encoding="utf-8")


def brain_v2(brain: Path) -> None:
    brain = Path(brain)
    for old, new in legacy.DIRS.items():
        _move(brain / old, brain / new)
    profiles = brain / "profiles"
    if profiles.is_dir():
        for p in profiles.iterdir():
            _move(p / "dagboek", p / "journal")
    _move(brain / "inbox" / "verwerkt", brain / "inbox" / "processed")
    for md in list(brain.rglob("*.md")):
        rel = md.relative_to(brain).parts
        if rel[0] in (".git", ".vor") or md.name == "INDEX.md":
            continue
        if rel[0] == "inbox":
            if "processed" not in rel:
                _convert_inbox_file(md)
            continue
        _convert_note(md)
    vor = brain / ".vor"
    if vor.is_dir():
        if (vor / "config.yaml").exists():
            _convert_config(vor / "config.yaml")
        for old, new in legacy.BRAIN_FILES.items():
            _move(vor / old, vor / new if new else None)
        card = vor / "profile-card.md"
        if card.exists() and "<!-- bijgewerkt:" in card.read_text(encoding="utf-8"):
            card.write_text(card.read_text(encoding="utf-8").replace("<!-- bijgewerkt:", "<!-- updated:", 1), encoding="utf-8")
        for f in (vor / "log").glob("*.jsonl"):
            _convert_jsonl(f, _convert_log)
        (vor / "index.db").unlink(missing_ok=True)   # derived; rebuilt from the notes
    gitignore = brain / ".gitignore"
    if gitignore.exists() and "schrijf.lock" in gitignore.read_text(encoding="utf-8"):
        gitignore.write_text(gitignore.read_text(encoding="utf-8").replace("schrijf.lock", "write.lock"), encoding="utf-8")


# ---------------------------------------------------------------- state directory (links, sessions, jobs, skills, evals)

def _convert_links(data: dict) -> dict:
    data = rename_keys(data, legacy.LINK_KEYS)
    for entry in (data.get("links") or {}).values():
        if isinstance(entry, dict) and entry.get("profile") == "ik":
            entry["profile"] = "me"
    for key in ("window", "waiting"):
        if isinstance(data.get(key), dict) and data[key].get("profile") == "ik":
            data[key]["profile"] = "me"
    return data


def _when(value: str) -> str:
    value = re.sub(r"^dagelijks ", "daily ", value)
    m = re.match(r"^wekelijks (ma|di|wo|do|vr|za|zo) ", value)
    return f"weekly {legacy.DAYS[m.group(1)]} " + value[m.end():] if m else value


def _convert_tasks(data: list) -> list:
    out = []
    for task in data:
        task = rename_keys(task, legacy.TASK_KEYS) if isinstance(task, dict) else task
        if isinstance(task, dict) and isinstance(task.get("when"), str):
            task["when"] = _when(task["when"])
        out.append(task)
    return out


def _convert_skill_meta(meta: dict) -> dict:
    meta = rename_keys(meta, legacy.SKILL_META_KEYS)
    if "by" in meta:
        meta["by"] = legacy.LOG_ACTORS.get(meta["by"], meta["by"])
    return meta


def _convert_skill_store(store: Path) -> None:
    for old, new in legacy.SKILL_DIRS.items():
        _move(store / old, store / new)
    for meta_file in store.glob("*/*/vor.json"):
        _convert_json(meta_file, _convert_skill_meta)
    refused = store / "geweigerd.json"
    if refused.exists():
        _convert_json(refused, lambda d: rename_keys(d, legacy.REFUSED_KEYS))
        _move(refused, store / "refused.json")
    if (store / ".git").exists():
        subprocess.run(["git", "-C", str(store), "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", str(store), "-c", "user.name=Vör", "-c", "user.email=vor@localhost", "commit",
                        "-q", "-m", "skill store: English data format", "--allow-empty"], capture_output=True)


def _convert_evals(directory: Path) -> None:
    questions = directory / "vragen.yaml"
    if questions.exists():
        try:
            data = yaml.safe_load(questions.read_text(encoding="utf-8")) or []
        except yaml.YAMLError:
            data = None
        if data is not None:
            questions.write_text(yaml.safe_dump(rename_keys(data, legacy.EVAL_QUESTION_KEYS), allow_unicode=True,
                                                sort_keys=False), encoding="utf-8")
            _move(questions, directory / "questions.yaml")
    results = directory / "resultaten"
    for f in results.glob("*.json") if results.is_dir() else []:
        def convert(data):
            data = rename_keys(data, legacy.EVAL_RESULT_KEYS)
            if isinstance(data, dict):
                data["mode"] = legacy.EVAL_MODES.get(data.get("mode"), data.get("mode"))
            return data
        _convert_json(f, convert)
        for old, new in legacy.EVAL_MODES.items():
            if f.name.endswith(f"-{old}.json"):
                _move(f, f.with_name(f.name[: -len(old) - 6] + f"-{new}.json"))
    _move(results, directory / "results")


def state_v2(state: Path) -> None:
    state = Path(state)
    if not state.is_dir():
        return
    conversions = {
        "koppelingen.json": _convert_links, "sessies.json": lambda d: {
            k: rename_keys(v, legacy.SESSION_KEYS) for k, v in d.items()},
        "jobs.json": _convert_tasks, "limiet.json": lambda d: rename_keys(d, legacy.LIMIT_KEYS),
        "avondvraag.json": lambda d: rename_keys(d, legacy.EVENING_KEYS),
        "waak.json": lambda d: {"reported": {legacy.WATCH_SIGNALS.get(
            k.replace("limiet:", "limit:"), k.replace("limiet:", "limit:")): v
            for k, v in (d.get("gemeld") or d.get("reported") or {}).items()}},
    }
    for name, convert in conversions.items():
        if (state / name).exists():
            _convert_json(state / name, convert)
    budget = state / "leerbudget.jsonl"
    if budget.exists():
        def convert_budget(record):
            record = rename_keys(record, legacy.BUDGET_LOG_KEYS)
            record["kind"] = legacy.BUDGET_KINDS.get(record.get("kind"), record.get("kind"))
            return record
        _convert_jsonl(budget, convert_budget)
    for old, new in legacy.STATE_FILES.items():
        _move(state / old, state / new)
    for f in state.glob("skill-gebruik-*.json"):
        _convert_json(f, lambda d: rename_keys(d, legacy.USAGE_KEYS))
        _move(f, f.with_name(f.name.replace("skill-gebruik-", "skill-usage-", 1)))
    for f in state.glob("meldingen-*"):
        _move(f, f.with_name(f.name.replace("meldingen-", "notifications-", 1)))
    if (state / "skills").is_dir():
        _convert_skill_store(state / "skills")
    for old, new in (("toets", "evals"),):
        if (state / old).is_dir():
            _convert_evals(state / old)
            _move(state / old, state / new)


def user_state_v2(directory: Path) -> None:
    """The per-user state (~/.local/state/vor): update status, previous version, per-question cache."""
    directory = Path(directory)
    if not directory.is_dir():
        return
    status = directory / "update.json"
    if status.exists():
        _convert_json(status, lambda d: rename_keys(d, legacy.UPDATE_STATUS_KEYS))
    cache = directory / "kennis-per-vraag"
    for f in cache.glob("*.beurten") if cache.is_dir() else []:
        _move(f, f.with_suffix(".turns"))
    for old, new in legacy.USER_STATE_FILES.items():
        _move(directory / old, directory / new)


# ---------------------------------------------------------------- the migration

def state_and_brain_v2(brain: Path, state: Path, user_state: Path) -> None:
    brain_v2(brain)
    state_v2(state)
    user_state_v2(user_state)
