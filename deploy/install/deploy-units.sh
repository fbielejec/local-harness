#!/usr/bin/env bash
# deploy/install/deploy-units.sh — render the systemd units from the repo templates,
# install them, bring the compose stacks up. NEVER restarts anything: writing a unit
# file changes nothing until a restart, so this target installs, backs up,
# daemon-reloads and REPORTS. Bouncing services is `make restart-server`.
#
# set -euo pipefail goes INSIDE main(), not here — see the conventions note.
# A sourced install script must not leak errexit into the shared test runner.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/lib.sh"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"

# rag-mcp is opt-in since 2026-11-28 (kept in the repo, not deployed: the EP corpus saw no use).
# Deploy it with UNITS=rag-mcp, which also brings up its Qdrant stack.
UNITS="${UNITS:-llama-server marketplace-mcp}"
SYSTEMD_DIR="${SYSTEMD_DIR:-/etc/systemd/system}"
SUDO="${SUDO-sudo}"
MODEL="${MODEL:-unsloth/Qwen3.6-35B-A3B-MTP-GGUF:UD-IQ4_XS}"

# rag-mcp resolves data/route_tree.json and data/manifest.jsonl RELATIVE to its
# WorkingDirectory, and loads both before it binds a port. systemd-analyze cannot
# know that — it checks directives, not what the program reads — so a missing one
# passes every gate here and then crash-loops on the box at RestartSec=3, which is
# how this was actually found. Check it while a bad deploy is still preventable.
rag_workdir_ok() { # workdir
  local d="$1" f
  for f in data/route_tree.json data/manifest.jsonl; do
    [ -s "$d/$f" ] || { err "rag-mcp WorkingDirectory $d is missing $f"; return 1; }
  done
}

# marketplace-mcp runs MyClawBot's dist/http.js with its .env as EnvironmentFile.
# systemd-analyze checks that node exists, not the script it is handed, and a
# missing EnvironmentFile only fails at start — so check both here.
marketplace_dir_ok() { # dir
  local d="$1"
  [ -f "$d/dist/http.js" ] || { err "$d/dist/http.js is missing — run 'make build-marketplace'"; return 1; }
  [ -f "$d/.env" ] || { err "$d/.env is missing — copy .env.example and set the EBAY_* keys"; return 1; }
}

