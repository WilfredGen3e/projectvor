# Installation in a Proxmox LXC (runbook)

This document is written so that a **Claude session with shell access to a Proxmox node** (for example
Claude in Home Assistant with SSH to the node) can carry out the installation from start to end. A human can
simply follow it too.

## Assignment for the executing Claude

You install Vör in a new, unprivileged LXC on a Proxmox node. Work through the steps below in order.
Keep to these rules:

1. **Before you start** ask the user for the values in "What you need", and show step 0 before you create
   anything. Create nothing without approval.
2. **A step with 👤 is done by the user** (logging in, choosing a password). Stop there, explain in one sentence what
   the user has to do, and wait until they say "done".
3. **After every step: check.** Run the check that belongs to the step. If it fails, stop and report
   the error message literally; try no detours that carry out the step differently than described.
4. **Never** show, store or put passwords, tokens or credentials in commands. Delete nothing
   except what you made yourself in this session, and then only after approval.
5. **If something already exists** (an LXC with the same ID, a file): stop and ask what the user wants.
6. Report at the end with the block from "Report".

## What you need

| Value | Example | How to find |
| --- | --- | --- |
| `VMID` | `210` | Free ID: `pct list` and `qm list` |
| `STORAGE` | `local-lvm` | `pvesm status` (type lvmthin, zfspool or dir, with room for 20 GB) |
| `BRIDGE` | `vmbr0` | `ip -br link \| grep vmbr` |
| `VLAN` | empty or `30` | Ask the user |
| `LAN` | `192.168.1.0/24` | Ask the user: from which network the admin page may be reachable |
| `NAME` | first name | Ask the user: how Vör addresses them |

All commands below run **as root on the Proxmox node**, unless stated otherwise. Put the values
in the shell first:

```bash
VMID=210; STORAGE=local-lvm; BRIDGE=vmbr0; VLAN=""; LAN="192.168.1.0/24"; NAME="Alex"
```

## Step 0 — Check beforehand

```bash
pveversion
pct status "$VMID" 2>/dev/null && echo "WARNING: $VMID already exists"
pvesm status
pveam update >/dev/null && pveam available --section system | grep -E 'debian-1[23]-standard'
```

Choose the newest `debian-13-standard` (or `debian-12-standard` if 13 is not there) and download it if it
is not yet local:

```bash
pveam list local | grep -E 'debian-1[23]-standard' || pveam download local <template name>
TEMPLATE="local:vztmpl/<template name>"
```

**Check:** `pveam list local` shows the template; `$VMID` is free.

## Step 1 — Repo on the node

```bash
command -v git >/dev/null || apt-get install -y git
if [ -d /root/projectvor ]; then git -C /root/projectvor pull --ff-only; \
else git clone https://github.com/WilfredGen3e/projectvor.git /root/projectvor; fi
cd /root/projectvor
```

**Check:** `ls deploy/lxc-setup.sh deploy/lxc-within.sh` exists.

## Step 2 — Create the LXC

```bash
VMID="$VMID" STORAGE="$STORAGE" BRIDGE="$BRIDGE" VLAN="$VLAN" TEMPLATE="$TEMPLATE" bash deploy/lxc-setup.sh
pct exec "$VMID" -- bash -c 'for i in $(seq 1 30); do getent hosts deb.debian.org >/dev/null && exit 0; sleep 2; done; exit 1'
```

Unprivileged, 2 vCPU, 2 GB RAM, 20 GB disk, DHCP, Proxmox firewall on at the network card.

**Check:** `pct status "$VMID"` gives `running` and the second command ends without error (internet works).
Note the IP address: `pct exec "$VMID" -- hostname -I`.

## Step 3 — Base in the container

```bash
pct push "$VMID" deploy/lxc-within.sh /root/lxc-within.sh
pct exec "$VMID" -- bash /root/lxc-within.sh
```

