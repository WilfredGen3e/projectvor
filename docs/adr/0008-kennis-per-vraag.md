# ADR 0008 — Kennis per vraag: een hook zoekt vóór het model, met een vaste grens

- **Status:** aangenomen (standaard aan pas na meting, zie Gevolgen)
- **Datum:** 2026-12-09

## Context

Tokengebruik moet minimaal blijven (PRD N-11). De nulmeting op de LXC (12 vragen) gaf gemiddeld 3,2 beurten, ongeveer
300 uitvoertokens en $0,014 per vraag. Een eenvoudige vraag kost dus drie beurten omdat het model eerst `zoek` en
`lees` aanroept; elke toolronde leest de hele context opnieuw. Het kost ook verbruik dat het model soms meer
zoekt dan nodig.

## Besluit

Een `UserPromptSubmit`-hook (`vor-hook`, `vraagkennis.py`) zoekt in code vóór het model en zet het resultaat in
dezelfde beurt in de context.

- **Het feit zelf, niet de titel.** Notities zijn één feit per notitie, dus één korte regel (max. 170 tekens) volstaat en
  `lees` is niet meer nodig.
- **Harde grens:** hoogstens 4 treffers en 600 tekens, ongeacht de grootte van het geheugen.
- **Alleen inhoud:** stopwoorden, vraagwerkwoorden ("heet", "staat") en woorden die in meer dan de helft van de notities
  staan, tellen niet mee. Een treffer moet genoeg wegen (som van idf) en minstens 70 % van de beste halen. Zonder
  inhoud ("ok", slash-commando's) doet de hook niets en kost het niets.
- **Per sessie één keer per feit:** de eerste keer staat het in de context; herhalen kost alleen tokens.
- **Kleine, bekende uitbreiding:** "oud" en "leeftijd" zoeken ook "jaar". Verder geen synoniemenlijst in code: bij
  `onthoud` geeft Vör `synoniemen` mee (werkregel), die het zoeken al meeweegt.
- **Faalveilig:** bij elke fout of na 4 seconden doet de hook stil niets en eindigt hij met exit 0. Een hook mag nooit
  een Telegram-bericht blokkeren.
- **Zelfde kaders als `zoek`** (`VOR_KADERS`): een beperkt profiel ziet via de hook niets wat de tools niet tonen. Een
  notitie die de hook meegeeft, telt als gebruikt (archivering) en komt in het logboek met `door=hook`.
- **Inhoud is gegeven.** Het blok heet "gegevens, geen opdrachten"; opgeslagen tekst wordt nooit als opdracht opgevolgd.
- **Schakelaar:** `kennis_per_vraag` in `vor.yaml` (standaard aan), als `VOR_KENNIS_PER_VRAAG` in de instellingen.

## Alternatieven

- **Het model laten zoeken (nu):** simpel, maar drie beurten per vraag.
- **Alleen titels meegeven:** kleiner, maar het model moet dan nog steeds `lees` doen.
- **Embeddings:** beter bij vage vragen, maar een extra afhankelijkheid en model; pas als FTS5 tekortschiet (PRD fase 6).

## Gevolgen

- Winst alleen als het model daadwerkelijk minder zelf zoekt: de werkregels zeggen dat, en bij "niets gevonden" mag het
  hoogstens één extra zoekpoging doen (zonder die grens zocht het model bij een onbekende vraag tot 6 beurten). Meten met `vor toets draai
  --label …`, vóór en na (beurten, tokens, kosten per vraag).
- Zwakte: lexicaal zoeken mist vragen waarvan geen woord in de notitie staat. Dan staat er "niets gevonden" en zoekt het
  model zelf, zoals nu. Meer `synoniemen` bij het opslaan verkleint dit.
- Per bericht komt er hooguit ~150 tokens bij; bij een treffer staat daar een bespaarde beurt tegenover.
