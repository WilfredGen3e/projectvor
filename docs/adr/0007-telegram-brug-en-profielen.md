# ADR 0007 — Eigen Telegram-brug met profielen per chat

- **Status:** aangenomen
- **Datum:** 2026-12-09

## Context

Vör moet met meerdere mensen en chats kunnen werken: de eigenaar, een partner en een gezinsgroep, later ook
andere kanalen. Privé-kennis mag niet bij de verkeerde chat terechtkomen.

De Claude Code Channels-plugin voor Telegram geeft alle toegestane chats aan **één** sessie met **één** brein.
Welke kaders Vör mag gebruiken zou dan alleen in de werkregels staan. Dat is niet af te dwingen: het model
bepaalt zelf waarover het praat, de geheugenserver weet niet welke chat een bericht stuurde, en een
prompt-injectie of een fout is genoeg voor een lek. Channels is bovendien een research preview.

## Besluit

We bouwen een eigen, dunne brug (`vor-brug`, Python) en laten de plugin vallen.

- **Eén bot, één token.** De brug leest de berichten (uitgaande polling, geen open poort) en bepaalt per
  chat-ID een **profiel**.
- **Profiel** (in `vor.yaml`): naam, taal, toon, toegestane kaders en of Vör mag schrijven. Standaard één
  profiel, `ik`, met alle kaders.
- **Koppeling** chat → profiel staat niet in `vor.yaml` maar in een eigen bestand op de LXC (rechten 600): het
  zijn persoonlijke gegevens, en ze worden automatisch gevuld. Een koppeling is `kanaal:id` (bijvoorbeeld
  `telegram:123`), zodat andere kanalen later naar dezelfde profielen kunnen wijzen.
- **Koppelen** gaat met een koppelvenster van tien minuten dat alleen de eigenaar opent (eigen chat of CLI,
  `vor profiel koppel <profiel>`). De eerste nieuwe chat die schrijft wordt aan de eigenaar voorgelegd; pas na
  zijn akkoord is de koppeling klaar. Onbekende chats krijgen verder geen antwoord. Het akkoord loopt via code,
  nooit via het model.
- **Een sessie per bericht** (`claude -p`, met `--resume` voor de draad per chat), in een eigen werkmap per
  profiel. De geheugenserver voor die sessie krijgt alleen de toegestane kaders (`VOR_KADERS`) en weigert de
  rest in alle tools: een echt slot, geen afspraak.
- **De brug stuurt het antwoord** terug naar de chat waar het bericht vandaan kwam. Het model kiest de
  bestemming niet.
- Meldingen van Vör zelf (`vor-melding`) gaan alleen naar chats van het profiel `ik`, tenzij een taak anders
  bepaalt.

## Gevolgen

- Echte scheiding per profiel, en een extra persoon of groep is een koppeling, geen nieuwe installatie.
- Geen afhankelijkheid van een research preview; kanalen als Slack of Signal worden extra aansluitingen op
  dezelfde profielen.
- Meer bouwwerk, en we moeten zelf nabouwen wat de plugin deed: typ-indicator, reactie op ontvangst, foto's.
- Elk bericht kost een paar seconden opstarttijd; geen sessies die geheugen vasthouden op de LXC.
- Het schrijfslot in `vor-mcp` moet tussen processen werken (controleren en testen).
- Wat een gezinsprofiel schrijft komt in het kader `gezin` en is zichtbaar voor de eigenaar; dat moet bekend en
  akkoord zijn bij de betrokkenen.
- Tot de brug klaar is blijft de plugin draaien voor de chat van de eigenaar; beide tegelijk kan niet (één
  token, één lezer).
