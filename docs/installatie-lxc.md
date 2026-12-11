# Installatie in een Proxmox-LXC (runbook)

Dit document is geschreven zodat een **Claude-sessie met shell-toegang tot een Proxmox-node** (bijvoorbeeld
Claude in Home Assistant met SSH naar de node) de installatie van begin tot eind kan uitvoeren. Een mens kan
het ook gewoon volgen.

## Opdracht aan de uitvoerende Claude

Je installeert Vör in een nieuwe, unprivileged LXC op een Proxmox-node. Werk de stappen hieronder in volgorde
af. Houd je aan deze regels:

1. **Vraag vóór je begint** de gebruiker om de waarden uit "Wat je nodig hebt", en laat stap 0 zien voordat
   je iets aanmaakt. Maak niets aan zonder akkoord.
2. **Stap met 👤 doet de gebruiker zelf** (inloggen, wachtwoord kiezen). Stop daar, leg in één zin uit wat
   de gebruiker moet doen, en wacht tot die "gedaan" zegt.
3. **Na elke stap: controleren.** Voer de controle uit die bij de stap staat. Faalt die, stop dan en meld
   de foutmelding letterlijk; probeer geen omwegen die de stap anders uitvoeren dan beschreven.
4. **Nooit** wachtwoorden, tokens of inloggegevens tonen, opslaan of in commando's zetten. Niets
   verwijderen behalve wat je in deze sessie zelf hebt gemaakt, en dan alleen na akkoord.
5. **Bestaat iets al** (een LXC met hetzelfde ID, een bestand): stop en vraag wat de gebruiker wil.
6. Rapporteer aan het eind met het blok uit "Rapportage".

## Wat je nodig hebt

| Waarde | Voorbeeld | Hoe vinden |
| --- | --- | --- |
| `VMID` | `210` | Vrij ID: `pct list` en `qm list` |
| `STORAGE` | `local-lvm` | `pvesm status` (type lvmthin, zfspool of dir, met ruimte voor 20 GB) |
| `BRIDGE` | `vmbr0` | `ip -br link \| grep vmbr` |
| `VLAN` | leeg of `30` | Vraag de gebruiker |
| `LAN` | `192.168.1.0/24` | Vraag de gebruiker: vanaf welk netwerk de beheerpagina bereikbaar mag zijn |
| `NAAM` | voornaam | Vraag de gebruiker: hoe Vör hem of haar aanspreekt |

Alle commando's hieronder draaien **als root op de Proxmox-node**, tenzij anders vermeld. Zet de waarden
eerst in de shell:

```bash
VMID=210; STORAGE=local-lvm; BRIDGE=vmbr0; VLAN=""; LAN="192.168.1.0/24"; NAAM="Alex"
```

## Stap 0 — Vooraf controleren

```bash
pveversion
pct status "$VMID" 2>/dev/null && echo "LET OP: $VMID bestaat al"
pvesm status
pveam update >/dev/null && pveam available --section system | grep -E 'debian-1[23]-standard'
```

Kies de nieuwste `debian-13-standard` (of `debian-12-standard` als 13 er niet is) en download hem als hij
nog niet lokaal staat:

```bash
pveam list local | grep -E 'debian-1[23]-standard' || pveam download local <templatenaam>
TEMPLATE="local:vztmpl/<templatenaam>"
```

**Controle:** `pveam list local` toont de template; `$VMID` is vrij.

## Stap 1 — Repo op de node

```bash
command -v git >/dev/null || apt-get install -y git
if [ -d /root/projectvor ]; then git -C /root/projectvor pull --ff-only; \
else git clone https://github.com/WilfredGen3e/projectvor.git /root/projectvor; fi
cd /root/projectvor
```

**Controle:** `ls deploy/lxc-setup.sh deploy/lxc-within.sh` bestaat.

## Stap 2 — LXC aanmaken

```bash
VMID="$VMID" STORAGE="$STORAGE" BRIDGE="$BRIDGE" VLAN="$VLAN" TEMPLATE="$TEMPLATE" bash deploy/lxc-setup.sh
pct exec "$VMID" -- bash -c 'for i in $(seq 1 30); do getent hosts deb.debian.org >/dev/null && exit 0; sleep 2; done; exit 1'
```

Unprivileged, 2 vCPU, 2 GB RAM, 20 GB disk, DHCP, Proxmox-firewall aan op de netwerkkaart.

**Controle:** `pct status "$VMID"` geeft `running` en het tweede commando eindigt zonder fout (internet werkt).
Noteer het IP-adres: `pct exec "$VMID" -- hostname -I`.

## Stap 3 — Basis in de container

