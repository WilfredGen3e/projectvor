# ADR 0010 — Skillwinkel en leerlus: Vör maakt zelf skills, met de remmen in code

- **Status:** aangenomen (winkel gebouwd; de nachtelijke leerlus volgt)
- **Datum:** 2026-12-10

## Context

De eigenaar wil het principe van Hermes: de agent leert van ervaring en maakt er zelf skills van. Zonder remmen kan dat
afdrijven, het abonnement leegtrekken of rechten uitbreiden. Besluit van de eigenaar: wat weinig kan misgaan en terug te
draaien is (klasse A) mag Vör zelf; meer macht (B) vraagt akkoord; wat het vertrouwen raakt (C) nooit (PRD F-45, F-46).

## Besluit

- **De skillwinkel** (`vor_mcp/skills.py`) is een eigen git-repo in `<staat>/skills/` met `actief/`, `concepten/` en
  `archief/`. `actief/` wordt naar `<runtime>/.claude/skills/` gesynchroniseerd; alleen mappen met `.vor-skill` worden door
  Vör beheerd, skills van de eigenaar blijven onaangeroerd. Elke wijziging is een commit (`door slaapfase|gebruiker`).
- **Guardrails staan in code**, niet in een prompt. Het model roept `vor skill maak` aan; de code weigert bij: tools buiten
  de leestools, geen bewijs, een geheim, code of shell in de tekst, tekst boven 2500 tekens, meer dan 2 nieuwe in 20 uur,
  meer dan 15 actief, een vol leerbudget, `autonomie: uit`. Bij `autonomie: voorstel` wordt het een concept.
- **Goedkeuren, behouden, archiveren, terugdraaien** (`goedkeur`, `behoud`, `archiveer`, `terugdraai`, `verval`) en
  `vor leerbudget` staan voor het model op deny. De nachtelijke code roept ze zelf aan.
- **Proefperiode:** een zelf aangezette skill is 14 dagen op proef; daarna blijft hij als hij is gebruikt of behouden,
  anders gaat hij naar het archief. Concepten verlopen na 14 dagen.
- **Terugdraaien** is `git revert` van de laatste commit met `door slaapfase`, gevolgd door synchroniseren.

## Nog open (volgende stappen)

- Gebruik meten (`gebruikt` ophogen als een skill echt is geladen) en correcties van de eigenaar koppelen aan een skill.
- De nachtelijke leerlus: een agent die uit lessen en correcties skills voorstelt, het leerbudget boekt (`leerbudget
  start/stop`), `vor toets` voor en na draait en bij een slechtere uitslag `terugdraai` aanroept.
- Klasse B (concepten met meer rechten, goedkeuring via Telegram) en de skill-adopter (F-42).

## Gevolgen

- Een foute skill kan hooguit tekst zijn die alleen leest; terugdraaien is één commando en gebeurt automatisch bij een
  slechtere toetsuitslag.
- Zonder gebruiksmeting verlopen alle skills na de proef tenzij de eigenaar ze behoudt. Dat is bewust veilig.
