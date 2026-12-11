#!/usr/bin/env bash
# Installeer Vör op een Linux-machine of LXC (ook WSL2 met systemd). Draai als root:
#
#   curl -fsSL https://github.com/WilfredGen3e/projectvor/releases/latest/download/get-vor.sh | sudo bash
#
# Wat het doet, in deze volgorde:
#   1. controleert alles wat nodig is; ontbreekt er iets, dan verandert er niets;
#   2. maakt de gebruiker `vor` en zijn mappen (bestaande mappen blijven zoals ze zijn);
#   3. haalt precies de release-versie op (de commit wordt gecontroleerd) en installeert;
#   4. start de instelwizard, zet de timers aan en zegt wat je nog zelf doet (inloggen bij Claude).
# Nog eens draaien is veilig. Het geeft de gebruiker `vor` geen sudo-rechten.
set -euo pipefail

VERSIE="__VERSIE__"   # ingevuld door de release
COMMIT="__COMMIT__"
REPO_URL="${VOR_REPO_URL:-https://github.com/WilfredGen3e/projectvor.git}"
GEBRUIKER=vor
THUIS=/home/vor
MAP="$THUIS/vor"

zeg() { printf '%s\n' "$*"; }
stop() { printf '✗ %s\n' "$*" >&2; exit 1; }

# Het pad hier zelf zetten: niet elk systeem neemt ~/.local/bin vanzelf mee.
als_vor() { runuser -l "$GEBRUIKER" -c "export PATH=\"\$HOME/.local/bin:\$PATH\"; $1"; }

