#!/usr/bin/env sh
# Priorscope installer for Linux and macOS.
#   ./install.sh            interactive: asks before installing anything
#   ./install.sh --yes      non-interactive (set PRIORSCOPE_ADMIN_USER / PRIORSCOPE_ADMIN_PASSWORD to create the admin)
#   ./install.sh --no-start install only
# Afterwards the command to run Priorscope, from any folder, is:   priorscope serve
set -eu
cd "$(dirname "$0")"
YES=0; START=1
for a in "$@"; do case "$a" in --yes|-y) YES=1;; --no-start) START=0;; esac; done

say() { printf '%s\n' "$*"; }
ask() { [ "$YES" = 1 ] && return 0; printf '%s [y/N] ' "$1"; read -r r; [ "$r" = y ] || [ "$r" = Y ]; }

# 1. uv (manages Python and the installed command)
if ! command -v uv >/dev/null 2>&1; then
  say "uv is not installed. It manages Python and the environment for Priorscope."
  if ask "Install uv now with its official installer (https://astral.sh/uv)?"; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"; export PATH
  else
    say "Install uv yourself (https://docs.astral.sh/uv/) and run this script again."; exit 1
  fi
fi

# 2. Web interface first, so it is packed into the installed program (needs Node.js once, when installing from source)
if [ ! -f backend/priorscope/static/index.html ]; then
  if [ ! -f frontend/package.json ]; then
    say "NOTE: this copy has no web interface sources and no prebuilt interface."
  elif command -v npm >/dev/null 2>&1; then
    say "Building the web interface (needs Node.js, one time) ..."
    (cd frontend && npm ci --no-audit --no-fund && npm run build)
  else
    say "NOTE: the web interface is not built and Node.js was not found."
    say "      Install Node.js 20 or newer, then run ./install.sh again. (Priorscope still installs; the page will say what is missing.)"
  fi
fi

# 3. Install the program as a command named priorscope
say "Installing Priorscope ..."
uv tool install --force --python 3.12 . >/dev/null 2>&1 || uv tool install --force .
BIN="$(uv tool dir --bin)"
PATH="$BIN:$PATH"; export PATH
uv tool update-shell >/dev/null 2>&1 || true

# 4. First admin: created in the browser on first visit, or from the variables below for unattended installs.
if [ -n "${PRIORSCOPE_ADMIN_USER:-}" ] && [ -n "${PRIORSCOPE_ADMIN_PASSWORD:-}" ]; then
  priorscope create-admin --username "$PRIORSCOPE_ADMIN_USER" --password "$PRIORSCOPE_ADMIN_PASSWORD" || true
fi

priorscope doctor || true
say ""
say "Installed."
say "To start Priorscope at any time, open a NEW terminal and run:   priorscope serve"
say "(If the command is not found, run:  $BIN/priorscope serve  )"
[ "$START" = 1 ] && [ "$YES" = 0 ] && exec priorscope serve
exit 0
