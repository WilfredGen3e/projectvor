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
install -d -m 750 /etc/vor
install -d -o vor -g www-data -m 750 /var/www/vor

cat <<'EOF'

Basis staat. Verder als gebruiker vor:

  su - vor
  npm install --prefix ~/.local -g @anthropic-ai/claude-code   # Claude Code
  curl -fsSL https://bun.sh/install | bash                       # nodig voor de Telegram-plugin
  ~/.local/bin/claude setup-token                                 # inloggen met je abonnement

Dan de repo clonen naar ~/vor en server/ installeren (zie README).
EOF
