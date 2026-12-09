#!/usr/bin/env bash
# UserPromptSubmit-hook: zet het geheugen dat bij dit bericht past in dezelfde beurt (F-31, ADR 0008).
# Wat deze hook op stdout schrijft, krijgt Claude als context mee. De hook mag nooit een bericht blokkeren:
# bij elke fout doet hij niets en eindigt hij met exit 0.
#
# `vor-hook` staat naast `vor` (in de Python-omgeving). Bij een oudere installatie staat alleen `vor` in ~/.local/bin;
# dan zoeken we via de symlink van `vor`.
HOOK="$(command -v vor-hook 2>/dev/null)"
if [[ -z "$HOOK" ]] && VOR="$(command -v vor 2>/dev/null)"; then
  CAND="$(dirname "$(readlink -f "$VOR")")/vor-hook"
  [[ -x "$CAND" ]] && HOOK="$CAND"
fi
[[ -n "$HOOK" ]] && "$HOOK" 2>/dev/null
exit 0
