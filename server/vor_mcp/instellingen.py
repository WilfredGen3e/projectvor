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

TOON_OPTIES = ["Kort maar warm", "Kort en zakelijk", "Uitgebreid en uitleggend"]
TEGENSPRAAK_OPTIES = ["altijd", "belangrijk", "op_verzoek"]

STANDAARD: dict = {
    "versie": 1,   # van het formaat van vor.yaml en de brain; migraties.py hoogt hem op
    "naam": "",
    "taal": "Nederlands",
    "tijdzone": "Europe/Amsterdam",
    "eenheden": "euro's, metrische eenheden en de Nederlandse datumnotatie",
    "toon": "Kort maar warm",
    "tegenspraak": "altijd",
    "over_gebruiker": "",
    "werkwijze": {
        "stap_voor_stap": True,
        "eerlijk_over_onzekerheid": True,
        "verbanden_leggen": True,
        "avond_formaat": False,
    },
    "kaders": ["gezin", "homelab", "huis_sport_hobby"],
    # F-31: bij elk bericht zoekt een hook het passende geheugen op en geeft dat mee (kort, met vaste grens).
    "kennis_per_vraag": True,
    "onthoud_herinnering": 10,   # elke N beurten een herinnering aan `remember` en `journal` (0 = uit; F-30)
    # Leren zonder voorafgaand akkoord (F-45): "uit", "voorstel" (alles wordt een concept) of "proef" (klasse A zelf als proef).
    "autonomie": "proef",
    # Het verbruik van het abonnement (de mod vor-meter meet het). Gesprekken met de eigenaar worden nooit afgekapt;
    # achtergrondwerk (slaapfase, leren) start niet boven `achtergrond_stopt_bij`. `melden_vanaf`: Telegram-bericht.
    "budget": {
        "melden_vanaf": 80,
        "leren_per_week": 5,
        "achtergrond_stopt_bij": {"zevendaags": 70, "vijfuurs": 80},
    },
    "proactief": {
        "telegram": False,
        "briefing": "07:00",
        "avondvraag": "20:00",
        "stilte": ["21:00", "07:00"],
        "max_berichten_per_dag": 3,
    },
    # Extra profielen naast de eigenaar (`ik`, altijd alle kaders). Elk profiel: naam, kaders, optioneel toon,
    # taal en over. Wie bij welk profiel hoort, staat niet hier maar in de koppelingen (ADR 0007).
    "profielen": {},
    "koppelingen": {"github": False, "home_assistant": False},
    "paden": {
        "brain": "/srv/vor-brain",
        "runtime": "/home/vor/runtime",
        "env": "/etc/vor/vor.env",
        "beheer": "/var/www/vor",
        "profielen": "/home/vor/profielen",  # een werkmap per extra profiel, bewust los van `runtime`
        "staat": "/var/lib/vor",  # tellers en koppelingen (chat → profiel); alleen de gebruiker `vor`
    },
}

_TIJD = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_KADER = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_PROFIEL = re.compile(r"^[a-z][a-z0-9_]{0,29}$")
PROFIEL_SLEUTELS = {"naam", "kaders", "toon", "taal", "over"}


class OngeldigeInstellingen(ValueError):
    """vor.yaml klopt niet. `fouten` bevat één regel per probleem."""

    def __init__(self, fouten: list[str]):
        self.fouten = fouten
        super().__init__("; ".join(fouten))


def standaard_pad() -> Path:
    """$VOR_CONFIG, anders vor.yaml in de root van de repo (staat in .gitignore)."""
    if os.environ.get("VOR_CONFIG"):
        return Path(os.environ["VOR_CONFIG"])
    repo = Path(os.environ["VOR_REPO"]) if os.environ.get("VOR_REPO") else Path(__file__).resolve().parents[2]
    return repo / "vor.yaml"


def _samenvoegen(basis: dict, eigen: dict) -> dict:
    uit = copy.deepcopy(basis)
    for sleutel, waarde in (eigen or {}).items():
        if isinstance(waarde, dict) and isinstance(uit.get(sleutel), dict):
            uit[sleutel] = _samenvoegen(uit[sleutel], waarde)
        else:
            uit[sleutel] = waarde
    return uit


def aanvullen(eigen: dict | None) -> dict:
    """Vul ontbrekende waarden aan met de standaarden."""
    return _samenvoegen(STANDAARD, eigen or {})