```bash
pct push "$VMID" deploy/lxc-within.sh /root/lxc-within.sh
pct exec "$VMID" -- bash /root/lxc-within.sh
```

Installeert git, Python, Node.js, tmux, sqlite, nginx; maakt de gebruiker `vor` (zonder sudo) en de mappen
`/srv/vor-brain`, `/etc/vor`, `/var/lib/vor` en `/var/www/vor`.

**Controle:** `pct exec "$VMID" -- bash -c 'id vor && node --version && python3 --version'`.

## Stap 4 — Claude Code, bun en Vör (als gebruiker vor)

```bash
pct exec "$VMID" -- su - vor -c '
  set -e
  grep -q "bun/bin" ~/.profile || echo "export PATH=\"\$HOME/.local/bin:\$HOME/.bun/bin:\$PATH\"" >> ~/.profile
  export PATH="$HOME/.local/bin:$HOME/.bun/bin:$PATH"
  npm install --prefix ~/.local -g @anthropic-ai/claude-code
  curl -fsSL https://bun.sh/install | bash
  [ -d ~/vor ] || git clone https://github.com/WilfredGen3e/projectvor.git ~/vor
'
pct exec "$VMID" -- su - vor -c "cd ~/vor && ./install.sh --non-interactive --naam '$NAAM'"
```

`install.sh` maakt de Python-omgeving, zet `vor`, `vor-mcp`, `vor-hook`, `vor-notification` en `vor-night` in `~/.local/bin`
en draait de wizard zonder vragen: brain in `/srv/vor-brain`, werkmap in `/home/vor/runtime`, Telegram uit.

**Controle:** `pct exec "$VMID" -- su - vor -c 'vor check'`. Verwacht: vor.yaml, runtime en brain `✓`;
"claude-login" wordt hier nog niet getest; services mogen `!` geven.

## Stap 5 — 👤 Inloggen bij Claude (de gebruiker)

De gebruiker opent een shell in de container en start Claude één keer in de werkmap van Vör:

```bash
pct enter <VMID>
su - vor
cd ~/runtime && claude
```

1. Inloggen met het **Claude-abonnement** (niet met een API-key); de link openen in een browser en de code
   terugplakken.
2. De vraag of de map vertrouwd mag worden: **ja**.
3. De vraag om de MCP-server `vor` uit `.mcp.json` goed te keuren: **ja**.
4. Afsluiten met `/exit`, dan twee keer `exit`.

Wacht tot de gebruiker "gedaan" zegt.

## Stap 6 — De echte test: gebruikt Claude het geheugen?

```bash
pct exec "$VMID" -- su - vor -c 'cd ~/runtime && claude mcp list'
pct exec "$VMID" -- su - vor -c 'cd ~/runtime && claude -p --model haiku \
  "Roep de MCP-tool zoek aan met vraag \"installatietest\" en antwoord alleen met het getal uit het veld aantal."'
pct exec "$VMID" -- su - vor -c 'vor check --deep'
pct exec "$VMID" -- su - vor -c 'tail -n 3 /srv/vor-brain/.vor/log/*.jsonl'
```

**Controle:**

- `claude mcp list` toont `vor` als verbonden (niet "Pending approval").
- Het tweede commando antwoordt `0`.
- `vor check --deep` geeft `✓ claude-login`.
- Het logboek bevat een regel met `"actie": "zoek"` en `"vraag": "installatietest"`. **Dit is het bewijs dat
  Claude Code in de werkmap de geheugenserver gebruikt.** Ontbreekt die regel, stop dan en meld het.

## Stap 7 — Beheerpagina (nginx)

Pas het toegestane netwerk aan en zet de site aan:

```bash
pct exec "$VMID" -- bash -c "
  set -e
  sed 's#allow 192.168.0.0/16;#allow $LAN;#' /home/vor/vor/deploy/nginx/vor.conf > /etc/nginx/sites-available/vor
  ln -sf /etc/nginx/sites-available/vor /etc/nginx/sites-enabled/vor
"
```

👤 De gebruiker kiest een wachtwoord voor de beheerpagina:

```bash
pct exec <VMID> -- htpasswd -c /etc/nginx/vor.htpasswd beheerder
```

Daarna:

```bash
pct exec "$VMID" -- bash -c 'chown root:www-data /etc/nginx/vor.htpasswd && chmod 640 /etc/nginx/vor.htpasswd && nginx -t && systemctl reload nginx'
pct exec "$VMID" -- su - vor -c 'vor-night'
```

