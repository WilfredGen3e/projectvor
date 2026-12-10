# ADR 0009 — Het verbruik van het abonnement meten met een mod en bewaken met een waakhond

- **Status:** aangenomen
- **Datum:** 2026-12-10

## Context

Vör draait op een Claude-abonnement, zonder API-sleutel (ADR 0001). De limiet van dat abonnement is gedeeld met alles wat
de eigenaar zelf met Claude doet en is niet uit een API te lezen. Eerst dachten we aan een eigen schatting uit het
tokengebruik per sessie. De API voor Claude-mods blijkt het echte, account-brede percentage per limietvenster te geven
(`rateLimits`: `five_hour` en `seven_day`, met `percentUsed` en het resetmoment), op dezelfde manier als de statusregel.

## Besluit

- **De mod `vor-meter`** (`agent/mods/`, geplaatst door `vor apply`, geladen per sessie via `CLAUDE_CODE_PLUGIN_DIRS`) schrijft
  bij elke wijziging van een heel punt `<staat>/limiet.json`. Hij leest alleen en schrijft één bestand; elke fout is stil.
  Bewezen in een headless `claude -p` op de LXC.
- **De waakhond** (`vor waak`, systemd-timer elk kwartier) is gewone code zonder tokens. Hij leest dat bestand en meldt via
  `vor-melding` alleen bij een verandering. Een melding die stilte of daglimiet tegenhoudt (exit 75), telt niet als gemeld.
  Bij een oude of ontbrekende meting doet hij niets en boekt hij niets af.
- **Het budget** (`budget` in `vor.yaml`): `melden_vanaf` (80) en `achtergrond_stopt_bij` per venster (zevendaags 70, vijfuurs 80).
  `vor waak --mag-achtergrond` (exit 0/1) begrenst de archivaris in `vor-nacht`; de werklijst blijft staan voor later.
  Gesprekken met de eigenaar worden nooit afgekapt.
- **Na een update** herstart `vor units --herstart-brug` de brug, zodat hij de nieuwe code draait.

## Gevolgen

- Het getal is account-breed: ook wat de eigenaar zelf gebruikt telt mee, en dat is precies de bedoeling.
- Het getal is zo vers als de laatste sessie. Zonder recente meting gaat achtergrondwerk door (we weten het niet).
- De mod hangt aan de API van deze Claude-versie; breekt hij, dan valt de waakhond terug op "geen meting" en gaat alles door.
- Een eigen verbruiksboek per soort werk (gesprekken, slaapfase, leren) blijft mogelijk uit de JSON van `claude -p`
  (`vor toets` doet dat al), maar is voor de begrenzing niet meer nodig.
