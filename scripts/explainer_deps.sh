#!/usr/bin/env bash
# explainer_deps.sh -- dependency manager for the explainer repo itself.
#
# Modes:
#   check    report dependency state (no changes)
#   install  install npm deps, playwright chromium, verify docker compose
#   verify   run py_compile + npm run build + docker compose config
#
# Idempotency:
#   - node_modules present + package-lock in sync -> npm ci
#   - playwright chromium cached -> skipped
#   - docker compose config checked without starting containers
#
# Shell safety: set -u only; no set -e; no exit 1; no sed.
set -u

MODE="${1:-check}"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

check_state() {
  log "repo: $REPO_DIR"
  if [ -f "$REPO_DIR/package-lock.json" ]; then log "package-lock.json present"; else warn "package-lock.json missing"; fi
  if [ -d "$REPO_DIR/node_modules" ]; then log "node_modules present"; else warn "node_modules missing"; fi
  if [ -x "$REPO_DIR/node_modules/.bin/playwright" ]; then log "playwright cli present"; else warn "playwright cli missing"; fi
  if [ -d "$HOME/.cache/ms-playwright" ]; then log "playwright cache: $HOME/.cache/ms-playwright"; else warn "playwright cache missing"; fi
  if command -v docker >/dev/null 2>&1; then
    if (cd "$REPO_DIR" && docker compose config >/dev/null 2>&1); then log "docker compose config OK"; else warn "docker compose config invalid or docker daemon unavailable"; fi
  else
    warn "docker not found"
  fi
  if command -v python3 >/dev/null 2>&1; then log "python3: $(python3 --version 2>&1)"; else warn "python3 missing"; fi
}

do_install() {
  cd "$REPO_DIR" || return 0
  if command -v npm >/dev/null 2>&1; then
    if [ -f package-lock.json ]; then
      log "npm ci"
      npm ci || { warn "npm ci failed; falling back to npm install"; npm install || { err "npm install failed"; return 0; }; }
    else
      log "npm install (no lockfile)"
      npm install || { err "npm install failed"; return 0; }
    fi
    log "install playwright test runner"
    if [ ! -x node_modules/.bin/playwright ]; then
      npm install --save-dev @playwright/test || warn "playwright install failed"
    fi
    if ! ls "$HOME/.cache/ms-playwright"/*/chrome* >/dev/null 2>&1; then
      log "downloading chromium (~150 MB first time)"
      npx playwright install chromium || {
        warn "chromium install failed; trying install-deps (needs sudo)"
        npx playwright install-deps chromium || warn "install-deps failed"
      }
    else
      log "chromium already cached"
    fi
  else
    err "npm missing; cannot install node deps"
  fi
  do_verify
}

do_verify() {
  cd "$REPO_DIR" || return 0
  if command -v python3 >/dev/null 2>&1; then
    python3 -m py_compile backend/main.py || warn "py_compile failed"
  fi
  if command -v npm >/dev/null 2>&1 && [ -x node_modules/.bin/vite ]; then
    npm run build || warn "npm run build failed"
  else
    warn "vite not installed; skipping build"
  fi
  if command -v docker >/dev/null 2>&1; then
    docker compose config >/dev/null || warn "docker compose config failed"
  fi
}

case "$MODE" in
  check)   check_state ;;
  install) do_install ;;
  verify)  do_verify ;;
  *)       printf 'usage: %s [check|install|verify]\n' "$0"; ;;
esac
