# Voortgang

Bijgewerkt: 2026-12-09. Elke werksessie werkt dit bestand bij (wat is gedaan, wat is de volgende stap).

## Werkwijze

- Claude bouwt alle code; de eigenaar raakt de code niet aan en merget alleen pull requests.
- Eén branch en één PR per onderdeel. Tests moeten slagen voordat een PR open gaat.
- Uitleg aan de eigenaar gaat stap voor stap: één stap, wachten op "gedaan", dan de volgende.

## Status per fase

| Fase | Status | Toelichting |
| --- | --- | --- |
| 0. Fundament | Bezig | Geraamte staat op `main`. LXC nog niet aangemaakt. |
| 1. Geheugenkern | Niet gestart | |
| 2. Assistent | Niet gestart | |
| 3. Leren | Niet gestart | |
| 4. Overal bereikbaar | Niet gestart | |
| 5. Copilot | Niet gestart | |
| 6. Later | Niet gestart | |

## Gedaan

- 2026-12-08 — PRD en geheugenspecificatie opgesteld; naam Vör gekozen; ADR 0001–0004.
- 2026-12-09 — Persoonlijkheid en kaders vastgelegd (PRD §15).
- 2026-12-09 — Geraamte gepusht naar `main`: `vor-mcp` met negen tool-stubs, zekerheid, ID-teller en
  schrijfslot met tests (12 groen), `vor`-CLI (`status`, `persona build`), vier persona's, sjablonen zonder
  persoonlijke gegevens, `vor.yaml.example`, deploy-scripts, systemd, nginx, brain-template, `vor-melding`.
- 2026-12-09 — PRD, geheugenspecificatie, voortgang en lessen in de repo gezet.

## Volgende stappen

1. **PR: `vor setup`, `vor apply`, `vor check`, `vor over`** — snelle route van de wizard met het
   woordenboekscherm; `vor apply` vult de sjablonen (`{{naam}}` enz.) vanuit `vor.yaml`.
2. **Runtime-map scheiden van de repo.** Vör moet draaien vanuit een eigen werkmap (bijv. `/home/vor/runtime`)
   die `vor apply` vult, zodat de `CLAUDE.md` van deze repo (ontwikkelinstructies) niet in Vörs context komt.
   systemd-units (`WorkingDirectory`) daarop aanpassen.
3. **Fase 0 afronden met de eigenaar:** LXC aanmaken met `deploy/lxc-setup.sh`, dan `deploy/lxc-binnen.sh`,
   Claude Code inloggen, firewall-allowlist.
4. **Fase 1:** `onthoud`, `zoek`, `lees`, `bevestig`, `relateer`, `conflicten` echt implementeren, met
   SQLite-index (trigram), logboek en git-commits; tien testnotities door alle vier uitkomsten.

## Open beslissingen

- Twintig toetsvragen (einde fase 1)
- Zeven kennistheorie-voorstellen (vóór fase 3, geheugenspec §13)
- Obsidian op de laptop ja/nee
- Akkoord werkgever of eigen tenant (vóór fase 5)
