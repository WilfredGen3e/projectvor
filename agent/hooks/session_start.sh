#!/usr/bin/env bash
# SessionStart-hook: zet INDEX.md in de context van een nieuwe sessie.
# Wat deze hook op stdout schrijft, krijgt Claude als context mee.
set -euo pipefail

BRAIN="${VOR_BRAIN:-/srv/vor-brain}"
INDEX="$BRAIN/INDEX.md"

if [[ -f "$INDEX" ]]; then
  echo "## Geheugenindex van Vör"
  # Harde grens zodat de startcontext klein blijft (spec: CLAUDE.md + INDEX.md samen circa 8 kB).
  head -c 6000 "$INDEX"
else
  echo "Geheugenindex nog niet aanwezig ($INDEX)."
fi
