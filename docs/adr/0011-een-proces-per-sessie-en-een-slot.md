# ADR 0011 — Eén vor-mcp-proces per sessie, gedeeld via een bestandsslot

- **Status:** aangenomen
- **Datum:** 2026-12-11

## Context

Telegram, een terminalsessie en de slaapfase kunnen tegelijk actief zijn. Elke Claude-sessie start `vor-mcp` zelf via stdio,
dus er draaien meerdere processen op dezelfde brain. Een gedeelde daemon (HTTP/SSE) zou dat oplossen, maar is een extra
service met poort, authenticatie en herstart-gedrag; het project kiest bewust voor geen extra services.

## Besluit

- **Blijven bij stdio per sessie.** De brain op schijf is de gedeelde staat; `vor-mcp` zelf heeft geen toestand die processen
  moeten delen (de index is afgeleid en herbouwbaar).
- **Eén schrijfslot** (`flock` op `.vor/schrijf.lock`) voor elke schrijfactie, ook `kaart` en `vor brain revert`. Het slot is
  herbruikbaar binnen één thread (`onthoud` roept intern `zoek` aan), heeft een time-out van 120 s en valt weg als een
  proces sterft. Bij een time-out krijgt Claude een nette fout in plaats van een hangende sessie.
- **Lezers herbouwen de index alleen onder het slot.** Een schrijver werkt eerst de notities bij en zet daarna de
  handtekening; een lezer die er tussenin komt, wacht op het slot en kijkt dan opnieuw, in plaats van zelf te herbouwen.
- **SQLite met `timeout=30`**, zonder WAL: WAL laat `-wal`- en `-shm`-bestanden achter die door `git add -A` in de brain
  zouden belanden en in bestaande brains niet in `.gitignore` staan.
- **Een mislukte git-commit komt in het logboek** (`git-fout`); de wijziging gaat mee met de volgende commit.

## Gevolgen

- Twee gelijktijdige sessies wachten kort op elkaar bij schrijven; lezen blokkeert alleen als de index verouderd is.
- Als er ooit een tweede machine met dezelfde brain komt, werkt dit slot niet meer; dan is een daemon nodig.
