# ADR 0003 — Geheugen als markdown met een afgeleide SQLite-index

- **Status:** aangenomen
- **Datum:** 2026-12-08

## Context

Het geheugen moet leesbaar zijn voor mens en model, versiebeheer ondersteunen, lichtgewicht draaien
(LXC van 2 GB) en snel doorzoekbaar zijn, ook in het Nederlands.

## Besluit

- Elke notitie is een markdown-bestand met YAML-frontmatter, één feit per notitie, met een vast ID
  (letter plus zes cijfers).
- Zekerheid, bevestigingen, verval en archiveren worden door code berekend in `vor-mcp`.
- Een SQLite-database met FTS5 (trigram-tokenizer) is de zoekindex; die is afgeleid en altijd opnieuw
  op te bouwen. Geen vectordatabase in de basis.
- Het logboek is JSONL, één bestand per maand.

## Gevolgen

- Geen embeddings: semantisch zoeken pas als FTS5 aantoonbaar tekortschiet (fase 6).
- `vor-mcp` is de enige schrijver en gebruikt een schrijfslot.
