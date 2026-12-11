"""vor.yaml: de instellingen van de gebruiker. Laden, aanvullen met standaarden en controleren.

Dit is iets anders dan `config.py`, dat de geheugeninstellingen in `<brain>/.vor/config.yaml` leest.
"""

from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

SHOW_OPTIONS = ["Kort maar warm", "Kort en zakelijk", "Uitgebreid en uitleggend"]
PUSHBACK_OPTIONS = ["always", "important", "on_request"]

DEFAULT: dict = {
    "version": 1,   # van het formaat van vor.yaml en de brain; migraties.py hoogt hem op
    "name": "",
    "language": "Nederlands",
    "timezone": "Europe/Amsterdam",
    "units": "euro's, metrische eenheden en de Nederlandse datumnotatie",
    "show": "Kort maar warm",
    "pushback": "always",
    "about_user": "",
    "workflow": {
        "step_by_step": True,
        "honest_about_uncertainty": True,
        "make_connections": True,
        "evening_layout": False,
    },
    "scopes": ["family", "homelab", "home_sport_hobby"],
    # F-31: bij elk bericht zoekt een hook het passende geheugen op en geeft dat mee (kort, met vaste grens).
    "knowledge_per_query": True,
    "remember_reminder": 10,   # elke N beurten een herinnering aan `remember` en `journal` (0 = uit; F-30)
    # Leren zonder voorafgaand akkoord (F-45): "uit", "voorstel" (alles wordt een concept) of "proef" (klasse A zelf als proef).
    "autonomy": "trial",
    # Het verbruik van het abonnement (de mod vor-meter meet het). Gesprekken met de eigenaar worden nooit afgekapt;
    # achtergrondwerk (slaapfase, leren) start niet boven `achtergrond_stopt_bij`. `melden_vanaf`: Telegram-bericht.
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
    # Extra profielen naast de eigenaar (`ik`, altijd alle kaders). Elk profiel: naam, kaders, optioneel toon,
    # taal en over. Wie bij welk profiel hoort, staat niet hier maar in de koppelingen (ADR 0007).
    "profiles": {},
    "links": {"github": False, "home_assistant": False},
    "paths": {
        "brain": "/srv/vor-brain",
        "runtime": "/home/vor/runtime",
        "env": "/etc/vor/vor.env",
        "admin": "/var/www/vor",
        "profiles": "/home/vor/profielen",  # een werkmap per extra profiel, bewust los van `runtime`
        "state": "/var/lib/vor",  # tellers en koppelingen (chat → profiel); alleen de gebruiker `vor`
    },
}

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_SCOPE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_PROFILE = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
PROFILE_KEYS = {"name", "scopes", "show", "language", "about"}


