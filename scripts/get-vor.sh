#!/usr/bin/env bash
# Install Vör on a Linux machine or LXC (also WSL2 with systemd). Run as root:
#
#   curl -fsSL https://github.com/WilfredGen3e/projectvor/releases/latest/download/get-vor.sh | sudo bash
#
# What it does, in this order:
#   1. checks everything that is needed; if something is missing, nothing changes;
#   2. creates the user `vor` and its directories (existing directories stay as they are);
#   3. fetches exactly the release version (the commit is verified) and installs it;
#   4. starts the setup wizard, switches on the timers and says what you still do yourself (log in to Claude).
# Running it again is safe. It gives the user `vor` no sudo rights.
set -euo pipefail

VERSION="__VERSION__"   # filled in by the release
COMMIT="__COMMIT__"
REPO_URL="${VOR_REPO_URL:-https://github.com/WilfredGen3e/projectvor.git}"
USER_NAME=vor
HOME_DIR=/home/vor
DIR="$HOME_DIR/vor"

say() { printf '%s\n' "$*"; }
die() { printf '✗ %s\n' "$*" >&2; exit 1; }

# Set the path here ourselves: not every system includes ~/.local/bin by itself.
as_vor() { runuser -l "$USER_NAME" -c "export PATH=\"\$HOME/.local/bin:\$PATH\"; $1"; }

check() {
  [[ "$(uname -s)" == "Linux" ]] || die "Vör runs on Linux (on Windows: in WSL2)."
  [[ $EUID -eq 0 ]] || die "Run this as root:  curl -fsSL <address> | sudo bash"
  [[ -d /run/systemd/system ]] || die "No systemd. Vör needs systemd for the bridge and the timers.
  In WSL2: set in /etc/wsl.conf  [boot]  systemd=true  and restart WSL (wsl --shutdown)."
  local missing=()
  command -v git >/dev/null || missing+=(git)
  command -v curl >/dev/null || missing+=(curl)
  command -v python3 >/dev/null || missing+=(python3)
  command -v runuser >/dev/null || missing+=(util-linux)
  if command -v python3 >/dev/null; then
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Python 3.11 or newer needed."
    python3 -c 'import venv, ensurepip' 2>/dev/null || missing+=(python3-venv)
  fi
  [[ ${#missing[@]} -eq 0 ]] || die "Install first:  apt-get install -y ${missing[*]}"
  if [[ "$VERSION" == __*__ ]]; then
    [[ -n "${VOR_REF:-}" ]] || die "This is the template from the repo; use the script from a release (or set VOR_REF)."
    VERSION="$VOR_REF"; COMMIT="$VOR_REF"
  fi
}

create_user_and_dirs() {
  if ! id "$USER_NAME" >/dev/null 2>&1; then
    useradd --create-home --home-dir "$HOME_DIR" --shell /bin/bash "$USER_NAME"
    say "✓ user $USER_NAME created"
  fi
  [[ "$(getent passwd "$USER_NAME" | cut -d: -f6)" == "$HOME_DIR" ]] || die "The user $USER_NAME exists with a different home directory than $HOME_DIR."
  local path perms
  for entry in /etc/vor:700 /var/lib/vor:750 /srv/vor-brain:700 /var/www/vor:750; do
    path="${entry%:*}"; perms="${entry#*:}"
    [[ -d "$path" ]] || install -d -m "$perms" -o "$USER_NAME" -g "$USER_NAME" "$path"
  done
  getent group www-data >/dev/null && chgrp www-data /var/www/vor || true   # nginx may read the admin page
  # Also for whoever logs in as vor themselves. Bash reads .bash_profile or .bash_login instead of .profile if those exist.
  local profile_file
  for profile_file in .profile .bash_profile .bash_login; do
    [[ "$profile_file" == .profile || -f "$HOME_DIR/$profile_file" ]] || continue
    grep -qs 'path for vor' "$HOME_DIR/$profile_file" && continue
    echo 'export PATH="$HOME/.local/bin:$PATH"  # path for vor' >> "$HOME_DIR/$profile_file"
    chown "$USER_NAME:$USER_NAME" "$HOME_DIR/$profile_file"
  done
}

fetch() {
  if [[ -d "$DIR/.git" ]]; then
    say "✓ $DIR already exists; that version stays (update with: vor update)"
  else
    as_vor "git clone -q '$REPO_URL' '$DIR'"
    as_vor "cd '$DIR' && git checkout -q -B main '$COMMIT' && git branch -q --set-upstream-to=origin/main main"
    [[ "$(as_vor "git -C '$DIR' rev-parse HEAD")" == "$(as_vor "git -C '$DIR' rev-parse '$COMMIT^{commit}'")" ]] \
      || die "The fetched version does not match the release ($COMMIT)."
    say "✓ Vör $VERSION fetched"
  fi
  as_vor "cd '$DIR' && VOR_NO_WIZARD=1 ./install.sh >/dev/null"
  say "✓ installed"
}

configure() {
  if [[ -f "$DIR/vor.yaml" ]]; then
    as_vor "vor apply >/dev/null"
    say "✓ existing settings applied"
  elif [[ -z "${VOR_NOT_INTERACTIVE:-}" ]] && { : </dev/tty; } 2>/dev/null; then
    as_vor "vor setup" </dev/tty || say "! The wizard was not finished; run later as $USER_NAME: vor setup"
  elif [[ -n "${VOR_NAME:-}" ]]; then   # without questions, for example in a script
    as_vor "vor setup --non-interactive --name $(printf '%q' "$VOR_NAME")" || say "! Setup failed"
  else
    say "! No keyboard to ask questions (optionally set VOR_NAME)."
  fi
}

enable_services() {
  local f name
  for f in "$DIR"/deploy/systemd/vor-*.service "$DIR"/deploy/systemd/vor-*.timer "$HOME_DIR"/runtime/systemd/vor-*.timer; do
    [[ -f "$f" ]] && install -m 644 "$f" "/etc/systemd/system/$(basename "$f")"
  done
  systemctl daemon-reload
  for f in /etc/systemd/system/vor-*.timer; do
    name="$(basename "$f")"
    systemctl enable -q --now "$name" && say "✓ $name"
  done
  if grep -qs '^TELEGRAM_BOT_TOKEN=.\+' /etc/vor/vor.env; then
    systemctl enable -q --now vor-bridge.service && say "✓ vor-bridge.service (Telegram)"
  fi
}

main() {
  check
  create_user_and_dirs
  fetch
  configure
  if [[ ! -f "$DIR/vor.yaml" ]]; then
    say ""
    say "Not done yet: Vör is not configured. Run as $USER_NAME  vor setup  and then this script once more."
    exit 1
  fi
  enable_services
  say ""
  say "Done. Still to do yourself:"
  if ! as_vor 'command -v claude >/dev/null || test -x "$HOME/.local/bin/claude"'; then
    say "  1. Install Claude Code:  su - $USER_NAME -c 'curl -fsSL https://claude.ai/install.sh | bash'"
  fi
  say "  • Log in and trust the workdir:  su - $USER_NAME, then  cd ~/runtime && claude   (then /exit)"
  say "  • Check:  su - $USER_NAME -c 'vor check'"
  say "  • Optional, so that 'vor update' also updates services: give $USER_NAME passwordless sudo (your choice)."
}

# Everything is in functions and only called here: a half-downloaded script runs nothing.
main "$@"
