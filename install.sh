#!/usr/bin/env bash
# Installeer Vör voor de huidige gebruiker en start de wizard.
# Gebruik (als gebruiker vor, in de gecloonde repo):  ./install.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$REPO/server/.venv"
BIN="$HOME/.local/bin"

if [[ $EUID -eq 0 ]]; then
  echo "Draai dit niet als root, maar als de gebruiker die Vör draait (bijv. 'su - vor')." >&2
  exit 1
fi

command -v python3 >/dev/null || { echo "python3 ontbreekt (apt install python3 python3-venv)." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || { echo "Python 3.11 of nieuwer nodig." >&2; exit 1; }

echo "Python-omgeving in $VENV…"
[[ -d "$VENV" ]] || python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -e "$REPO/server"

mkdir -p "$BIN"
ln -sf "$VENV/bin/vor" "$BIN/vor"
ln -sf "$VENV/bin/vor-mcp" "$BIN/vor-mcp"
ln -sf "$VENV/bin/vor-hook" "$BIN/vor-hook"
ln -sf "$REPO/scripts/vor-notification" "$BIN/vor-notification"
ln -sf "$REPO/scripts/vor-night" "$BIN/vor-night"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Let op: $BIN staat niet in je PATH. Voeg toe aan ~/.bashrc:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

[[ -n "${VOR_NO_WIZARD:-}" ]] && exit 0   # het installatiescript (get-vor.sh) start de wizard zelf

echo "Geïnstalleerd. De wizard start nu."
exec "$BIN/vor" setup "$@"