def controleer(inst: dict) -> list[str]:
    """Geef een lijst met fouten terug (leeg = in orde)."""
    fouten: list[str] = []
    onbekend = set(inst) - set(STANDAARD)
    if onbekend:
        fouten.append(f"onbekende sleutel(s): {', '.join(sorted(onbekend))}")

    v = inst.get("versie")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        fouten.append("versie: geheel getal vanaf 1 (niet met de hand wijzigen)")
    if not isinstance(inst.get("naam"), str) or not inst["naam"].strip():
        fouten.append("naam: vul in hoe Vör je moet aanspreken")
    for veld in ("taal", "eenheden", "toon", "over_gebruiker"):
        if not isinstance(inst.get(veld), str):
            fouten.append(f"{veld}: moet tekst zijn")
    try:
        ZoneInfo(inst.get("tijdzone") or "")
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        fouten.append("tijdzone: onbekend; gebruik bijv. Europe/Amsterdam (zie `timedatectl list-timezones`)")
    if inst.get("tegenspraak") not in TEGENSPRAAK_OPTIES:
        fouten.append(f"tegenspraak: kies uit {', '.join(TEGENSPRAAK_OPTIES)}")

    werkwijze = inst.get("werkwijze")
    if not isinstance(werkwijze, dict) or not all(isinstance(v, bool) for v in werkwijze.values()):
        fouten.append("werkwijze: elke optie moet true of false zijn")
    elif set(werkwijze) - set(STANDAARD["werkwijze"]):
        fouten.append(f"werkwijze: onbekende optie(s) {', '.join(sorted(set(werkwijze) - set(STANDAARD['werkwijze'])))}")

    kaders = inst.get("kaders")
    if not isinstance(kaders, list) or not kaders:
        fouten.append("kaders: geef minstens één kader op")
    else:
        for k in kaders:
            if not isinstance(k, str) or not _KADER.match(k):
                fouten.append(f"kaders: '{k}' mag alleen kleine letters, cijfers en _ bevatten")
        if len(set(kaders)) != len(kaders):
            fouten.append("kaders: dubbele namen")

    h = inst.get("onthoud_herinnering")
    if not isinstance(h, int) or isinstance(h, bool) or not 0 <= h <= 100:
        fouten.append("onthoud_herinnering: een aantal beurten tussen 0 (uit) en 100")
    if not isinstance(inst.get("kennis_per_vraag"), bool):
        fouten.append("kennis_per_vraag: moet true of false zijn")

    if inst.get("autonomie") not in ("uit", "voorstel", "proef"):
        fouten.append("autonomie: uit, voorstel of proef")

    budget = inst.get("budget")

    def _procent(w) -> bool:
        return isinstance(w, (int, float)) and not isinstance(w, bool) and 1 <= w <= 100

    if not isinstance(budget, dict) or not _procent(budget.get("melden_vanaf")):
        fouten.append("budget.melden_vanaf: een percentage tussen 1 en 100")
    else:
        stop = budget.get("achtergrond_stopt_bij")
        if not isinstance(stop, dict) or set(stop) - {"zevendaags", "vijfuurs"} or not all(_procent(v) for v in stop.values()):
            fouten.append("budget.achtergrond_stopt_bij: zevendaags en/of vijfuurs, elk een percentage tussen 1 en 100")
        if not _procent(budget.get("leren_per_week")):
            fouten.append("budget.leren_per_week: een aantal procentpunten tussen 1 en 100")
        if set(budget) - {"melden_vanaf", "achtergrond_stopt_bij", "leren_per_week"}:
            fouten.append("budget: onbekende sleutel(s)")

    pro = inst.get("proactief") or {}
    if not isinstance(pro.get("telegram"), bool):
        fouten.append("proactief.telegram: moet true of false zijn")
    for sleutel in ("briefing", "avondvraag"):
        if not isinstance(pro.get(sleutel), str) or not _TIJD.match(pro[sleutel]):
            fouten.append(f'proactief.{sleutel}: gebruik UU:MM tussen aanhalingstekens, bijv. "07:00"')
    stilte = pro.get("stilte")
    if (
        not isinstance(stilte, list)
        or len(stilte) != 2
        or not all(isinstance(t, str) and _TIJD.match(t) for t in stilte)
    ):
        fouten.append('proactief.stilte: gebruik ["UU:MM", "UU:MM"] met aanhalingstekens, bijv. ["21:00", "07:00"]')
    m = pro.get("max_berichten_per_dag")
    if not isinstance(m, int) or isinstance(m, bool) or not 0 <= m <= 20:
        fouten.append("proactief.max_berichten_per_dag: geheel getal van 0 t/m 20")

    fouten.extend(controleer_profielen(inst.get("profielen"), inst.get("kaders")))

    for k, v in (inst.get("koppelingen") or {}).items():
        if not isinstance(v, bool):
            fouten.append(f"koppelingen.{k}: moet true of false zijn")

    for k, v in (inst.get("paden") or {}).items():
        if not isinstance(v, str) or not v.startswith("/"):
            fouten.append(f"paden.{k}: moet een absoluut pad zijn")
    return fouten