controleer() {
  [[ "$(uname -s)" == "Linux" ]] || stop "Vör draait op Linux (op Windows: in WSL2)."
  [[ $EUID -eq 0 ]] || stop "Draai dit als root:  curl -fsSL <adres> | sudo bash"
  [[ -d /run/systemd/system ]] || stop "Geen systemd. Vör heeft systemd nodig voor de brug en de timers.
  In WSL2: zet in /etc/wsl.conf  [boot]  systemd=true  en start WSL opnieuw (wsl --shutdown)."
  local ontbreekt=()
  command -v git >/dev/null || ontbreekt+=(git)
  command -v curl >/dev/null || ontbreekt+=(curl)
  command -v python3 >/dev/null || ontbreekt+=(python3)
  command -v runuser >/dev/null || ontbreekt+=(util-linux)
  if command -v python3 >/dev/null; then
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || stop "Python 3.11 of nieuwer nodig."
    python3 -c 'import venv, ensurepip' 2>/dev/null || ontbreekt+=(python3-venv)
  fi
  [[ ${#ontbreekt[@]} -eq 0 ]] || stop "Eerst installeren:  apt-get install -y ${ontbreekt[*]}"
  if [[ "$VERSIE" == __*__ ]]; then
    [[ -n "${VOR_REF:-}" ]] || stop "Dit is het sjabloon uit de repo; gebruik het script van een release (of zet VOR_REF)."
    VERSIE="$VOR_REF"; COMMIT="$VOR_REF"
  fi
}

maak_gebruiker_en_mappen() {
  if ! id "$GEBRUIKER" >/dev/null 2>&1; then
    useradd --create-home --home-dir "$THUIS" --shell /bin/bash "$GEBRUIKER"
    zeg "✓ gebruiker $GEBRUIKER gemaakt"
  fi
  [[ "$(getent passwd "$GEBRUIKER" | cut -d: -f6)" == "$THUIS" ]] || stop "De gebruiker $GEBRUIKER bestaat met een andere thuismap dan $THUIS."
  local pad rechten
  for regel in /etc/vor:700 /var/lib/vor:750 /srv/vor-brain:700 /var/www/vor:750; do
    pad="${regel%:*}"; rechten="${regel#*:}"
    [[ -d "$pad" ]] || install -d -m "$rechten" -o "$GEBRUIKER" -g "$GEBRUIKER" "$pad"
  done
  getent group www-data >/dev/null && chgrp www-data /var/www/vor || true   # nginx mag de beheerpagina lezen
  # Ook voor wie zelf inlogt als vor. Bash leest .bash_profile of .bash_login in plaats van .profile als die bestaan.
  local profiel
  for profiel in .profile .bash_profile .bash_login; do
    [[ "$profiel" == .profile || -f "$THUIS/$profiel" ]] || continue
    grep -qs 'pad voor vor' "$THUIS/$profiel" && continue
    echo 'export PATH="$HOME/.local/bin:$PATH"  # pad voor vor' >> "$THUIS/$profiel"
    chown "$GEBRUIKER:$GEBRUIKER" "$THUIS/$profiel"
  done
}

haal_op() {
  if [[ -d "$MAP/.git" ]]; then
    zeg "✓ $MAP bestaat al; die versie blijft (bijwerken doe je met: vor update)"
  else
    als_vor "git clone -q '$REPO_URL' '$MAP'"
    als_vor "cd '$MAP' && git checkout -q -B main '$COMMIT' && git branch -q --set-upstream-to=origin/main main"
    [[ "$(als_vor "git -C '$MAP' rev-parse HEAD")" == "$(als_vor "git -C '$MAP' rev-parse '$COMMIT^{commit}'")" ]] \
      || stop "De opgehaalde versie klopt niet met de release ($COMMIT)."
    zeg "✓ Vör $VERSIE opgehaald"
  fi
  als_vor "cd '$MAP' && VOR_NO_WIZARD=1 ./install.sh >/dev/null"
  zeg "✓ geïnstalleerd"
}

stel_in() {
  if [[ -f "$MAP/vor.yaml" ]]; then
    als_vor "vor apply >/dev/null"
    zeg "✓ bestaande instellingen toegepast"
  elif [[ -z "${VOR_NOT_INTERACTIVE:-}" ]] && { : </dev/tty; } 2>/dev/null; then
    als_vor "vor setup" </dev/tty || zeg "! De wizard is niet afgerond; draai later als $GEBRUIKER: vor setup"
  elif [[ -n "${VOR_NAME:-}" ]]; then   # zonder vragen, bijvoorbeeld in een script
    als_vor "vor setup --non-interactive --naam $(printf '%q' "$VOR_NAME")" || zeg "! Instellen is mislukt"
  else
    zeg "! Geen toetsenbord om vragen te stellen (zet eventueel VOR_NAME)."
  fi
}

zet_diensten_aan() {
  local f naam
  for f in "$MAP"/deploy/systemd/vor-*.service "$MAP"/deploy/systemd/vor-*.timer "$THUIS"/runtime/systemd/vor-*.timer; do
    [[ -f "$f" ]] && install -m 644 "$f" "/etc/systemd/system/$(basename "$f")"
  done
  systemctl daemon-reload
  for f in /etc/systemd/system/vor-*.timer; do
    naam="$(basename "$f")"
    systemctl enable -q --now "$naam" && zeg "✓ $naam"
  done
  if grep -qs '^TELEGRAM_BOT_TOKEN=.\+' /etc/vor/vor.env; then
    systemctl enable -q --now vor-bridge.service && zeg "✓ vor-bridge.service (Telegram)"
  fi
}

main() {
  controleer
  maak_gebruiker_en_mappen
  haal_op
  stel_in
  if [[ ! -f "$MAP/vor.yaml" ]]; then
    zeg ""
    zeg "Nog niet klaar: Vör is niet ingesteld. Draai als $GEBRUIKER  vor setup  en daarna dit script nog een keer."
    exit 1
  fi
  zet_diensten_aan
  zeg ""
  zeg "Klaar. Nog zelf doen:"
  if ! als_vor 'command -v claude >/dev/null || test -x "$HOME/.local/bin/claude"'; then
    zeg "  1. Claude Code installeren:  su - $GEBRUIKER -c 'curl -fsSL https://claude.ai/install.sh | bash'"
  fi
  zeg "  • Inloggen en de werkmap vertrouwen:  su - $GEBRUIKER, dan  cd ~/runtime && claude   (daarna /exit)"
  zeg "  • Controleren:  su - $GEBRUIKER -c 'vor check'"
  zeg "  • Optioneel, zodat 'vor update' ook diensten bijwerkt: geef $GEBRUIKER sudo zonder wachtwoord (jouw keuze)."
}

# Alles staat in functies en wordt pas hier aangeroepen: een half gedownload script voert niets uit.
main "$@"
