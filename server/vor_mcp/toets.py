"""`vor toets`: het geheugen meten met eigen vragen, vóór en na een wijziging (nulmeting, PRD §13).

- Vragen staan in `<staat>/toets/vragen.yaml` (persoonlijk, dus buiten de repo, en voor het model onleesbaar:
  `/var/lib/vor` staat op deny). Per vraag: `vraag`, `verwacht` (voor jou, het model ziet het nooit) en optioneel
  `notitie` (het ID van de notitie die het antwoord bevat).
- `vor toets zoek` meet alleen het zoeken, in code, zonder model: staat de notitie in de beste 1 / 5?
- `vor toets draai` stelt elke vraag in een verse sessie als eigenaar, met alleen leestools (een toets schrijft
  nooit in het geheugen), en laat jou per vraag goed of fout geven.
- `vor toets uitslag` toont de bewaarde runs en wat er veranderd is ten opzichte van de vorige.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from . import limiet

LEESTOOLS = {"mcp__vor__zoek", "mcp__vor__lees", "mcp__vor__conflicten"}
LEES_BASH = ("Bash(vor zoek", "Bash(vor lees")
VOORBEELD = """# Vragen voor `vor toets`. Dit bestand is persoonlijk en staat buiten de repo.
# vraag:    wat je Vör vraagt, zoals je het in Telegram zou typen
# verwacht: wat een goed antwoord inhoudt (alleen voor jou; het model ziet dit nooit)
# notitie:  (optioneel) ID van de notitie met het antwoord, voor `vor toets zoek`
- vraag: "Hoe drink ik mijn koffie?"
  verwacht: "Met melk, zonder suiker"
  notitie: ""
