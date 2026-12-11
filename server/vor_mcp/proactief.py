"""Ochtendbriefing (F-12) en avondvraag (F-10): gewone code, geen tokens, via Telegram.

- `vor briefing`: één korte melding met wat aandacht vraagt (conflicten, inbox, skills op proef, limieten, storingen).
  Staat er niets, dan komt er niets: geen bericht om het bericht.
- `vor evening-question`: één vraag aan de eigenaar. Het antwoord komt via de brug; die geeft het model de vraag als context
  mee (binnen 4 uur), zodat het antwoord in het dagboek belandt. Het model hoeft niets te raden.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import limiet, skills, waak

AVONDVRAAG = "Goedenavond. Wat is er vandaag gebeurd dat ik moet onthouden? Een paar woorden is genoeg."
CONTEXT_GELDIG = timedelta(hours=4)


def _pad(staat) -> Path:
    return Path(staat) / "avondvraag.json"


def briefing_regels(inst: dict, geheugen, nu: datetime | None = None) -> list[str]:
    nu = nu or datetime.now(timezone.utc)
    staat = inst["paden"]["staat"]
    regels = []
    n = geheugen.conflicten(alle=True)["aantal"]
    if n:
        regels.append(f"{n} {'conflict wacht' if n == 1 else 'conflicten wachten'} op jouw oordeel (zeg: 'toon de conflicten').")
    from . import onderhoud

    inbox = len(onderhoud.inbox_lijst(geheugen))
    if inbox:
        regels.append(f"{inbox} {'bericht' if inbox == 1 else 'berichten'} in de inbox, de archivaris verwerkt ze vannacht.")
    proef = [s["naam"] for s in skills.lijst(inst) if s.get("proef_tot") and not s.get("behouden")]
    if proef:
        regels.append(f"Skills op proef: {', '.join(proef)}.")
    concepten = [s["naam"] for s in skills.lijst(inst, "concepten")]
    if concepten:
        regels.append(f"Concept-skills die op jouw oordeel wachten: {', '.join(concepten)}.")
    meting = limiet.lees(staat)
    if meting and not limiet.is_oud(meting, nu):
        hoog = limiet.hoogste(meting)
        if hoog >= 50:
            regels.append(f"Je abonnement: {limiet.samenvatting(meting)}.")
    return regels


def briefing(inst: dict, geheugen, *, stuur=waak.stuur_telegram, nu: datetime | None = None, uit=print) -> bool:
    regels = briefing_regels(inst, geheugen, nu)
    if not regels:
        uit("briefing: niets te melden")
        return False
    tekst = "Goedemorgen. " + " ".join(regels)
    ok = stuur(tekst, False)
    uit("briefing verstuurd" if ok else "briefing niet verstuurd (stilte of daglimiet)")
    return ok


def avondvraag(inst: dict, *, stuur=waak.stuur_telegram, nu: datetime | None = None, uit=print) -> bool:
    nu = nu or datetime.now(timezone.utc)
    if not stuur(AVONDVRAAG, False):
        uit("avondvraag niet verstuurd (stilte of daglimiet)")
        return False
    staat = Path(inst["paden"]["staat"])
    staat.mkdir(parents=True, exist_ok=True)
    _pad(staat).write_text(json.dumps({"tijd": nu.isoformat(timespec="seconds"), "tekst": AVONDVRAAG}), encoding="utf-8")
    uit("avondvraag verstuurd")
    return True


def context_voor_antwoord(staat, nu: datetime | None = None) -> str:
    """Eenmalig: de openstaande avondvraag als regel voor het model, of ''. Het bestand wordt dan opgeruimd."""
    nu = nu or datetime.now(timezone.utc)
    pad = _pad(staat)
    try:
        d = json.loads(pad.read_text(encoding="utf-8"))
        tijd = datetime.fromisoformat(d["tijd"])
    except (OSError, ValueError, KeyError):
        return ""
    pad.unlink(missing_ok=True)
    if nu - tijd > CONTEXT_GELDIG:
        return ""
    return (f"[Context: je stelde de eigenaar om {tijd.astimezone():%H:%M} deze avondvraag: \"{d['tekst']}\". "
            "Het bericht hieronder is waarschijnlijk het antwoord: leg het vast met `remember` waar het een feit is en met `journal`.]\n")
