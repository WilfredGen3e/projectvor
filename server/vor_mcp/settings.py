"""vor.yaml: the user's settings. Load, complete with defaults and validate.

This is something different from `config.py`, which reads the memory settings in `<brain>/.vor/config.yaml`.
"""

from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

TONE_OPTIONS = ["Short but warm", "Short and businesslike", "Extensive and explanatory"]
PUSHBACK_OPTIONS = ["always", "important", "on_request"]

DEFAULT: dict = {
    "version": 1,   # of the format of vor.yaml and the brain; migrations.py raises it
    "name": "",
    "language": "English",
    "timezone": "Europe/Amsterdam",
    "units": "euros, metric units and ISO date notation",
    "tone": "Short but warm",
    "pushback": "always",
    "about_user": "",
    "workflow": {
        "step_by_step": True,
        "honest_about_uncertainty": True,
        "make_connections": True,
        "evening_layout": False,
    },
    "scopes": ["family", "homelab", "home_sport_hobby"],
    # F-31: with every message a hook looks up the fitting memory and passes it along (short, with a fixed limit).
    "knowledge_per_query": True,
    "remember_reminder": 10,   # every N turns a reminder to `remember` and `journal` (0 = off; F-30)
    # Learning without prior approval (F-45): "off", "proposal" (everything becomes a draft) or "trial" (tier A on trial by itself).
    "autonomy": "trial",
    # Subscription consumption (the vor-meter mod measures it). Conversations with the owner are never cut off;
    # background work (sleep phase, learning) does not start above `background_stops_at`. `notify_from`: Telegram message.
    "budget": {
        "notify_from": 80,
        "learning_per_week": 5,
        "background_stops_at": {"seven_day": 70, "five_hour": 80},
    },
    "proactive": {
        "telegram": False,
        "briefing": "07:00",
        "evening_question": "20:00",
        "quiet_hours": ["21:00", "07:00"],
        "max_messages_per_day": 3,
    },
    # Extra profiles besides the owner (`me`, always all scopes). Each profile: name, scopes, optionally tone,
    # language and about. Who belongs to which profile is not here but in the links (ADR 0007).
    "profiles": {},
    "links": {"github": False, "home_assistant": False},
    "paths": {
        "brain": "/srv/vor-brain",
        "runtime": "/home/vor/runtime",
        "env": "/etc/vor/vor.env",
        "admin": "/var/www/vor",
        "profiles": "/home/vor/profiles",  # a workdir per extra profile, deliberately separate from `runtime`
        "state": "/var/lib/vor",  # counters and links (chat → profile); only the user `vor`
    },
}

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_SCOPE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_PROFILE = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
PROFILE_KEYS = {"name", "scopes", "tone", "language", "about"}


