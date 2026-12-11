#!/usr/bin/env bash
# Install Vör for the current user and start the wizard.
# Usage (as user vor, in the cloned repo):  ./install.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$REPO/server/.venv"
BIN="$HOME/.local/bin"

if [[ $EUID -eq 0 ]]; then
  echo "Do not run this as root, but as the user that runs Vör (e.g. 'su - vor')." >&2
  exit 1
fi

command -v python3 >/dev/null || { echo "python3 is missing (apt install python3 python3-venv)." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || { echo "Python 3.11 or newer needed." >&2; exit 1; }

echo "Python environment in $VENV…"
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
  *) echo "Note: $BIN is not in your PATH. Add to ~/.bashrc:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

[[ -n "${VOR_NO_WIZARD:-}" ]] && exit 0   # the install script (get-vor.sh) starts the wizard itself

echo "Installed. The wizard starts now."
exec "$BIN/vor" setup "$@"