**Controle:** `pct exec "$VMID" -- curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/` geeft `401`
(wachtwoord gevraagd), en `ls /var/www/vor/index.html /var/www/vor/export/` in de container toont de pagina
en één export. De gebruiker opent `http://<IP>:8080` in de browser.

## Stap 8 — Diensten: slaapfase, waakhond, briefing en Telegram

Als gebruiker `vor` in de container (sudo zonder wachtwoord nodig; anders toont het de commando's):

```bash
vor units    # installeert de systemd-units en zet nieuwe timers aan
```

Dat zijn: de slaapfase (03:00, met de leerlus), de waakhond (elk kwartier), de ochtendbriefing en de avondvraag
(tijden uit `vor.yaml`).

Telegram loopt via `vor-bridge.service` (ADR 0007): maak een bot bij @BotFather, zet `TELEGRAM_BOT_TOKEN` en
`TELEGRAM_CHAT_ID` in `/etc/vor/vor.env` en zet de service aan:

```bash
sudo systemctl enable --now vor-bridge.service
```

Extra chats koppel je met `vor profile link <profiel>` (zie `vor profile --help`). Had je nog de oude
`vor-agent.service` of de Telegram-plugin: zet ze uit (`sudo systemctl disable --now vor-agent.service` en
`claude plugin disable telegram@claude-plugins-official`), een bot heeft één lezer. Kijk met `claude plugin list` of er
andere plugins meeladen, ook gesynchroniseerde: die kosten context in elke sessie.

**Controle:** `vor check` en `systemctl list-timers 'vor-*'`.

### Commando's voor de eigenaar in Telegram (alleen in de privéchat)

| Commando | Wat het doet |
| --- | --- |
| `/stop`, `/hervat`, `/nieuw` | pauzeren, hervatten, nieuw gesprek |
| `/skills`, `/bekijk <naam>`, `/goedkeur <naam>`, `/archiveer <naam>`, `/terug` | zelf gemaakte en overgenomen skills |
| `/agents`, `/agent-bekijk <naam>`, `/agent-goedkeur <naam>`, `/agent-archiveer <naam>` | voorgestelde specialisten |
| `/kaart`, `/kaart wis` | de profielkaart |
| `/koppel <profiel>`, `/ja <code>`, `/nee` | een chat koppelen |

## Stap 9 — Back-up (aanbevolen)

Neem de LXC op in een bestaande Proxmox-back-uptaak (Datacenter → Back-up), dagelijks. Dit is de enige kopie
van het geheugen buiten de container (ADR 0002). Doe dit alleen na akkoord van de gebruiker.

## Later bijwerken

Als gebruiker `vor` in de container:

```bash
vor update --check   # alleen kijken (gebeurt ook elke nacht; zichtbaar op de beheerpagina)
vor update                # bijwerken: git pull (alleen fast-forward), pakket opnieuw, vor apply, vor check
vor update --terug        # terug naar de versie van vóór de laatste update
```

Gewijzigde en nieuwe systemd-units installeert `vor update` zelf (`vor units`, met `sudo -n`; de gebruiker `vor` heeft daarvoor
sudo zonder wachtwoord nodig) en herstart alleen wat al draaide. Zonder sudo toont het de commando's. Meldt
`vor update` dat nginx is gewijzigd, voer dan als root het commando uit dat erbij staat.

## Rapportage

Sluit af met:

```
Vör geïnstalleerd
- LXC: <VMID> op <node>, IP <ip>, template <naam>
- Stap 6 (geheugentest): geslaagd / mislukt (+ melding)
- vor check --deep: <aantal problemen>
- Beheerpagina: http://<ip>:8080 (401 zonder wachtwoord: ja/nee)
- Slaapfase-timer: volgende run <tijd>
- Back-up: ingesteld / nog niet
- Open punten: <lijst>
```

## Als iets misgaat

| Probleem | Oplossing |
| --- | --- |
| `pct exec ... getent` blijft falen | Geen internet in de LXC: controleer bridge, VLAN en DHCP. |
| NodeSource-script faalt op Debian 13 | `apt-get install -y nodejs npm` (Debian-pakket) en stap 3 opnieuw. |
| `claude mcp list`: "Pending approval" | Stap 5 opnieuw, en de vraag over `.mcp.json` met ja beantwoorden. |
| Geen `zoek`-regel in het logboek | Meld het; niet zelf `settings.json` of `.mcp.json` aanpassen. |
| nginx geeft 403 | Het IP van de gebruiker valt buiten `LAN`; pas `/etc/nginx/sites-available/vor` aan. |
| nginx geeft 500 | `/etc/nginx/vor.htpasswd` ontbreekt of is niet leesbaar voor www-data (stap 7). |