Installs git, Python, Node.js, tmux, sqlite, nginx; creates the user `vor` (without sudo) and the directories
`/srv/vor-brain`, `/etc/vor`, `/var/lib/vor` and `/var/www/vor`.

**Check:** `pct exec "$VMID" -- bash -c 'id vor && node --version && python3 --version'`.

## Step 4 — Claude Code, bun and Vör (as user vor)

```bash
pct exec "$VMID" -- su - vor -c '
  set -e
  grep -q "bun/bin" ~/.profile || echo "export PATH=\"\$HOME/.local/bin:\$HOME/.bun/bin:\$PATH\"" >> ~/.profile
  export PATH="$HOME/.local/bin:$HOME/.bun/bin:$PATH"
  npm install --prefix ~/.local -g @anthropic-ai/claude-code
  curl -fsSL https://bun.sh/install | bash
  [ -d ~/vor ] || git clone https://github.com/WilfredGen3e/projectvor.git ~/vor
'
pct exec "$VMID" -- su - vor -c "cd ~/vor && ./install.sh --non-interactive --name '$NAME'"
```

`install.sh` makes the Python environment, puts `vor`, `vor-mcp`, `vor-hook`, `vor-notification` and `vor-night` in `~/.local/bin`
and runs the wizard without questions: brain in `/srv/vor-brain`, workdir in `/home/vor/runtime`, Telegram off.

**Check:** `pct exec "$VMID" -- su - vor -c 'vor check'`. Verwacht: vor.yaml, runtime en brain `✓`;
"claude-login" is not tested here yet; services may give `!`.

## Step 5 — 👤 Log in to Claude (the user)

The user opens a shell in the container and starts Claude once in Vör's workdir:

```bash
pct enter <VMID>
su - vor
cd ~/runtime && claude
```

1. Log in with the **Claude subscription** (not with an API key); open the link in a browser and paste the code
   back.
2. The question whether the directory may be trusted: **yes**.
3. The question to approve the MCP server `vor` from `.mcp.json`: **yes**.
4. Quit with `/exit`, then `exit` twice.

Wait until the user says "done".

## Step 6 — The real test: does Claude use the memory?

```bash
pct exec "$VMID" -- su - vor -c 'cd ~/runtime && claude mcp list'
pct exec "$VMID" -- su - vor -c 'cd ~/runtime && claude -p --model haiku \
  "Call the MCP tool search with query \"installtest\" and answer only with the number from the field count."'
pct exec "$VMID" -- su - vor -c 'vor check --deep'
pct exec "$VMID" -- su - vor -c 'tail -n 3 /srv/vor-brain/.vor/log/*.jsonl'
```

**Check:**

- `claude mcp list` shows `vor` as connected (not "Pending approval").
- The second command answers `0`.
- `vor check --deep` gives `✓ claude-login`.
- The log contains a line with `"action": "search"` and `"query": "installtest"`. **This is the proof that
  Claude Code in the workdir uses the memory server.** If that line is missing, stop and report it.

## Step 7 — Admin page (nginx)

Adjust the allowed network and switch the site on:

```bash
pct exec "$VMID" -- bash -c "
  set -e
  sed 's#allow 192.168.0.0/16;#allow $LAN;#' /home/vor/vor/deploy/nginx/vor.conf > /etc/nginx/sites-available/vor
  ln -sf /etc/nginx/sites-available/vor /etc/nginx/sites-enabled/vor
"
```

👤 The user chooses a password for the admin page:

```bash
pct exec <VMID> -- htpasswd -c /etc/nginx/vor.htpasswd admin
```

Then:

```bash
pct exec "$VMID" -- bash -c 'chown root:www-data /etc/nginx/vor.htpasswd && chmod 640 /etc/nginx/vor.htpasswd && nginx -t && systemctl reload nginx'
pct exec "$VMID" -- su - vor -c 'vor-night'
```

**Check:** `pct exec "$VMID" -- curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/` geeft `401`
(password asked), and `ls /var/www/vor/index.html /var/www/vor/export/` in the container shows the page
and one export. The user opens `http://<IP>:8080` in the browser.

