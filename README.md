# Vör

Zelflerende persoonlijke assistent en second brain. Vör draait als Claude Code op het eigen
Claude-abonnement in een lichte LXC op het Proxmox-cluster, met een eigen geheugenserver (`vor-mcp`).

> Vör is in de Noorse mythologie de godin van wijsheid: wijs en onderzoekend, niets blijft voor haar verborgen.

## Status

Fase 0 tot en met 1 gebouwd, met delen van fase 3: installatie en wizard, de geheugenkern (alle
geheugentools), slaapfase, beheerpagina en export. Nog niet in de LXC getest. Telegram volgt na die test.
Zie [`PROGRESS.md`](PROGRESS.md).

## Documentatie

| Document | Inhoud |
| --- | --- |
| [`docs/prd.md`](docs/prd.md) | Wat Vör is en moet kunnen: eisen, koppelingen, fasering |
| [`docs/geheugenspec.md`](docs/geheugenspec.md) | Hoe het geheugen werkt: formaten, ID's, zekerheid, verval, slaapfase |
| [`docs/installatie-lxc.md`](docs/installatie-lxc.md) | Installatie in een Proxmox-LXC, stap voor stap (ook uit te voeren door een Claude-sessie) |
| [`docs/adr/`](docs/adr/) | Belangrijke ontwerpkeuzes, één bestand per besluit |
| [`PROGRESS.md`](PROGRESS.md) | Waar we staan, wat er nog getest moet worden, volgende stap |
| [`LESSONS.md`](LESSONS.md) | Wat we onderweg leerden |

## Installeren (in de LXC, als gebruiker `vor`)

```bash
git clone https://github.com/<jouw-account>/projectvor.git ~/vor
cd ~/vor && ./install.sh
```

`install.sh` installeert de tools en start de wizard (`vor setup`). De wizard test eerst of Claude werkt,
vraagt daarna een paar dingen (snel of uitgebreid) en maakt dan de brain, de werkmap en de geheimen aan.

| Commando | Wat het doet |
| --- | --- |
| `vor setup` | Wizard; kan altijd opnieuw (behouden, nalopen of opnieuw beginnen) |
| `vor apply` | Maakt de werkmap van Vör opnieuw uit `vor.yaml` (`--droog`, `--diff`) |
| `vor check` | Controleert de installatie (`--diep` test ook de Claude-login) |
| `vor update` | Bijwerken vanuit GitHub (`--controleer` alleen kijken, `--terug` vorige versie) |
| `vor over` | Wat is Vör? |
| `vor zoek`, `vor lees` | In het geheugen zoeken en lezen |
| `vor slaapfase`, `vor export`, `vor beheer` | Nachtelijk onderhoud, export en beheerpagina (draait vanzelf via `vor-nacht`) |
| `vor inbox`, `vor dubbelen`, `vor samenvoegen`, `vor herbouw` | Onderhoud met de hand |

Alles wat je instelt staat in één bestand: `vor.yaml` (zie [`vor.yaml.example`](vor.yaml.example)). Vör
draait vanuit een gegenereerde werkmap buiten de repo ([ADR 0005](docs/adr/0005-runtime-map-buiten-de-repo.md)).

## Mappen

| Map | Inhoud |
| --- | --- |
| `docs/` | PRD, geheugenspecificatie, architectuurbeslissingen (ADR) |
| `server/` | `vor-mcp`: geheugenserver (Python + MCP SDK 2.x) en de `vor`-commandoregeltool |
| `agent/` | `CLAUDE.md`-sjabloon, `settings.json`, persona's, hooks, skills |
| `beheer/` | Generator voor de statische beheerpagina en de nachtelijke export |
| `deploy/` | LXC-script, systemd-units, nginx-configuratie |
| `scripts/` | Hulpscripts, zoals `vor-melding` (Telegram uitgaand) |
| `brain-template/` | Lege structuur voor `/srv/vor-brain` (de kennis zelf staat nooit in deze repo) |

## Belangrijke afspraken

- De kennis (`vor-brain`) blijft op de LXC; alleen code staat op GitHub.
- Alleen `vor-mcp` schrijft in `vor-brain`, met een schrijfslot.
- Zekerheid, ID's en datums worden door code berekend, nooit door het model.
- Wijzigingen via pull requests; Vör mag voorstellen, de gebruiker merget.

## Snel testen (op de Mac of in de LXC)

```bash
cd server
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Koppelen aan Claude Code gebeurt automatisch: `vor apply` zet een `.mcp.json` in de werkmap.