def controleer_profielen(profielen, kaders) -> list[str]:
    if profielen is None:
        return []
    if not isinstance(profielen, dict):
        return ["profielen: moet een lijst met profielen zijn (naam: {naam, kaders})"]
    fouten = []
    for sleutel, p in profielen.items():
        if not isinstance(sleutel, str) or not _PROFIEL.match(sleutel):
            fouten.append(f"profielen.{sleutel}: gebruik een korte naam met kleine letters, cijfers en _")
            continue
        if sleutel == "ik":
            fouten.append("profielen.ik: `ik` is de eigenaar en bestaat al; kies een andere naam")
            continue
        if not isinstance(p, dict):
            fouten.append(f"profielen.{sleutel}: moet naam en kaders bevatten")
            continue
        if set(p) - PROFIEL_SLEUTELS:
            fouten.append(f"profielen.{sleutel}: onbekende sleutel(s) {', '.join(sorted(set(p) - PROFIEL_SLEUTELS))}")
        if not isinstance(p.get("naam"), str) or not p["naam"].strip():
            fouten.append(f"profielen.{sleutel}.naam: vul in hoe Vör dit profiel aanspreekt")
        pk = p.get("kaders")
        if not isinstance(pk, list) or not pk:
            fouten.append(f"profielen.{sleutel}.kaders: geef minstens één kader op")
        elif isinstance(kaders, list):
            onbekend = [k for k in pk if k not in kaders]
            if onbekend:
                fouten.append(f"profielen.{sleutel}.kaders: onbekend kader {', '.join(map(str, onbekend))}")
        for veld in ("toon", "taal", "over"):
            if veld in p and not isinstance(p[veld], str):
                fouten.append(f"profielen.{sleutel}.{veld}: moet tekst zijn")
    return fouten


def laad(pad: str | Path | None = None) -> dict:
    """Laad vor.yaml, vul aan en controleer. Gooit OngeldigeInstellingen bij fouten."""
    bestand = Path(pad) if pad else standaard_pad()
    if not bestand.exists():
        raise FileNotFoundError(f"{bestand} bestaat niet; maak het met `vor setup`")
    try:
        eigen = yaml.safe_load(bestand.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise OngeldigeInstellingen([f"{bestand} is geen geldige YAML: {e}"]) from e
    if not isinstance(eigen, dict):
        raise OngeldigeInstellingen([f"{bestand} moet sleutels en waarden bevatten"])
    inst = aanvullen(eigen)
    fouten = controleer(inst)
    if fouten:
        raise OngeldigeInstellingen(fouten)
    return inst


def opslaan(inst: dict, pad: str | Path) -> None:
    """Schrijf vor.yaml (alleen geldige instellingen)."""
    fouten = controleer(inst)
    if fouten:
        raise OngeldigeInstellingen(fouten)
    kop = (
        "# vor.yaml — de enige plek waar je Vör instelt (zie vor.yaml.example voor uitleg).\n"
        "# Na wijzigen: `vor apply`.\n\n"
    )
    if inst.get("versie") == 1:      # nog niets gemigreerd: niet opschrijven, dan blijft teruggaan naar ouder mogelijk
        inst = {k: v for k, v in inst.items() if k != "versie"}
    tekst = yaml.safe_dump(inst, allow_unicode=True, sort_keys=False, width=1000)
    Path(pad).write_text(kop + tekst, encoding="utf-8")