## Step 8 — Services: sleep phase, watch, briefing and Telegram

As user `vor` in the container (passwordless sudo needed; otherwise it shows the commands):

```bash
vor units    # installs the systemd units and switches new timers on
```

Those are: the sleep phase (03:00, with the learning loop), the watch (every two minutes), the morning briefing and the evening question
(times from `vor.yaml`): `vor-sleep-phase.timer`, `vor-watch.timer`, `vor-task-run.timer`, `vor-briefing.timer`, `vor-evening-question.timer`.

Telegram runs via `vor-bridge.service` (ADR 0007): make a bot at @BotFather, put `TELEGRAM_BOT_TOKEN` and
`TELEGRAM_CHAT_ID` in `/etc/vor/vor.env` and switch the service on:

```bash
sudo systemctl enable --now vor-bridge.service
```

Link extra chats with `vor profile link <profile>` (see `vor profile --help`). If you still had the old
`vor-agent.service` or the Telegram plugin: switch them off (`sudo systemctl disable --now vor-agent.service` and
`claude plugin disable telegram@claude-plugins-official`), a bot has one reader. See with `claude plugin list` whether
other plugins load along, also synchronised ones: they cost context in every session.

**Check:** `vor check` and `systemctl list-timers 'vor-*'`.

### Commands for the owner in Telegram (only in the private chat)

| Command | What it does |
| --- | --- |
| `/stop`, `/resume`, `/new` | pause, resume, new conversation |
| `/skills`, `/view <name>`, `/approve <name>`, `/archive <name>`, `/undo` | self-made and adopted skills |
| `/agents`, `/agent-view <name>`, `/agent-approve <name>`, `/agent-archive <name>` | proposed specialists |
| `/card`, `/card clear` | the profile card |
| `/link <profile>`, `/yes <code>`, `/no` | link a chat |

## Step 9 — Backup (recommended)

Put the LXC in an existing Proxmox backup job (Datacenter → Backup), daily. This is the only copy
of the memory outside the container (ADR 0002). Only do this after the user's approval.

## Updating later

As user `vor` in the container:

```bash
vor update --check   # only look (also happens every night; visible on the admin page)
vor update                # update: git pull (fast-forward only), package again, migrate, vor apply, vor check
vor update --back         # back to the version from before the last update
```

Changed and new systemd units are installed by `vor update` itself (`vor units`, with `sudo -n`; the user `vor` needs
passwordless sudo for that) and it only restarts what was already running. Units that still have an old Dutch name
(`vor-brug.service`, `vor-slaapfase.timer`, ...) are removed and replaced by the English ones (ADR 0013). Without sudo it shows the commands. If
`vor update` reports that nginx has changed, run the command shown with it as root.

## Report

End with:

```
Vör installed
- LXC: <VMID> on <node>, IP <ip>, template <name>
- Step 6 (memory test): passed / failed (+ message)
- vor check --deep: <number of problems>
- Admin page: http://<ip>:8080 (401 without password: yes/no)
- Sleep phase timer: next run <time>
- Backup: set up / not yet
- Open points: <list>
```

## If something goes wrong

| Problem | Solution |
| --- | --- |
| `pct exec ... getent` blijft falen | No internet in the LXC: check bridge, VLAN and DHCP. |
| NodeSource-script faalt op Debian 13 | `apt-get install -y nodejs npm` (Debian package) and step 3 again. |
| `claude mcp list`: "Pending approval" | Step 5 again, and answer the question about `.mcp.json` with yes. |
| No `search` line in the log | Report it; do not change `settings.json` or `.mcp.json` yourself. |
| nginx gives 403 | The user's IP is outside `LAN`; adjust `/etc/nginx/sites-available/vor`. |
| nginx gives 500 | `/etc/nginx/vor.htpasswd` is missing or not readable by www-data (step 7). |