class InvalidSettings(ValueError):
    """vor.yaml klopt niet. `fouten` bevat één regel per probleem."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def default_path() -> Path:
    """$VOR_CONFIG, anders vor.yaml in de root van de repo (staat in .gitignore)."""
    if os.environ.get("VOR_CONFIG"):
        return Path(os.environ["VOR_CONFIG"])
    repo = Path(os.environ["VOR_REPO"]) if os.environ.get("VOR_REPO") else Path(__file__).resolve().parents[2]
    return repo / "vor.yaml"


def _merge(basis: dict, own: dict) -> dict:
    out = copy.deepcopy(basis)
    for key, value in (own or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def supplement(own: dict | None) -> dict:
    """Vul ontbrekende waarden aan met de standaarden."""
    return _merge(DEFAULT, own or {})


def check(inst: dict) -> list[str]:
    """Geef een lijst met fouten terug (leeg = in orde)."""
    errors: list[str] = []
    unknown = set(inst) - set(DEFAULT)
    if unknown:
        errors.append(f"onbekende sleutel(s): {', '.join(sorted(unknown))}")

    v = inst.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        errors.append("versie: geheel getal vanaf 1 (niet met de hand wijzigen)")
    if not isinstance(inst.get("name"), str) or not inst["name"].strip():
        errors.append("naam: vul in hoe Vör je moet aanspreken")
    for field in ("language", "units", "show", "about_user"):
        if not isinstance(inst.get(field), str):
            errors.append(f"{field}: moet tekst zijn")
    try:
        ZoneInfo(inst.get("timezone") or "")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        errors.append("tijdzone: onbekend; gebruik bijv. Europe/Amsterdam (zie `timedatectl list-timezones`)")
    if inst.get("pushback") not in PUSHBACK_OPTIONS:
        errors.append(f"tegenspraak: kies uit {', '.join(PUSHBACK_OPTIONS)}")

    workflow = inst.get("workflow")
    if not isinstance(workflow, dict) or not all(isinstance(v, bool) for v in workflow.values()):
        errors.append("werkwijze: elke optie moet true of false zijn")
    elif set(workflow) - set(DEFAULT["workflow"]):
        errors.append(f"werkwijze: onbekende optie(s) {', '.join(sorted(set(workflow) - set(DEFAULT['workflow'])))}")

    scopes = inst.get("scopes")
    if not isinstance(scopes, list) or not scopes:
        errors.append("kaders: geef minstens één kader op")
    else:
        for k in scopes:
            if not isinstance(k, str) or not _SCOPE.match(k):
                errors.append(f"kaders: '{k}' mag alleen kleine letters, cijfers en _ bevatten")
        if len(set(scopes)) != len(scopes):
            errors.append("kaders: dubbele namen")

    h = inst.get("remember_reminder")
    if not isinstance(h, int) or isinstance(h, bool) or not 0 <= h <= 100:
        errors.append("onthoud_herinnering: een aantal beurten tussen 0 (uit) en 100")
    if not isinstance(inst.get("knowledge_per_query"), bool):
        errors.append("kennis_per_vraag: moet true of false zijn")

    if inst.get("autonomy") not in ("out", "proposal", "trial"):
        errors.append("autonomie: uit, voorstel of proef")

    budget = inst.get("budget")

    def _percent(w) -> bool:
        return isinstance(w, (int, float)) and not isinstance(w, bool) and 1 <= w <= 100

    if not isinstance(budget, dict) or not _percent(budget.get("notify_from")):
        errors.append("budget.melden_vanaf: een percentage tussen 1 en 100")
    else:
        stop = budget.get("background_stops_at")
        if not isinstance(stop, dict) or set(stop) - {"seven_day", "five_hour"} or not all(_percent(v) for v in stop.values()):
            errors.append("budget.achtergrond_stopt_bij: zevendaags en/of vijfuurs, elk een percentage tussen 1 en 100")
        if not _percent(budget.get("learning_per_week")):
            errors.append("budget.leren_per_week: een aantal procentpunten tussen 1 en 100")
        if set(budget) - {"notify_from", "background_stops_at", "learning_per_week"}:
            errors.append("budget: onbekende sleutel(s)")

    pro = inst.get("proactive") or {}
    if not isinstance(pro.get("telegram"), bool):
        errors.append("proactief.telegram: moet true of false zijn")
    for key in ("briefing", "evening_question"):
        if not isinstance(pro.get(key), str) or not _TIME.match(pro[key]):
            errors.append(f'proactief.{key}: gebruik UU:MM tussen aanhalingstekens, bijv. "07:00"')
    quiet_hours = pro.get("quiet_hours")
    if (
        not isinstance(quiet_hours, list)
        or len(quiet_hours) != 2
        or not all(isinstance(t, str) and _TIME.match(t) for t in quiet_hours)
    ):
        errors.append('proactief.stilte: gebruik ["UU:MM", "UU:MM"] met aanhalingstekens, bijv. ["21:00", "07:00"]')
    m = pro.get("max_messages_per_day")
    if not isinstance(m, int) or isinstance(m, bool) or not 0 <= m <= 20:
        errors.append("proactief.max_berichten_per_dag: geheel getal van 0 t/m 20")

    errors.extend(check_profiles(inst.get("profiles"), inst.get("scopes")))

    for k, v in (inst.get("links") or {}).items():
        if not isinstance(v, bool):
            errors.append(f"koppelingen.{k}: moet true of false zijn")

    for k, v in (inst.get("paths") or {}).items():
        if not isinstance(v, str) or not v.startswith("/"):
            errors.append(f"paden.{k}: moet een absoluut pad zijn")
    return errors


def check_profiles(profiles, scopes) -> list[str]:
    if profiles is None:
        return []
    if not isinstance(profiles, dict):
        return ["profielen: moet een lijst met profielen zijn (naam: {naam, kaders})"]
    errors = []
    for key, p in profiles.items():
        if not isinstance(key, str) or not _PROFILE.match(key):
            errors.append(f"profielen.{key}: gebruik een korte naam met kleine letters, cijfers en _")
            continue
        if key == "me":
            errors.append("profielen.ik: `ik` is de eigenaar en bestaat al; kies een andere naam")
            continue
        if not isinstance(p, dict):
            errors.append(f"profielen.{key}: moet naam en kaders bevatten")
            continue
        if set(p) - PROFILE_KEYS:
            errors.append(f"profielen.{key}: onbekende sleutel(s) {', '.join(sorted(set(p) - PROFILE_KEYS))}")
        if not isinstance(p.get("name"), str) or not p["name"].strip():
            errors.append(f"profielen.{key}.naam: vul in hoe Vör dit profiel aanspreekt")
        pk = p.get("scopes")
        if not isinstance(pk, list) or not pk:
            errors.append(f"profielen.{key}.kaders: geef minstens één kader op")
        elif isinstance(scopes, list):
            unknown = [k for k in pk if k not in scopes]
            if unknown:
                errors.append(f"profielen.{key}.kaders: onbekend kader {', '.join(map(str, unknown))}")
        for field in ("show", "language", "about"):
            if field in p and not isinstance(p[field], str):
                errors.append(f"profielen.{key}.{field}: moet tekst zijn")
    return errors


def load(path: str | Path | None = None) -> dict:
    """Laad vor.yaml, vul aan en controleer. Gooit OngeldigeInstellingen bij fouten."""
    file = Path(path) if path else default_path()
    if not file.exists():
        raise FileNotFoundError(f"{file} bestaat niet; maak het met `vor setup`")
    try:
        own = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise InvalidSettings([f"{file} is geen geldige YAML: {e}"]) from e
    if not isinstance(own, dict):
        raise InvalidSettings([f"{file} moet sleutels en waarden bevatten"])
    inst = supplement(own)
    errors = check(inst)
    if errors:
        raise InvalidSettings(errors)
    return inst


def save(inst: dict, path: str | Path) -> None:
    """Schrijf vor.yaml (alleen geldige instellingen)."""
    errors = check(inst)
    if errors:
        raise InvalidSettings(errors)
    header = (
        "# vor.yaml — de enige plek waar je Vör instelt (zie vor.yaml.example voor uitleg).\n"
        "# Na wijzigen: `vor apply`.\n\n"
    )
    if inst.get("version") == 1:      # nog niets gemigreerd: niet opschrijven, dan blijft teruggaan naar ouder mogelijk
        inst = {k: v for k, v in inst.items() if k != "version"}
    text = yaml.safe_dump(inst, allow_unicode=True, sort_keys=False, width=1000)
    Path(path).write_text(header + text, encoding="utf-8")
