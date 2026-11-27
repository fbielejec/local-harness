#!/usr/bin/env bash
# deploy/install/build-marketplace.sh — build the marketplace search MCP server
# (dist/http.js) in the sibling MyClawBot clone. The code lives there; this repo
# only deploys it (deploy/marketplace-mcp.service).
#
# Always runs tsc — a few seconds, and unlike `cargo install` there is no cheap
# signal that dist/ is current. `npm ci` only when node_modules is missing
# (FORCE=1 re-installs).
#
# set -euo pipefail goes INSIDE main(), not here — see the conventions note.
# A sourced install script must not leak errexit into the shared test runner.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/lib.sh"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"

MYCLAWBOT_DIR="${MYCLAWBOT_DIR:-$(dirname "$REPO")/MyClawBot}"

main() {
  set -euo pipefail

  [ -f "$MYCLAWBOT_DIR/package.json" ] \
    || die "MyClawBot not found at $MYCLAWBOT_DIR — clone it there (github.com/fbielejec/MyClawBot) or set MYCLAWBOT_DIR=."

  # npm is a node script and tsc runs under node, so node's directory goes on PATH
  # — resolved, not assumed: over `ssh` nvm never loads.
  local node
  node="$(resolve_node)"
  export PATH="$(dirname "$node"):$PATH"
  cd "$MYCLAWBOT_DIR"

  if [ -n "${FORCE:-}" ] || [ ! -d node_modules ]; then
    log "npm ci in $MYCLAWBOT_DIR"
    npm ci
  fi
  log "building $MYCLAWBOT_DIR with $(node --version)"
  npm run build --silent

  [ -f dist/http.js ] || die "build reported success but $MYCLAWBOT_DIR/dist/http.js is missing — is this MyClawBot checkout older than its HTTP server?"
  log "marketplace MCP server built: $MYCLAWBOT_DIR/dist/http.js"
}

[ "${1:-}" = "--source-only" ] || main "$@"
