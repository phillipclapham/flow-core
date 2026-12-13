#!/bin/sh
# For a skill in a session with no `[core]` line. Prints `tier 0`, or `core: <command>` (tier 1, hooks off or silent).
# Tier 0 needs both of its marks: hooks.off in the home in use, and the block that loads the plain files, which loads them
# from ~/.flow-core only. A tier-1 install whose hooks were paused by hand, there or in a moved home, lacks one of them.
H="${FLOW_CORE_HOME:-$HOME/.flow-core}"
R="$(cd "$(dirname "$0")/.." && pwd)"
if [ -e "$H/hooks.off" ] && [ "$H" -ef "$HOME/.flow-core" ] && grep -qs 'flow-core tier 0 begin' "$HOME/.claude/CLAUDE.md"; then
  echo "tier 0"
  exit 0
fi
P=python3
for d in "$R" "$H"; do [ -x "$d/venv/bin/python3" ] && P="$d/venv/bin/python3"; done      # the home's own wins
echo "core: \"$P\" \"$R/core/cli.py\""
