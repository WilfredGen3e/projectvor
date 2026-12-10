#!/usr/bin/env bash
# Het `vor`-commando op je eigen Mac of Linux-computer: typ `vor` en je praat met je Vör.
# `vor -c` gaat verder met het vorige gesprek. De verbinding is SSH; de naam `vor` staat in ~/.ssh/config.
set -euo pipefail
opties=""
for a in "$@"; do opties+=" $(printf '%q' "$a")"; done
tty=-T; [[ -t 0 && -t 1 ]] && tty=-t
exec ssh $tty -o LogLevel=ERROR "${VOR_HOST:-vor}" ".local/bin/vor praat$opties"
