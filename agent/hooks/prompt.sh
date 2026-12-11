#!/usr/bin/env bash
# UserPromptSubmit hook: puts the memory that fits this message into the same turn (F-31, ADR 0008).
# What this hook writes to stdout reaches Claude as context. The hook must never block a message:
# on any error it does nothing and ends with exit 0.
#
# `vor-hook` sits next to `vor` (in the Python environment). On an older installation only `vor` is in ~/.local/bin;
# then we look via the symlink of `vor`.
HOOK="$(command -v vor-hook 2>/dev/null)"
if [[ -z "$HOOK" ]] && VOR="$(command -v vor 2>/dev/null)"; then
  CAND="$(dirname "$(readlink -f "$VOR")")/vor-hook"
  [[ -x "$CAND" ]] && HOOK="$CAND"
fi
[[ -n "$HOOK" ]] && "$HOOK" 2>/dev/null
exit 0
