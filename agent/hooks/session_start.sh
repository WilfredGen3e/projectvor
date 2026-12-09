#!/usr/bin/env bash
# SessionStart-hook: zet de geheugenindex in de context van een nieuwe sessie.
# Wat deze hook op stdout schrijft, krijgt Claude als context mee.
#
# Met VOR_KADERS (een beperkt profiel, ADR 0007) komt de index uit `vor index-tekst`, alleen met die kaders;
# het volledige INDEX.md bevat titels uit alle kaders en wordt dan nooit gelezen.
set -euo pipefail

BRAIN="${VOR_BRAIN:-/srv/vor-brain}"
INDEX="$BRAIN/INDEX.md"

if [[ -n "${VOR_KADERS+x}" ]]; then
  echo "## Geheugenindex van Vör"
  # Harde grens zodat de startcontext klein blijft (spec: CLAUDE.md + INDEX.md samen circa 8 kB).
  vor index-tekst 2>/dev/null | head -c 6000 || echo "Geheugenindex niet beschikbaar."
elif [[ -f "$INDEX" ]]; then
  echo "## Geheugenindex van Vör"
  head -c 6000 "$INDEX"
else
  echo "Geheugenindex nog niet aanwezig ($INDEX)."
fi
