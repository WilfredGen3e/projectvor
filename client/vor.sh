#!/usr/bin/env bash
# The `vor` command on your own Mac or Linux computer: type `vor` and you talk to your Vör.
# `vor -c` continues the previous conversation. The connection is SSH; the name `vor` is in ~/.ssh/config.
set -euo pipefail
options=""
for a in "$@"; do options+=" $(printf '%q' "$a")"; done
tty=-T; [[ -t 0 && -t 1 ]] && tty=-t
exec ssh $tty -o LogLevel=ERROR "${VOR_HOST:-vor}" ".local/bin/vor chat$options"
