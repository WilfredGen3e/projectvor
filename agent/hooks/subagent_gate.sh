#!/usr/bin/env bash
# PreToolUse hook for the `Agent` tool: at most three subagents at once and not above the background budget (F-48).
# Exit 2 (with a message on stderr) refuses the call; on any other problem the call goes ahead.
VOR="$(command -v vor 2>/dev/null)"
[[ -z "$VOR" && -x "$HOME/.local/bin/vor" ]] && VOR="$HOME/.local/bin/vor"
[[ -z "$VOR" ]] && exit 0
exec "$VOR" subagent gate
