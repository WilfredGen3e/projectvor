#!/usr/bin/env bash
# SubagentStart hook: a subagent really started; its reservation becomes a running entry (F-48).
# Exit 2 (with a message on stderr) refuses the call; on any other problem the call goes ahead.
VOR="$(command -v vor 2>/dev/null)"
[[ -z "$VOR" && -x "$HOME/.local/bin/vor" ]] && VOR="$HOME/.local/bin/vor"
[[ -z "$VOR" ]] && exit 0
exec "$VOR" subagent start
