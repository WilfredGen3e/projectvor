"""vor-mcp: de geheugenserver van Vör.

Fase 0: alle negen tools zijn gedefinieerd met hun uiteindelijke handtekening, maar geven nog
"niet geïmplementeerd" terug. Fase 1 vult onthoud, zoek, lees, bevestig, relateer en conflicten in;
fase 2 dagboek; fase 3 zoek_gesprek en plan_taak.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import __version__

mcp = MCPServer("vor")

TOOLS = [
    "onthoud", "zoek", "lees", "bevestig", "relateer", "conflicten",
    "dagboek", "zoek_gesprek", "plan_taak",
]


def _niet_klaar(tool: str, fase: int) -> dict:
    return {"status": "niet_geimplementeerd", "tool": tool, "fase": fase, "versie": __version__}


@mcp.tool()
def onthoud(tekst: str, type: str = "kennis", herkomst: str = "gebruiker_terloops",
            bron: str | None = None, kader: str | None = None) -> dict:
    """Leg nieuwe kennis vast. De server bepaalt of het nieuw, hetzelfde, een aanvulling of
    tegenspraak is, kent het ID en de startzekerheid toe, logt en commit."""
    return _niet_klaar("onthoud", 1)


@mcp.tool()
def zoek(vraag: str, kader: str | None = None, min_zekerheid: float = 0.0, max: int = 10) -> dict:
    """Zoek in het geheugen. Geeft alleen ID, titel, effectieve zekerheid en eerste zin terug."""
    return _niet_klaar("zoek", 1)


@mcp.tool()
def lees(id: str) -> dict:
    """Lees één volledige notitie plus de titels van direct gekoppelde notities."""
    return _niet_klaar("lees", 1)


@mcp.tool()
def bevestig(id: str, bron: str, expliciet: bool = False) -> dict:
    """Versterk een bestaande notitie met een onafhankelijke bron."""
    return _niet_klaar("bevestig", 1)


@mcp.tool()
def relateer(van: str, soort: str, naar: str) -> dict:
    """Leg een getypeerde relatie tussen twee notities."""
    return _niet_klaar("relateer", 1)


@mcp.tool()
def conflicten() -> dict:
    """Toon open tegenspraak als paren van ID's."""
    return _niet_klaar("conflicten", 1)


@mcp.tool()
def dagboek(actie: str = "lees", tekst: str | None = None, datum: str | None = None) -> dict:
    """Lees of vul de dagboeknotitie van vandaag (of van een datum) aan."""
    return _niet_klaar("dagboek", 2)


@mcp.tool()
def zoek_gesprek(vraag: str, max: int = 5) -> dict:
    """Zoek in eerdere Claude Code-sessies (de slaapfase indexeert ze)."""
    return _niet_klaar("zoek_gesprek", 3)


@mcp.tool()
def plan_taak(actie: str, naam: str | None = None, wanneer: str | None = None,
              opdracht: str | None = None) -> dict:
    """Maak, toon of stop een eigen geplande taak, binnen vaste grenzen (jobs.yaml)."""
    return _niet_klaar("plan_taak", 3)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