"""


class ToetsFout(RuntimeError):
    pass


@dataclass
class Vraag:
    nr: int
    vraag: str
    verwacht: str
    notitie: str = ""


def toets_map(inst: dict) -> Path:
    return Path(inst["paden"]["staat"]) / "toets"


def lees_vragen(inst: dict) -> list[Vraag]:
    pad = toets_map(inst) / "vragen.yaml"
    if not pad.exists():
        raise ToetsFout(f"{pad} bestaat niet; maak het met `vor toets nieuw`")
    try:
        data = yaml.safe_load(pad.read_text(encoding="utf-8")) or []
    except yaml.YAMLError as e:
        raise ToetsFout(f"{pad} is geen geldige YAML: {e}") from e
    if not isinstance(data, list):
        raise ToetsFout(f"{pad}: verwacht een lijst met vragen")
    uit = []
    for i, r in enumerate(data, 1):
        if not isinstance(r, dict) or not str(r.get("vraag", "")).strip() or not str(r.get("verwacht", "")).strip():
            raise ToetsFout(f"{pad}: vraag {i} mist `vraag` of `verwacht`")
        uit.append(Vraag(i, str(r["vraag"]).strip(), str(r["verwacht"]).strip(), str(r.get("notitie") or "").strip()))
    return uit


def maak_voorbeeld(inst: dict) -> Path:
    pad = toets_map(inst) / "vragen.yaml"
    if pad.exists():
        raise ToetsFout(f"{pad} bestaat al; ik overschrijf niets")
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(VOORBEELD, encoding="utf-8")
    pad.chmod(0o600)
    return pad


def selecteer(vragen: list[Vraag], nrs: list[int] | None) -> list[Vraag]:
    if not nrs:
        return vragen
    onbekend = [n for n in nrs if n not in {v.nr for v in vragen}]
    if onbekend:
        raise ToetsFout(f"onbekend vraagnummer: {', '.join(map(str, onbekend))}")
    return [v for v in vragen if v.nr in nrs]


# ---------------------------------------------------------------- zoeken (zonder model)


def meet_zoeken(geheugen, vragen: list[Vraag]) -> list[dict]:
    uit = []
    for v in vragen:
        if not v.notitie:
            uit.append({"nr": v.nr, "vraag": v.vraag, "notitie": "", "rang": None, "overgeslagen": True})
            continue
        ids = [t["id"] for t in geheugen.zoek(v.vraag, max_=10)["treffers"]]
        rang = ids.index(v.notitie) + 1 if v.notitie in ids else None
        uit.append({"nr": v.nr, "vraag": v.vraag, "notitie": v.notitie, "rang": rang, "overgeslagen": False})
    return uit


# ---------------------------------------------------------------- het model vragen


def leestools(allow: list[str]) -> list[str]:
    """Alleen lezen: geen onthoud, dagboek, web of bestanden schrijven tijdens een toets."""
    return [t for t in allow if t in LEESTOOLS or t.startswith(LEES_BASH)]


def omgeving(inst: dict, basis_env: dict[str, str] | None = None) -> tuple[Path, dict[str, str], list[str]]:
    """Dezelfde werkmap en omgeving als een eigenaar-bericht via de brug, met alleen leestools."""
    paden = inst["paden"]
    cwd = Path(paden["runtime"])
    settings = cwd / ".claude" / "settings.json"
    try:
        allow = list(json.loads(settings.read_text(encoding="utf-8"))["permissions"]["allow"])
    except (OSError, ValueError, KeyError) as e:
        raise ToetsFout(f"de werkmap is niet klaar ({settings}); draai `vor apply`") from e
    env = {k: v for k, v in (basis_env if basis_env is not None else os.environ).items()
           if not k.startswith("TELEGRAM_") and k != "VOR_KADERS"}
    env["VOR_BRAIN"] = paden["brain"]
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    env.update(limiet.plugin_env(paden["runtime"]))
    return cwd, env, leestools(allow)


def stel_vragen(inst: dict, vragen: list[Vraag], uitvoerder, *, basis_env=None, log=None) -> list[dict]:
    cwd, env, toegestaan = omgeving(inst, basis_env)
    uit = []
    for v in vragen:
        start = datetime.now()
        prompt = f"[toets · toets · privé]\n{v.vraag}"
        res = uitvoerder.uitvoeren(cwd=cwd, env=env, prompt=prompt, sessie=None, toegestaan=toegestaan)
        duur = round((datetime.now() - start).total_seconds(), 1)
        rij = {"nr": v.nr, "vraag": v.vraag, "verwacht": v.verwacht, "antwoord": res.tekst, "fout": res.fout,
               "duur": duur, "oordeel": None, "verbruik": res.meta}
        if log:
            log(rij)
        uit.append(rij)
    return uit


def oordeel_vragen(rijen: list[dict], *, invoer=input, uit=None) -> None:
    uit = uit or sys.stdout
    for r in rijen:
        print(f"\nVraag {r['nr']}: {r['vraag']}", file=uit)
        print(f"  Verwacht:  {r['verwacht']}", file=uit)
        print(f"  Antwoord:  {r['fout'] and '(fout: ' + r['fout'] + ')' or r['antwoord']}", file=uit)
        while True:
            a = invoer("  Goed? [j/n/s=overslaan] ").strip().lower()
            if a in ("j", "n", "s", ""):
                break
        r["oordeel"] = {"j": True, "n": False}.get(a)


# ---------------------------------------------------------------- bewaren en vergelijken


def bewaar(inst: dict, modus: str, rijen: list[dict], versie: str, *, nu: datetime | None = None,
           label: str = "") -> Path:
    nu = nu or datetime.now().astimezone()
    pad = toets_map(inst) / "resultaten" / f"{nu:%Y%m%d-%H%M%S}-{modus}.json"
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(json.dumps({"tijd": nu.isoformat(timespec="seconds"), "versie": versie, "modus": modus,
                               "label": label, "vragen": rijen}, ensure_ascii=False, indent=2), encoding="utf-8")
    pad.chmod(0o600)
    return pad


def runs(inst: dict) -> list[dict]:
    uit = []
    for pad in sorted((toets_map(inst) / "resultaten").glob("*.json")):
        try:
            d = json.loads(pad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        d["bestand"] = pad.name
        uit.append(d)
    return uit


def score(run: dict) -> str:
    v = run["vragen"]
    if run["modus"] == "zoek":
        mee = [r for r in v if not r.get("overgeslagen")]
        b1 = sum(1 for r in mee if r["rang"] == 1)
        b5 = sum(1 for r in mee if r["rang"] is not None and r["rang"] <= 5)
        return f"beste 1: {b1}/{len(mee)}, beste 5: {b5}/{len(mee)}"
    beoordeeld = [r for r in v if r["oordeel"] is not None]
    goed = sum(1 for r in beoordeeld if r["oordeel"])
    return f"goed: {goed}/{len(beoordeeld)}" + (f" ({len(v) - len(beoordeeld)} niet beoordeeld)" if len(beoordeeld) < len(v) else "")


def verbruik_totaal(run: dict) -> dict | None:
    """Gemiddeld verbruik per vraag van een run, of None als dat niet is vastgelegd."""
    metas = [r["verbruik"] for r in run["vragen"] if r.get("verbruik")]
    if not metas:
        return None

    def gem(sleutel: str) -> float | None:
        waarden = [m[sleutel] for m in metas if m.get(sleutel) is not None]
        return round(sum(waarden) / len(waarden), 4) if waarden else None

    return {k: gem(k) for k in ("beurten", "uitvoer", "cache_gelezen", "cache_gemaakt", "invoer", "kosten")} | {"n": len(metas)}


def verbruik_tekst(run: dict) -> str:
    v = verbruik_totaal(run)
    if not v:
        return ""
    delen = [f"beurten {v['beurten']:.1f}" if v["beurten"] is not None else "",
             f"uit {v['uitvoer']:.0f} tok" if v["uitvoer"] is not None else "",
             f"kosten ${v['kosten']:.4f}" if v["kosten"] is not None else ""]
    return "  per vraag: " + ", ".join(d for d in delen if d)


def _goed(modus: str, r: dict) -> bool | None:
    if modus == "zoek":
        return None if r.get("overgeslagen") else (r["rang"] is not None and r["rang"] <= 5)
    return r["oordeel"]


def verschil(oud: dict, nieuw: dict) -> list[str]:
    """Per vraag wat er veranderd is tussen twee runs van dezelfde modus."""
    vorig = {r["nr"]: _goed(oud["modus"], r) for r in oud["vragen"]}
    regels = []
    for r in nieuw["vragen"]:
        a, b = vorig.get(r["nr"]), _goed(nieuw["modus"], r)
        if a is None or b is None or a == b:
            continue
        regels.append(f"  vraag {r['nr']}: {'fout → goed' if b else 'goed → fout'}  ({r['vraag']})")
    return regels


def uitslag(inst: dict, uit=None) -> int:
    uit = uit or sys.stdout
    alle = runs(inst)
    if not alle:
        print("Nog geen runs. Begin met `vor toets zoek` of `vor toets draai`.", file=uit)
        return 0
    for run in alle:
        etiket = f"  [{run['label']}]" if run.get("label") else ""
        print(f"{run['tijd'][:16]}  {run['modus']:5}  {run['versie']:9}  {score(run)}{verbruik_tekst(run)}{etiket}", file=uit)
    for modus in ("zoek", "draai"):
        dezelfde = [r for r in alle if r["modus"] == modus]
        if len(dezelfde) >= 2:
            regels = verschil(dezelfde[-2], dezelfde[-1])
            print(f"\nVerschil laatste twee runs ({modus}): " + ("geen" if not regels else ""), file=uit)
            for r in regels:
                print(r, file=uit)
    return 0