main() {
  set -euo pipefail

  export USER_NAME="${USER_NAME:-$(id -un)}"
  export GROUP_NAME="${GROUP_NAME:-$(id -gn)}"
  export RAG_BIN="${RAG_BIN:-$HOME/.cargo/bin/rag-mcp}"
  # MyClawBot, the sibling clone, holds the code of both MCP servers; this repo deploys them.
  export MYCLAWBOT_DIR="${MYCLAWBOT_DIR:-$(dirname "$REPO")/MyClawBot}"
  export RAG_WORKDIR="${RAG_WORKDIR:-$MYCLAWBOT_DIR/rag}"
  # Assign, THEN export. `export X="$(cmd)"` returns export's own status, so a cmd
  # that die()s inside the substitution never trips `set -e` and the unit renders
  # with an empty path. A bare assignment carries the substitution's status.
  case " $UNITS " in *" marketplace-mcp "*)
    NODE_BIN="${NODE_BIN:-$(resolve_node)}"
    export NODE_BIN
    ;;
  esac
  export LLAMA_DIR="${LLAMA_DIR:-$HOME/Programs/llama.cpp-2611}"
  # Resolved from the cache rather than hardcoded: the snapshot hash in the path
  # changes whenever the repo publishes a new revision, and a stale one makes
  # llama-server fail at start with a file-not-found that reads like a bad build.
  MODEL_PATH="${MODEL_PATH:-$(resolve_model_path "${LLAMA_CACHE:-$HOME/models}/$(hf_cache_key "$MODEL")" "${MODEL##*:}")}"
  export MODEL_PATH

  log "rendering with USER_NAME=$USER_NAME"
  log "  MODEL_PATH=$MODEL_PATH"
  log "  MYCLAWBOT_DIR=$MYCLAWBOT_DIR NODE_BIN=${NODE_BIN:-<not needed>}"
  case " $UNITS " in *" rag-mcp "*) log "  RAG_WORKDIR=$RAG_WORKDIR RAG_BIN=$RAG_BIN" ;; esac

  # ── Phase 1: render and validate EVERY unit before writing ANY of them ──────
  # Not one render-then-write per unit. A die() midway through an interleaved loop
  # leaves the box with some new unit files on disk and every old process still
  # running — and an unrelated reboot weeks later applies half a configuration.
  local staging u tmp
  staging="$(mktemp -d)"
  for u in $UNITS; do
    tmp="$staging/$u.service"
    # NOT `render ... > "$tmp"`: the shell truncates a redirect target before
    # render runs, and render's die() paths cannot be caught by `||`.
    local content
    content="$(render "$REPO/deploy/$u.service")" || die "render failed for $u"
    printf '%s\n' "$content" > "$tmp"
  done

  case " $UNITS " in *" rag-mcp "*)
    rag_workdir_ok "$RAG_WORKDIR" \
      || die "nothing was installed. rag-mcp loads those at startup, relative to its WorkingDirectory — a unit pointing here would crash-loop. Re-run the ingest pipeline, or set RAG_WORKDIR= to the directory that has them."
    ;;
  esac
  case " $UNITS " in *" marketplace-mcp "*)
    marketplace_dir_ok "$MYCLAWBOT_DIR" \
      || die "nothing was installed. marketplace-mcp would fail at start without it."
    ;;
  esac

  # Named *.service in a temp dir precisely so systemd-analyze will parse them.
  # This catches a mistyped directive, and an ExecStart that does not exist,
  # BEFORE anything reaches /etc — which is the whole point of a staging phase.
  if [ -z "${SKIP_VERIFY:-}" ] && command -v systemd-analyze >/dev/null 2>&1; then
    for u in $UNITS; do
      systemd-analyze verify "$staging/$u.service" \
        || die "systemd-analyze rejected the rendered $u.service (nothing was installed). Most likely its ExecStart does not exist yet — run 'make build-llama build-marketplace' (plus build-rag for rag-mcp) first, or re-run with SKIP_VERIFY=1."
    done
    log "rendered units pass systemd-analyze verify"
  fi

  # ── Phase 2: write ─────────────────────────────────────────────────────────
  local changed=""
  for u in $UNITS; do
    if install_file "$staging/$u.service" "$SYSTEMD_DIR/$u.service" "$SUDO"; then
      changed="$changed $u"
    fi
  done
  rm -rf "$staging"

  if [ -n "${DRY_RUN:-}" ]; then
    log "DRY_RUN: no daemon-reload, no enable, no compose. Nothing was changed."
    return 0
  fi

  # A redirected SYSTEMD_DIR means this is a rehearsal, so the phases that talk to
  # the REAL systemd must not run: `daemon-reload` would reload a manager that
  # never saw these files, and `enable` would either fail on a unit it cannot find
  # or — worse — succeed against a same-named unit already in /etc. Deriving this
  # from SYSTEMD_DIR rather than adding a flag keeps the two impossible to
  # desynchronise.
  if [ "$SYSTEMD_DIR" != "/etc/systemd/system" ]; then
    log "SYSTEMD_DIR is $SYSTEMD_DIR, not /etc/systemd/system — staging only."
    log "  Skipped: daemon-reload, enable, and the compose stacks."
    return 0
  fi

  # ── Phase 3: one reload, then enable ───────────────────────────────────────
  if [ -n "$changed" ]; then
    $SUDO systemctl daemon-reload
    log "unit files changed:$changed"
  fi

  for u in $UNITS; do
    # Already-enabled is the common case on a re-run, and `enable` needs root —
    # so calling it unconditionally makes every no-sudo re-run print a warning
    # about work that does not need doing. Ask first.
    if [ "$(systemctl is-enabled "$u" 2>/dev/null)" = "enabled" ]; then
      skip "$u already enabled"
    else
      $SUDO systemctl enable "$u" >/dev/null 2>&1 || warn "could not enable $u"
    fi
  done

  # ── Compose stacks. Idempotent, and a no-op when the running config matches. ─
  #
  # A stack failure WARNS, it does not abort. The units are what this target
  # exists to install, and they are already on disk by now; taking the whole
  # deploy down because a chat frontend could not start would be the wrong trade.
  # The expected failure is concrete: deploy/openwebui/.env holds WEBUI_SECRET_KEY
  # and is gitignored, so it is absent on every machine but the one that made it —
  # which is exactly the second-machine case this repo keeps meeting.
  local failed="" stacks="openwebui"
  case " $UNITS " in *" rag-mcp "*) stacks="qdrant openwebui" ;; esac  # Qdrant serves only rag-mcp
  if command -v docker >/dev/null 2>&1; then
    for stack in $stacks; do
      docker compose -f "$REPO/deploy/$stack/docker-compose.yml" up -d || failed="$failed $stack"
    done
  else
    warn "docker not found — skipping the compose stacks ($stacks)"
  fi
  if [ -n "$failed" ]; then
    warn "compose stack(s) did not come up:$failed"
    warn "  The units above ARE installed. For openwebui the usual cause is a missing"
    warn "  deploy/openwebui/.env — copy .env.example and set WEBUI_SECRET_KEY."
  fi

  if [ -n "$changed" ]; then
    log "NOT restarting. Run 'make restart-server' when you are ready to take the downtime."
  else
    skip "all units already current"
  fi
}

[ "${1:-}" = "--source-only" ] || main "$@"
