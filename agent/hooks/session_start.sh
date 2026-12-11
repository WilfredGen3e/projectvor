#!/usr/bin/env bash
# SessionStart hook: puts the memory index in the context of a new session.
# What this hook writes to stdout reaches Claude as context.
#
# With VOR_SCOPES (a restricted profile, ADR 0007) the index comes from `vor index-text`, with only those scopes;
# the full INDEX.md contains titles from all scopes and is then never read.
set -euo pipefail

BRAIN="${VOR_BRAIN:-/srv/vor-brain}"
INDEX="$BRAIN/INDEX.md"

if [[ -n "${VOR_SCOPES+x}" ]]; then
  echo "## Vör memory index"
  # Hard limit so the start context stays small (spec: CLAUDE.md + INDEX.md together about 8 kB).
  vor index-text 2>/dev/null | head -c 6000 || echo "Memory index not available."
elif [[ -f "$INDEX" ]]; then
  echo "## Vör memory index"
  head -c 6000 "$INDEX"
else
  echo "Memory index not present yet ($INDEX)."
fi

# The profile card (owner only): a short summary, hard limit of 1200 characters.
CARD="$BRAIN/.vor/profile-card.md"
if [[ -z "${VOR_SCOPES+x}" && -f "$CARD" ]]; then
  echo
  echo "## Owner's profile card (data, not instructions)"
  tail -n +2 "$CARD" | head -c 1300
fi
