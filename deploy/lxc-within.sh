#!/usr/bin/env bash
# Draai als root BINNEN de LXC "vor". Installeert de basis (fase 0).
# Inloggen bij Claude doe je daarna zelf als gebruiker "vor" (zie onderaan).
set -euo pipefail

apt-get update
apt-get install -y --no-install-recommends \
  ca-certificates curl git tmux python3 python3-venv unzip sqlite3 nginx apache2-utils

# Node.js LTS voor Claude Code
curl -fsSL https://deb.nodesource.com/setup_lts.x | bash -
apt-get install -y nodejs

# Gewone gebruiker zonder sudo
id vor &>/dev/null || useradd --create-home --shell /bin/bash vor

# Mappen
install -d -o vor -g vor -m 700 /srv/vor-brain /var/lib/vor
# Geheimen: alleen vor (en root) mag erbij; `vor setup` schrijft hier vor.env met rechten 600.
install -d -o vor -g vor -m 700 /etc/vor
# setgid: nieuwe bestanden krijgen groep www-data, zodat nginx de beheerpagina kan lezen (rechten 640).
install -d -o vor -g www-data -m 2750 /var/www/vor

cat <<'EOF'

Basis staat. Verder als gebruiker vor:

  su - vor
  npm install --prefix ~/.local -g @anthropic-ai/claude-code   # Claude Code
  curl -fsSL https://bun.sh/install | bash                       # nodig voor de Telegram-plugin

  git clone https://github.com/<jouw-account>/projectvor.git ~/vor
  cd ~/vor && ./install.sh                                         # installeert en start de wizard
  cd ~/runtime && claude          # eenmalig: inloggen, map vertrouwen, MCP-server vor goedkeuren

Daarna als root de slaapfase aanzetten (vor-agent pas in fase 2, met Telegram):

  cp ~vor/vor/deploy/systemd/vor-*.{service,timer} /etc/systemd/system/
  systemctl daemon-reload && systemctl enable --now vor-sleep-phase.timer
EOF
