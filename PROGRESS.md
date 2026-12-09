# Voortgang

Bijgewerkt: 2026-12-09. Elke werksessie werkt dit bestand bij (wat is gedaan, wat is de volgende stap).

## Werkwijze

- Claude bouwt alle code; de eigenaar raakt de code niet aan en merget alleen pull requests.
- Eén branch en één PR per onderdeel. Tests moeten slagen voordat een PR open gaat.
- Uitleg aan de eigenaar gaat stap voor stap: één stap, wachten op "gedaan", dan de volgende.

## Status per fase

| Fase | Status | Toelichting |
| --- | --- | --- |
| 0. Fundament | Bezig | Geraamte en installatie (wizard) klaar. LXC nog niet aangemaakt. |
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
- 2026-12-09 — PRD, geheugenspecificatie, voortgang en lessen in de repo gezet (PR #1).
- 2026-12-09 — Installatie en instellen (PR #2): `install.sh`, `vor setup` (wizard: Claude-test, snel of
  uitgebreid, behouden/nalopen/opnieuw met back-up, geheimen onzichtbaar, `--non-interactive`),
  `vor apply` (werkmap buiten de repo, `--droog`, `--diff`), `vor check` (`--diep`), `vor over`. Sjablonen
  met `{{variabelen}}` en `{{#als}}`-blokken. ADR 0005. 32 tests groen; installatie getest als gewone gebruiker.

## Volgende stappen

1. **Fase 0 afronden met de eigenaar** (stap voor stap, één stap per keer):
   LXC aanmaken met `deploy/lxc-setup.sh` → `deploy/lxc-binnen.sh` → als `vor`: Claude Code, bun,
   `claude setup-token` → `git clone` + `./install.sh` → eenmalig `cd ~/runtime && claude` (map vertrouwen,
   MCP-server `vor` goedkeuren) → systemd-units aanzetten → firewall-allowlist.
2. **Fase 1: geheugenkern.** `onthoud`, `zoek`, `lees`, `bevestig`, `relateer`, `conflicten` echt
   implementeren, met SQLite-index (trigram), logboek en git-commits; `vor herbouw`; tien testnotities door
   alle vier uitkomsten.

## Nog niet gedaan uit PRD §8

- Wizard in het Engels (nu alleen Nederlands).
- Systemd-units installeren vanuit de wizard (nu een instructie; vraagt root).
- `vor check`: firewall en back-up controleren.

## Open beslissingen

- Twintig toetsvragen (einde fase 1)
- Zeven kennistheorie-voorstellen (vóór fase 3, geheugenspec §13)
- Obsidian op de laptop ja/nee
- Akkoord werkgever of eigen tenant (vóór fase 5)
