#!/usr/bin/env bash
# SubagentStop hook: a subagent has finished; frees its place and books the run (F-48).
# Exit 2 (with a message on stderr) refuses the call; on any other problem the call goes ahead.
VOR="$(command -v vor 2>/dev/null)"
[[ -z "$VOR" && -x "$HOME/.local/bin/vor" ]] && VOR="$HOME/.local/bin/vor"
[[ -z "$VOR" ]] && exit 0
exec "$VOR" subagent done