class InvalidSettings(ValueError):
    """vor.yaml is not right. `errors` holds one line per problem."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def default_path() -> Path:
    """$VOR_CONFIG, otherwise vor.yaml in the root of the repo (it is in .gitignore)."""
    if os.environ.get("VOR_CONFIG"):
        return Path(os.environ["VOR_CONFIG"])
    repo = Path(os.environ["VOR_REPO"]) if os.environ.get("VOR_REPO") else Path(__file__).resolve().parents[2]
    return repo / "vor.yaml"


def _merge(base: dict, own: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (own or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def supplement(own: dict | None) -> dict:
    """Fill in missing values with the defaults."""
    return _merge(DEFAULT, own or {})


def check(inst: dict) -> list[str]:
    """Return a list of errors (empty = fine)."""
    errors: list[str] = []
    unknown = set(inst) - set(DEFAULT)
    if unknown:
        errors.append(f"unknown key(s): {', '.join(sorted(unknown))}")

    v = inst.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        errors.append("version: integer from 1 (do not change by hand)")
    if not isinstance(inst.get("name"), str) or not inst["name"].strip():
        errors.append("name: fill in how Vör should address you")
    for field in ("language", "units", "tone", "about_user"):
        if not isinstance(inst.get(field), str):
            errors.append(f"{field}: must be text")
    try:
        ZoneInfo(inst.get("timezone") or "")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        errors.append("timezone: unknown; use e.g. Europe/Amsterdam (see `timedatectl list-timezones`)")
    if inst.get("pushback") not in PUSHBACK_OPTIONS:
        errors.append(f"pushback: choose from {', '.join(PUSHBACK_OPTIONS)}")

    workflow = inst.get("workflow")
    if not isinstance(workflow, dict) or not all(isinstance(v, bool) for v in workflow.values()):
        errors.append("workflow: every option must be true or false")
    elif set(workflow) - set(DEFAULT["workflow"]):
        errors.append(f"workflow: unknown option(s) {', '.join(sorted(set(workflow) - set(DEFAULT['workflow'])))}")

    scopes = inst.get("scopes")
    if not isinstance(scopes, list) or not scopes:
        errors.append("scopes: give at least one scope")
    else:
        for k in scopes:
            if not isinstance(k, str) or not _SCOPE.match(k):
                errors.append(f"scopes: '{k}' may only contain lowercase letters, digits and _")
        if len(set(scopes)) != len(scopes):
            errors.append("scopes: duplicate names")

    h = inst.get("remember_reminder")
    if not isinstance(h, int) or isinstance(h, bool) or not 0 <= h <= 100:
        errors.append("remember_reminder: a number of turns between 0 (off) and 100")
    if not isinstance(inst.get("knowledge_per_query"), bool):
        errors.append("knowledge_per_query: must be true or false")

    if inst.get("autonomy") not in ("off", "proposal", "trial"):
        errors.append("autonomy: off, proposal or trial")

    budget = inst.get("budget")

    def _percent(w) -> bool:
        return isinstance(w, (int, float)) and not isinstance(w, bool) and 1 <= w <= 100

    if not isinstance(budget, dict) or not _percent(budget.get("notify_from")):
        errors.append("budget.notify_from: a percentage between 1 and 100")
    else:
        stop = budget.get("background_stops_at")
        if not isinstance(stop, dict) or set(stop) - {"seven_day", "five_hour"} or not all(_percent(v) for v in stop.values()):
            errors.append("budget.background_stops_at: seven_day and/or five_hour, each a percentage between 1 and 100")
        if not _percent(budget.get("learning_per_week")):
            errors.append("budget.learning_per_week: a number of percentage points between 1 and 100")
        if set(budget) - {"notify_from", "background_stops_at", "learning_per_week"}:
            errors.append("budget: unknown key(s)")

    pro = inst.get("proactive") or {}
    if not isinstance(pro.get("telegram"), bool):
        errors.append("proactive.telegram: must be true or false")
    for key in ("briefing", "evening_question"):
        if not isinstance(pro.get(key), str) or not _TIME.match(pro[key]):
            errors.append(f'proactive.{key}: use HH:MM in quotes, e.g. "07:00"')
    quiet_hours = pro.get("quiet_hours")
    if (
        not isinstance(quiet_hours, list)
        or len(quiet_hours) != 2
        or not all(isinstance(t, str) and _TIME.match(t) for t in quiet_hours)
    ):
        errors.append('proactive.quiet_hours: use ["HH:MM", "HH:MM"] in quotes, e.g. ["21:00", "07:00"]')
    m = pro.get("max_messages_per_day")
    if not isinstance(m, int) or isinstance(m, bool) or not 0 <= m <= 20:
        errors.append("proactive.max_messages_per_day: integer from 0 to 20")

    errors.extend(check_profiles(inst.get("profiles"), inst.get("scopes")))

    for k, v in (inst.get("links") or {}).items():
        if not isinstance(v, bool):
            errors.append(f"links.{k}: must be true or false")

    for k, v in (inst.get("paths") or {}).items():
        if not isinstance(v, str) or not v.startswith("/"):
            errors.append(f"paths.{k}: must be an absolute path")
    return errors


def check_profiles(profiles, scopes) -> list[str]:
    if profiles is None:
        return []
    if not isinstance(profiles, dict):
        return ["profiles: must be a mapping of profiles (key: {name, scopes})"]
    errors = []
    for key, p in profiles.items():
        if not isinstance(key, str) or not _PROFILE.match(key):
            errors.append(f"profiles.{key}: use a short name with lowercase letters, digits and _")
            continue
        if key == "me":
            errors.append("profiles.me: `me` is the owner and already exists; choose another name")
            continue
        if not isinstance(p, dict):
            errors.append(f"profiles.{key}: must contain name and scopes")
            continue
        if set(p) - PROFILE_KEYS:
            errors.append(f"profiles.{key}: unknown key(s) {', '.join(sorted(set(p) - PROFILE_KEYS))}")
        if not isinstance(p.get("name"), str) or not p["name"].strip():
            errors.append(f"profiles.{key}.name: fill in how Vör addresses this profile")
        pk = p.get("scopes")
        if not isinstance(pk, list) or not pk:
            errors.append(f"profiles.{key}.scopes: give at least one scope")
        elif isinstance(scopes, list):
            unknown = [k for k in pk if k not in scopes]
            if unknown:
                errors.append(f"profiles.{key}.scopes: unknown scope {', '.join(map(str, unknown))}")
        for field in ("tone", "language", "about"):
            if field in p and not isinstance(p[field], str):
                errors.append(f"profiles.{key}.{field}: must be text")
    return errors


def load(path: str | Path | None = None) -> dict:
    """Load vor.yaml, complete and validate. Raises InvalidSettings on errors."""
    file = Path(path) if path else default_path()
    if not file.exists():
        raise FileNotFoundError(f"{file} does not exist; create it with `vor setup`")
    try:
        own = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise InvalidSettings([f"{file} is not valid YAML: {e}"]) from e
    if not isinstance(own, dict):
        raise InvalidSettings([f"{file} must contain keys and values"])
    inst = supplement(own)
    errors = check(inst)
    if errors:
        raise InvalidSettings(errors)
    return inst


def save(inst: dict, path: str | Path) -> None:
    """Write vor.yaml (only valid settings)."""
    errors = check(inst)
    if errors:
        raise InvalidSettings(errors)
    header = (
        "# vor.yaml — the only place where you configure Vör (see vor.yaml.example for explanation).\n"
        "# After changing: `vor apply`.\n\n"
    )
    if inst.get("version") == 1:      # nothing migrated yet: do not write it, so going back to older stays possible
        inst = {k: v for k, v in inst.items() if k != "version"}
    text = yaml.safe_dump(inst, allow_unicode=True, sort_keys=False, width=1000)
    Path(path).write_text(header + text, encoding="utf-8")
