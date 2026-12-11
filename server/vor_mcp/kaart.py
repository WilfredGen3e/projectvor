"""De profielkaart (F-32): een korte, harde samenvatting van de eigenaar en zijn omgeving, altijd in de startcontext.

- `<brain>/.vor/profielkaart.md`, maximaal 1200 tekens, geen geheimen, door code afgedwongen.
- Alleen de eigenaar (geen `VOR_KADERS`) krijgt hem; beperkte profielen nooit.
- De agent `kaartmaker` werkt hem bij, alleen in `vor learn` en alleen als er genoeg nieuwe kennis is (gewone code beslist dat).
- De tekst is gegeven, nooit een opdracht; de sessiehook zet dat erboven.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from . import git_brain, logboek
from .geheugen import lijkt_geheim
from .slot import schrijfslot

MAX_TEKENS = 1200
MIN_TEKENS = 40
MIN_NIEUW = 3          # nieuwe notities sinds de vorige kaart
MIN_EERSTE = 5         # notities voor de eerste kaart


class KaartFout(ValueError):
    pass


def pad(brain) -> Path:
    return Path(brain) / ".vor" / "profielkaart.md"


def lees(brain) -> tuple[str, datetime | None]:
    """(tekst, tijdstip van de laatste versie) of ('', None)."""
    p = pad(brain)
    try:
        regels = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "", None
    tijd = None
    if regels and regels[0].startswith("<!-- bijgewerkt:"):
        try:
            tijd = datetime.fromisoformat(regels[0].split(":", 1)[1].strip(" ->").strip())
        except ValueError:
            tijd = None
        regels = regels[1:]
    return "\n".join(regels).strip(), tijd


def schrijf(brain, tekst: str, *, door: str = "slaapfase", nu: datetime | None = None) -> None:
    tekst = tekst.strip()
    if len(tekst) < MIN_TEKENS:
        raise KaartFout(f"de kaart is te kort (minimaal {MIN_TEKENS} tekens)")
    if len(tekst) > MAX_TEKENS:
        raise KaartFout(f"de kaart is {len(tekst)} tekens; het maximum is {MAX_TEKENS}. Maak hem korter, laat details weg")
    if lijkt_geheim(tekst):
        raise KaartFout("de kaart lijkt een geheim te bevatten; dat hoort er nooit in")
    nu = nu or datetime.now(timezone.utc)
    p = pad(brain)
    p.parent.mkdir(parents=True, exist_ok=True)
    with schrijfslot(Path(brain) / ".vor"):
        p.write_text(f"<!-- bijgewerkt: {nu.isoformat(timespec='seconds')} -->\n{tekst}\n", encoding="utf-8")
        logboek.schrijf(Path(brain), "kaart", door=door, tekens=len(tekst))
        git_brain.commit(Path(brain), f"kaart: bijgewerkt (door {door})")


def wis(brain, *, door: str = "gebruiker") -> bool:
    p = pad(brain)
    with schrijfslot(Path(brain) / ".vor"):
        if not p.exists():
            return False
        p.unlink()
        logboek.schrijf(Path(brain), "kaart-wis", door=door)
        git_brain.commit(Path(brain), f"kaart: gewist (door {door})")
    return True


def nodig(geheugen, nu: datetime | None = None) -> tuple[bool, str]:
    """Is er genoeg nieuwe kennis voor een nieuwe versie? Gewone code, geen tokens."""
    tekst, tijd = lees(geheugen.brain)
    rijen = [r for r in geheugen.index.alle() if r["status"] not in ("archief", "vervangen") and r["type"] != "dagboek"]
    if not tekst:
        return (len(rijen) >= MIN_EERSTE, f"{len(rijen)} notities, nog geen kaart (vanaf {MIN_EERSTE})")
    sinds = (tijd or datetime.min.replace(tzinfo=timezone.utc)).date().isoformat()
    nieuw = [r for r in rijen if (r["aangemaakt"] or "") >= sinds]
    return (len(nieuw) >= MIN_NIEUW, f"{len(nieuw)} nieuwe notities sinds {sinds} (vanaf {MIN_NIEUW})")
