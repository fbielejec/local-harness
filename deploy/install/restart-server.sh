#!/usr/bin/env bash
# deploy/install/restart-server.sh — the ONLY sanctioned downtime. Separate from
# deploy-units on purpose: a deploy step that silently drops the model server
# mid-session is not one anybody runs twice.
#
# set -euo pipefail goes INSIDE main(), not here — see the conventions note.
# A sourced install script must not leak errexit into the shared test runner.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/lib.sh"

UNITS="${UNITS:-llama-server marketplace-mcp}"   # rag-mcp is opt-in: UNITS=rag-mcp
SUDO="${SUDO-sudo}"

main() {
  set -euo pipefail

  case " $UNITS " in
    *" llama-server "*) warn "restarting: $UNITS — drops the warm KV cache; the next agent turn re-prefills (~2 min)" ;;
    *) log "restarting: $UNITS (llama-server untouched, KV cache stays warm)" ;;
  esac
  for u in $UNITS; do $SUDO systemctl restart "$u"; done
  sleep 3
  local rc=0
  for u in $UNITS; do
    printf '%-16s %s\n' "$u" "$(systemctl is-active "$u" 2>&1)"
    systemctl is-active --quiet "$u" || rc=1
  done
  # A restart that left something dead must not exit 0: `make install-server &&
  # make restart-server` would otherwise read as a clean deploy.
  [ "$rc" -eq 0 ] || die "at least one unit is not active — check 'journalctl -u <unit> -n 50'"
}

[ "${1:-}" = "--source-only" ] || main "$@"
