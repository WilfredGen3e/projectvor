# ADR 0006 — `onthoud` in twee stappen: de server zoekt, Claude oordeelt

- **Status:** aangenomen
- **Datum:** 2026-12-09

## Context

Of nieuwe kennis nieuw, hetzelfde, een aanvulling of tegenspraak is, is een taalkundig oordeel. Code kan
dat niet betrouwbaar; het model mag niet zelf zekerheid of status berekenen (spec §1).

## Besluit

`onthoud` zoekt eerst zelf notities van hetzelfde type die erop lijken (FTS5-trigram plus
trigram-Jaccard). Zijn er kandidaten, dan komt `status: controleer` terug en roept Claude `onthoud` opnieuw
aan met `oordeel` en `doel`. Zonder kandidaten wordt de notitie direct aangemaakt. Alles daarna (zekerheid,
tegenbewijs, conflict, archief) rekent de server uit.

## Gevolgen

- Eén extra toolaanroep als iets lijkt op bestaande kennis; geen extra aanroep in het gewone geval.
- De drempel (`gelijkenis_drempel`, 0,30) bepaalt hoe vaak Claude moet vergelijken; bijstellen na de
  nulmeting.
- Embeddings zijn niet nodig voor fase 1; ze kunnen later de kandidaten verbeteren zonder dat het protocol
  verandert.
