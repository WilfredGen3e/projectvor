# Vör

Zelflerende persoonlijke assistent en second brain. Vör draait als Claude Code op het eigen
Claude-abonnement in een lichte LXC op het Proxmox-cluster, met een eigen geheugenserver (`vor-mcp`).

> Vör is in de Noorse mythologie de godin van wijsheid: wijs en onderzoekend, niets blijft voor haar verborgen.

Website: <https://wilfredgen3e.github.io/projectvor/>

## Status

Draait in een LXC met Telegram: geheugen, nachtelijk onderhoud, beheerpagina, herinneringen en een leerlus met skills.
Wat er nog niet is en wat nog getest moet worden, staat in [`PROGRESS.md`](PROGRESS.md).

## Documentatie

| Document | Inhoud |
| --- | --- |
| [`docs/prd.md`](docs/prd.md) | Wat Vör is en moet kunnen: eisen, koppelingen, fasering |
| [`docs/geheugenspec.md`](docs/geheugenspec.md) | Hoe het geheugen werkt: formaten, ID's, zekerheid, verval, slaapfase |
| [`docs/installatie-lxc.md`](docs/installatie-lxc.md) | Installatie in een Proxmox-LXC, stap voor stap (ook uit te voeren door een Claude-sessie) |
| [`docs/adr/`](docs/adr/) | Belangrijke ontwerpkeuzes, één bestand per besluit |
| [`PROGRESS.md`](PROGRESS.md) | Waar we staan, wat er nog getest moet worden, volgende stap |
| [`LESSONS.md`](LESSONS.md) | Wat we onderweg leerden |

## Installeren

Op Linux met systemd (een LXC, een VM, of WSL2 met systemd aan), als root:

```bash
curl -fsSL https://github.com/WilfredGen3e/projectvor/releases/latest/download/get-vor.sh | sudo bash
```

Nodig: `git`, `curl`, Python 3.11 of nieuwer met `venv`. Ontbreekt er iets, dan zegt het script wat en verandert er niets.
Het maakt de gebruiker `vor`, zet precies de versie van de laatste release neer, start de wizard en zet de timers aan.
Daarna zelf: Claude Code installeren (als die er nog niet is) en één keer inloggen; het script zegt hoe.

Liever eerst lezen en controleren:

```bash
curl -fsSLO https://github.com/WilfredGen3e/projectvor/releases/latest/download/get-vor.sh
curl -fsSLO https://github.com/WilfredGen3e/projectvor/releases/latest/download/get-vor.sh.sha256
sha256sum -c get-vor.sh.sha256 && less get-vor.sh && sudo bash get-vor.sh
```

## Praten vanaf je eigen computer

Op de Vör-machine zelf: `vor chat` (`vor chat -c` gaat verder met het vorige gesprek). Vanaf een andere computer in
hetzelfde netwerk, met één keer instellen, daarna gewoon `vor`:

- Mac of Linux: zet [`client/vor.sh`](client/vor.sh) als `vor` in een map op je pad en zorg dat `ssh vor` werkt.
- Windows: `powershell -ExecutionPolicy Bypass -File client\vor.ps1 -Adres <ip-adres>` en zet de getoonde sleutel op de
  Vör-machine.

De verbinding is SSH met een sleutel; er gaat geen extra poort open. Buiten je eigen netwerk: zet een VPN zoals
[Tailscale](https://tailscale.com) op de Vör-machine en je laptop en gebruik het Tailscale-adres. In een LXC zonder
`/dev/net/tun` zet je in `/etc/default/tailscaled`: `FLAGS="--tun=userspace-networking"`. Zet de SSH-poort niet open
aan het internet.

Een Proxmox-LXC helemaal vanaf nul: [`docs/installatie-lxc.md`](docs/installatie-lxc.md).

| Commando | Wat het doet |
| --- | --- |
| `vor setup` | Wizard; kan altijd opnieuw (behouden, nalopen of opnieuw beginnen) |
| `vor apply` | Maakt de werkmap van Vör opnieuw uit `vor.yaml` (`--dry-run`, `--diff`) |
| `vor check` | Controleert de installatie (`--deep` test ook de Claude-login) |
| `vor update` | Bijwerken vanuit GitHub (`--check` alleen kijken, `--terug` vorige versie) |
| `vor brain log`, `vor brain revert <commit>` | De geschiedenis van de brain bekijken of een commit terugdraaien |
| `vor about` | Wat is Vör? |
| `vor search`, `vor read` | In het geheugen zoeken en lezen |
| `vor sleep`, `vor export`, `vor admin` | Nachtelijk onderhoud, export en beheerpagina (draait vanzelf via `vor-night`) |
| `vor inbox`, `vor duplicates`, `vor conflicts`, `vor merge`, `vor rebuild` | Onderhoud met de hand |

De commando's, acties en vlaggen zijn Engels (`vor chat`, `vor sleep`, `vor skill list`, `--dry-run`). De oude Nederlandse
namen (`vor praat`, `vor slaapfase`, `--droog`) werken als alias; `vor --help` toont ze achter de nieuwe naam. Hoe Vör tegen je
praat, volgt de `taal` in `vor.yaml`.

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
| `scripts/` | Hulpscripts, zoals `vor-notification` (Telegram uitgaand) |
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
