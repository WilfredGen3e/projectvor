"""vor-mcp: de geheugenserver van Vör (MCP over stdio).

De tools hebben Engelse namen (`remember`, `search`, `read`, ...); de functies hieronder houden hun Nederlandse naam.
Fase 1: remember, search, read, confirm, relate, conflicts, resolve_conflict en journal werken.
Fase 3: search_conversations, search_skills en schedule_task (herinneringen) werken.
"""

from __future__ import annotations

import functools
import os

from mcp.server.mcpserver import MCPServer

from . import __version__
from .geheugen import Geheugen, GeheugenFout
from .notitie import NotitieFout

mcp = MCPServer("vor")

TOOLS = [
    "remember", "inbox", "search", "read", "confirm", "relate", "conflicts", "resolve_conflict", "forget",
    "journal", "search_conversations", "search_skills", "schedule_task",
]


_geheugen: Geheugen | None = None


def kaders_uit_omgeving() -> list[str] | None:
    """VOR_KADERS="gezin,homelab" beperkt deze sessie tot die kaders (ADR 0007). Niet gezet: alles. Wel gezet maar
    leeg: niets (een foute instelling mag nooit meer toegang geven)."""
    waarde = os.environ.get("VOR_KADERS")
    return None if waarde is None else [k.strip() for k in waarde.split(",") if k.strip()]


def geheugen() -> Geheugen:
    global _geheugen
    if _geheugen is None:
        _geheugen = Geheugen(os.environ.get("VOR_BRAIN"), kaders=kaders_uit_omgeving(),
                             profiel=os.environ.get("VOR_PROFIEL"))
    return _geheugen


