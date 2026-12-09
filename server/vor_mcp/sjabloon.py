"""Eenvoudige sjablonen: `{{naam}}` voor waarden en `{{#als telegram}}…{{/als}}` voor optionele blokken.

Bewust zonder Jinja: minder afhankelijkheden, en een onbekende variabele is altijd een fout in plaats van
stil een lege plek.
"""

from __future__ import annotations

import re

_VAR = re.compile(r"\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}")
_ALS = re.compile(r"\{\{#als\s+([a-z_][a-z0-9_]*)\s*\}\}\n?(.*?)\{\{/als\}\}\n?", re.DOTALL)


class SjabloonFout(ValueError):
    pass


def vul_in(tekst: str, waarden: dict[str, object], *, bron: str = "sjabloon") -> str:
    """Vervang blokken en variabelen. Onbekende namen geven een SjabloonFout."""

    def blok(m: re.Match) -> str:
        naam = m.group(1)
        if naam not in waarden:
            raise SjabloonFout(f"{bron}: onbekende voorwaarde '{naam}'")
        return m.group(2) if waarden[naam] else ""

    # Opmerkingen voor wie het sjabloon bewerkt, horen niet in het resultaat.
    tekst = re.sub(r"^<!-- Sjabloon:.*?-->\n\n?", "", tekst, flags=re.MULTILINE)
    tekst = _ALS.sub(blok, tekst)

    def var(m: re.Match) -> str:
        naam = m.group(1)
        if naam not in waarden:
            raise SjabloonFout(f"{bron}: onbekende variabele '{{{{{naam}}}}}'")
        return str(waarden[naam])

    tekst = _VAR.sub(var, tekst)
    if "{{" in tekst:
        raise SjabloonFout(f"{bron}: niet-ingevulde sjabloonresten")
    # Regels die na invullen leeg zijn geworden ("- " zonder inhoud) weghalen.
    tekst = re.sub(r"^- *\n", "", tekst, flags=re.MULTILINE)
    # Een weggevallen blok laat geen gat van meerdere lege regels achter.
    return re.sub(r"\n{3,}", "\n\n", tekst)
