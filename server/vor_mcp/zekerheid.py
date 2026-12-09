"""Zekerheid berekenen. Dit is de enige plek waar zekerheid verandert; het model rekent nooit zelf.

Alle getallen zijn startwaarden uit de geheugenspecificatie en komen uit config.yaml.
"""

from __future__ import annotations

from datetime import date


def startwaarde(herkomst: str, instellingen: dict) -> float:
    try:
        return float(instellingen["startwaarden"][herkomst])
    except KeyError as fout:
        raise ValueError(f"Onbekende herkomst: {herkomst}") from fout


def bevestig(zekerheid: float, instellingen: dict) -> float:
    """Onafhankelijke bevestiging: z + (1 - z) * factor, met afnemende meeropbrengst."""
    factor = float(instellingen["versterkingsfactor"])
    return round(min(1.0, zekerheid + (1.0 - zekerheid) * factor), 4)


def bevestig_expliciet(zekerheid: float, instellingen: dict) -> float:
    """De gebruiker bevestigt zelf: minimaal de expliciete ondergrens."""
    return max(zekerheid, float(instellingen["expliciet_minimum"]))


def effectief(zekerheid: float, laatst_bevestigd: date, type_: str, instellingen: dict,
              vandaag: date | None = None) -> float:
    """Effectieve zekerheid na verval: z * 0,5 ^ (dagen / halveringstijd).

    De opgeslagen zekerheid verandert nooit door tijd; dit wordt bij elk gebruik berekend.
    """
    halveringstijd = instellingen["halveringstijden"].get(type_)
    if not halveringstijd:
        return zekerheid
    dagen = max(0, ((vandaag or date.today()) - laatst_bevestigd).days)
    return round(zekerheid * 0.5 ** (dagen / halveringstijd), 4)


def moet_naar_archief(effectieve_zekerheid: float, laatst_gebruikt: date, instellingen: dict,
                      vandaag: date | None = None) -> bool:
    archief = instellingen["archief"]
    dagen = ((vandaag or date.today()) - laatst_gebruikt).days
    return effectieve_zekerheid < float(archief["drempel"]) and dagen > int(archief["dagen_onbruik"])
