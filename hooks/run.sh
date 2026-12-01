#!/bin/sh
# Starts a hook. /bin/sh only, so it works with no Python at all, and it never wakes macOS's developer-tools
# installer (on a Mac without the Command Line Tools, /usr/bin/python3 is a stub that opens an install dialog).
#   $FLOW_CORE_HOME/hooks.off exists  ->  nothing runs (tier 0: the plain files are loaded by CLAUDE.md instead)
#   else the home's own venv python (uv or python3.12 -m venv), else a python3 that really exists, else nothing.
H="${FLOW_CORE_HOME:-$HOME/.flow-core}"
[ -e "$H/hooks.off" ] && exit 0
PY="$H/venv/bin/python3"
if [ ! -x "$PY" ]; then
  PY=$(command -v python3) || exit 0
  if [ "$PY" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then
    exit 0
  fi
fi
exec "$PY" "$(dirname "$0")/../core/hook.py" "$@"
