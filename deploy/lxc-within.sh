#!/usr/bin/env bash
# Run as root INSIDE the LXC "vor". Installs the base (phase 0).
# Logging in to Claude is something you do yourself afterwards as user "vor" (see below).
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends \
  ca-certificates curl git tmux python3 python3-venv unzip sqlite3 nginx apache2-utils

# Node.js LTS for Claude Code
curl -fsSL https://deb.nodesource.com/setup_lts.x | bash -
apt-get install -y nodejs

# Regular user without sudo
id vor &>/dev/null || useradd --create-home --shell /bin/bash vor

# Directories
install -d -o vor -g vor -m 700 /srv/vor-brain /var/lib/vor
# Secrets: only vor (and root) can reach them; `vor setup` writes vor.env here with permissions 600.
install -d -o vor -g vor -m 700 /etc/vor
# setgid: new files get group www-data, so nginx can read the admin page (permissions 640).
install -d -o vor -g www-data -m 2750 /var/www/vor

cat <<'EOF'

Base is in place. Continue as user vor:

  su - vor
  npm install --prefix ~/.local -g @anthropic-ai/claude-code   # Claude Code
  curl -fsSL https://bun.sh/install | bash                       # needed for the Telegram plugin

  git clone https://github.com/<your-account>/projectvor.git ~/vor
  cd ~/vor && ./install.sh                                         # installs and starts the wizard
  cd ~/runtime && claude          # once: log in, trust the directory, approve the MCP server vor

Then, as root, switch on the sleep phase (vor-agent only in phase 2, with Telegram):

  cp ~vor/vor/deploy/systemd/vor-*.{service,timer} /etc/systemd/system/
  systemctl daemon-reload && systemctl enable --now vor-sleep-phase.timer
EOF