def _veilig(fn):
    """Fouten worden een antwoord dat Claude kan uitleggen, geen crash van de server."""

    @functools.wraps(fn)
    def omhulsel(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (GeheugenFout, NotitieFout) as e:
            return {"status": "fout", "fout": str(e)}

    return omhulsel


def _niet_klaar(tool: str, fase: int) -> dict:
    return {"status": "niet_geimplementeerd", "tool": tool, "fase": fase, "versie": __version__}


@mcp.tool(name="remember")
@_veilig
def onthoud(tekst: str, kader: str, type: str = "kennis", herkomst: str = "gebruiker_terloops",
            titel: str | None = None, onderwerpen: list[str] | None = None, synoniemen: list[str] | None = None,
            bron: str | None = None, oordeel: str | None = None, doel: str | None = None,
            volgt_uit: list[str] | None = None) -> dict:
    """Leg één feit, voorkeur, beslissing, les, inzicht, persoon of project vast.

    Eén feit per aanroep. kader: een van de kaders uit je werkregels. type: kennis, voorkeur, inzicht,
    beslissing, les, persoon of project. herkomst: gebruiker_expliciet ("onthoud dit"), gebruiker_terloops
    (tussendoor genoemd), extern (bron van buiten), afgeleid (je eigen conclusie). bron: waar het vandaan komt
    (URL, document of S-ID); laat leeg bij iets wat de gebruiker zegt. Een inzicht (je eigen conclusie,
    herkomst afgeleid) vraagt volgt_uit = de ID's waaruit het volgt.

    Lijkt het op iets wat al bestaat, dan krijg je status "controleer" met kandidaten. Roep dan opnieuw aan
    met oordeel = nieuw | zelfde | aanvulling | tegenspraak en doel = het ID van de kandidaat (niet bij nieuw).
    Bij status "conflict": leg beide versies aan de gebruiker voor.
    """
    return geheugen().onthoud(tekst, titel=titel, type_=type, herkomst=herkomst, kader=kader,
                              onderwerpen=onderwerpen, synoniemen=synoniemen, bron=bron, oordeel=oordeel, doel=doel,
                              volgt_uit=volgt_uit)


@mcp.tool(name="inbox")
@_veilig
def inbox(tekst: str) -> dict:
    """Zet een los idee of bericht in de inbox, zonder te ordenen. De slaapfase verwerkt het 's nachts.

    Gebruik dit voor snelle invallen ("idee: ...", "niet vergeten: ...") als uitzoeken nu niet nodig is.
    Duidelijke feiten leg je liever direct vast met remember.
    """
    from .onderhoud import inbox_schrijf

    return inbox_schrijf(geheugen(), tekst)


@mcp.tool(name="search")
@_veilig
def zoek(vraag: str, kader: str | None = None, min_zekerheid: float = 0.0, max: int = 10,
         ook_archief: bool = False) -> dict:
    """Zoek in het geheugen op trefwoorden (minstens 3 letters per woord werkt het best).

    Geeft per treffer ID, titel, type, eerste zin en de huidige (effectieve) zekerheid. Lees daarna alleen wat
    je echt nodig hebt met read. Noem de zekerheid als je iets met minder dan 0,6 aan de gebruiker vertelt.
    """
    return geheugen().zoek(vraag, kader=kader, min_zekerheid=min_zekerheid, max_=max, ook_archief=ook_archief)


@mcp.tool(name="read")
@_veilig
def lees(id: str) -> dict:
    """Lees één volledige notitie, met zekerheid, herkomst en de titels van gekoppelde notities."""
    return geheugen().lees(id)


@mcp.tool(name="confirm")
@_veilig
def bevestig(id: str, bron: str | None = None, expliciet: bool = False) -> dict:
    """Versterk een bestaande notitie.

    Met een nieuwe, onafhankelijke bron (URL, document, S-ID) stijgt de zekerheid; dezelfde bron telt één
    keer. expliciet=true als de gebruiker zelf zegt dat het klopt (zekerheid wordt minstens 0,95).
    """
    return geheugen().bevestig(id, bron, expliciet=expliciet)


@mcp.tool(name="relate")
@_veilig
def relateer(van: str, soort: str, naar: str) -> dict:
    """Leg een relatie tussen twee notities.

    soort: hoort_bij, over, ondersteunt, weerspreekt, volgt_uit, vult_aan, vervangt,
    besloten_op_basis_van of bron. Eén richting is genoeg; de omgekeerde wordt berekend.
    weerspreekt zet beide notities op conflict.
    """
    return geheugen().relateer(van, soort, naar)


@mcp.tool(name="conflicts")
@_veilig
def conflicten() -> dict:
    """Toon open tegenspraak als paren (nieuw tegenover oud). Leg ze voor; beslis nooit zelf."""
    return geheugen().conflicten()


@mcp.tool(name="resolve_conflict")
@_veilig
def los_conflict(winnaar: str, verliezer: str, tekst: str | None = None) -> dict:
    """Voer de keuze van de gebruiker uit bij een conflict. Alleen aanroepen nadat de gebruiker heeft gekozen.

    De winnaar wordt bevestigd (zekerheid minstens 0,95), de verliezer gaat naar het archief als vervangen.
    Bevestigen telt voor de hele winnende notitie. Noemde de gebruiker maar een deel, of iets anders? Vraag
    door met een open vraag, of geef `tekst` mee met alleen wat hij zelf zei (zonder aanvullingen van jou).
    """
    return geheugen().los_conflict(winnaar, verliezer, tekst)


@mcp.tool(name="forget")
@_veilig
def vergeet(ids: list[str], reden: str) -> dict:
    """Zet notities in het archief omdat de gebruiker dat zelf zegt (bijvoorbeeld "dat was testinhoud, mag weg").

    Alleen aanroepen nadat de gebruiker dit heeft gezegd; `reden` is wat hij zei. Niets wordt gewist: de
    notities blijven in git en komen terug bij een nieuwe bevestiging. Noemt de uitkomst `verwijzen_nog_naar`,
    leg die notities dan aan de gebruiker voor in een open vraag; verwijder ze niet op eigen gezag.
    """
    return geheugen().vergeet(ids, reden)


@mcp.tool(name="journal")
@_veilig
def dagboek(actie: str = "lees", tekst: str | None = None, datum: str | None = None) -> dict:
    """Lees (actie=lees) of vul aan (actie=schrijf) het dagboek van vandaag of van datum (JJJJ-MM-DD).

    Schrijf korte regels over wat er die dag besproken, geleerd of besloten is, met [[ID]] naar notities.
    """
    return geheugen().dagboek(actie, tekst, datum)


@mcp.tool(name="search_conversations")
def zoek_gesprek(vraag: str, max: int = 5) -> dict:
    """Zoek in eerdere gesprekken met Vör (woorden uit de vraag). Geeft fragmenten met sessie en tijdstip."""
    from . import gesprekken

    return gesprekken.zoek(vraag, max_=max)


@mcp.tool(name="search_skills")
def zoek_skill(vraag: str, max: int = 5) -> dict:
    """Zoek in de skillbibliotheek (ook skills die niet geladen zijn). Geeft naam, beschrijving en soort; geen volledige tekst."""
    from . import instellingen, skills

    if kaders_uit_omgeving() is not None:      # een beperkt profiel ziet de skills van de eigenaar niet
        return {"status": "ok", "skills": []}
    inst = instellingen.laad(instellingen.standaard_pad())
    return skills.zoek(inst, vraag, max_=max)


@mcp.tool(name="schedule_task")
def plan_taak(actie: str, wanneer: str | None = None, opdracht: str | None = None, nummer: int | None = None) -> dict:
    """Herinneringen voor de eigenaar. actie: 'maak', 'toon' of 'stop'.

    maak: `opdracht` is de tekst die de eigenaar dan krijgt; `wanneer` is 'JJJJ-MM-DD UU:MM', 'dagelijks UU:MM' of
    'wekelijks ma UU:MM' (zijn tijdzone). Alleen maken als de eigenaar erom vraagt, en noem daarna het moment terug.
    stop: geef `nummer` uit toon.
    """
    from . import instellingen, taken

    if kaders_uit_omgeving() is not None:
        return {"status": "fout", "fout": "herinneringen kan alleen de eigenaar plannen"}
    try:
        inst = instellingen.laad(instellingen.standaard_pad())
        if actie == "maak":
            return {"status": "ok", "taak": taken.maak(inst, opdracht or "", wanneer or "")}
        if actie == "toon":
            return {"status": "ok", "taken": taken.toon(inst)}
        if actie == "stop" and nummer is not None:
            return {"status": "ok", "gestopt": taken.stop(inst, nummer)}
        return {"status": "fout", "fout": "actie: maak, toon of stop (met nummer)"}
    except taken.TaakFout as e:
        return {"status": "fout", "fout": str(e)}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
