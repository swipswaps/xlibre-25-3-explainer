#!/usr/bin/env bash
# xlibre_deps.sh -- dependency manager for XLibre on the host.
#
# Modes:
#   check     report dependency state (no changes, safe)
#   install   backup + enable Copr + install XLibre, idempotent
#   verify    verify installed XLibre and print version lines
#   uninstall restore stock Xorg and remove XLibre, idempotent
#
# Idempotency:
#   - rpm -q guards dnf install (re-running install is a no-op)
#   - backup files written only if absent
#   - rollback script written only if absent
#   - no reboot is performed
#
# Shell safety: set -u only; no set -e; no exit 1; no sed.
set -u

MODE="${1:-check}"
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo"; fi

BACKUP_DIR="${HOME}/xlibre-backup"
ROLLBACK="${HOME}/xlibre-rollback.sh"
COPR_REPO="@xlibre/xlibre-xserver"
PKG_SERVER="xlibre-xserver"
PKG_LIBINPUT="xlibre-xf86-input-libinput"
STOCK_PKGS="xorg-x11-server-Xorg xorg-x11-server-common"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

distro_id() {
  if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    printf '%s\n' "${ID:-unknown}"
  else
    printf 'unknown\n'
  fi
}

is_fedora_family() {
  case "$(distro_id)" in
    fedora|rhel|centos|rocky|almalinux|ol) return 0 ;;
    *) return 1 ;;
  esac
}

pkg_installed() { rpm -q "$1" >/dev/null 2>&1; }

ensure_backup() {
  mkdir -p "$BACKUP_DIR" || { err "cannot create $BACKUP_DIR"; return 1; }
  if [ -f /etc/X11/xorg.conf ] && [ ! -f "${BACKUP_DIR}/xorg.conf" ]; then
    cp -a /etc/X11/xorg.conf "${BACKUP_DIR}/xorg.conf" && log "backed up /etc/X11/xorg.conf"
  fi
  if [ -d /etc/X11/xorg.conf.d ] && [ ! -d "${BACKUP_DIR}/xorg.conf.d" ]; then
    cp -a /etc/X11/xorg.conf.d "${BACKUP_DIR}/xorg.conf.d" && log "backed up /etc/X11/xorg.conf.d"
  fi
  if [ ! -f "${BACKUP_DIR}/packages-before.txt" ]; then
    rpm -qa | grep -E '^(xorg-x11-server|xlibre)' > "${BACKUP_DIR}/packages-before.txt" 2>/dev/null || true
  fi
  return 0
}

ensure_rollback_script() {
  if [ -f "$ROLLBACK" ]; then return 0; fi
  cat > "$ROLLBACK" <<'ROLL'
#!/usr/bin/env bash
set -u
SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"
$SUDO dnf install -y xorg-x11-server-Xorg xorg-x11-server-common --allowerasing
$SUDO dnf remove -y xlibre-xserver xlibre-xf86-input-libinput 2>/dev/null || true
echo "[INFO] rollback complete; reboot to return to stock Xorg"
ROLL
  chmod +x "$ROLLBACK"
  log "wrote rollback script: $ROLLBACK"
}

check_state() {
  log "distro: $(distro_id)"
  if ! is_fedora_family; then
    warn "not Fedora/RHEL family; install path differs. See README for source build."
  fi
  log "stock xorg packages installed:"
  for p in $STOCK_PKGS; do
    if pkg_installed "$p"; then printf '  - %s (installed)\n' "$p"; else printf '  - %s (missing)\n' "$p"; fi
  done
  log "xlibre packages installed:"
  if pkg_installed "$PKG_SERVER"; then printf '  - %s (installed)\n' "$PKG_SERVER"; else printf '  - %s (missing)\n' "$PKG_SERVER"; fi
  if pkg_installed "$PKG_LIBINPUT"; then printf '  - %s (installed)\n' "$PKG_LIBINPUT"; else printf '  - %s (missing)\n' "$PKG_LIBINPUT"; fi
  log "binaries on PATH:"
  for b in X Xorg Xlibre; do
    if command -v "$b" >/dev/null 2>&1; then printf '  - %s -> %s\n' "$b" "$(command -v "$b")"; fi
  done
  log "copr repo enabled:"
  if command -v dnf >/dev/null 2>&1; then
    if dnf copr list 2>/dev/null | grep -q "$COPR_REPO"; then printf '  - %s (enabled)\n' "$COPR_REPO"; else printf '  - %s (not enabled)\n' "$COPR_REPO"; fi
  fi
  log "backend integration: GET http://127.0.0.1:8000/api/xlibre/status reads host /proc."
  log "  It requires docker-compose.yml to keep pid: host and /tmp/.X11-unix mount."
}

do_install() {
  if ! is_fedora_family; then
    err "install path only supports Fedora/RHEL family. Use source build or container route."
    return 0
  fi
  ensure_backup || return 0
  ensure_rollback_script
  if pkg_installed "$PKG_SERVER"; then
    log "$PKG_SERVER already installed: $(rpm -q "$PKG_SERVER")"
  else
    log "enabling Copr repo: $COPR_REPO"
    $SUDO dnf copr enable -y "$COPR_REPO" || { err "copr enable failed"; return 0; }
    log "installing $PKG_SERVER $PKG_LIBINPUT (--allowerasing replaces stock Xorg)"
    $SUDO dnf install -y "$PKG_SERVER" "$PKG_LIBINPUT" --allowerasing || { err "dnf install failed"; return 0; }
  fi
  do_verify
  log "no reboot performed. Reboot manually; rollback: $ROLLBACK"
}

do_verify() {
  if pkg_installed "$PKG_SERVER"; then log "$(rpm -q "$PKG_SERVER")"; else warn "$PKG_SERVER not installed"; fi
  if command -v Xlibre >/dev/null 2>&1; then log "Xlibre binary: $(command -v Xlibre)"; else warn "Xlibre binary not on PATH"; fi
  if [ -x /usr/libexec/Xorg ]; then log "stock /usr/libexec/Xorg still present (fallback)"; fi
  if command -v Xlibre >/dev/null 2>&1; then
    Xlibre -version 2>&1 | head -n 3 || true
  elif command -v Xorg >/dev/null 2>&1; then
    Xorg -version 2>&1 | head -n 3 || true
  fi
}

do_uninstall() {
  if ! is_fedora_family; then
    err "uninstall path only supports Fedora/RHEL family"
    return 0
  fi
  log "restoring stock Xorg and removing XLibre"
  $SUDO dnf install -y $STOCK_PKGS --allowerasing || warn "stock xorg install returned non-zero"
  if pkg_installed "$PKG_SERVER"; then
    $SUDO dnf remove -y "$PKG_SERVER" "$PKG_LIBINPUT" || warn "xlibre remove returned non-zero"
  else
    log "$PKG_SERVER not installed; nothing to remove"
  fi
  log "uninstall complete; reboot to return to stock Xorg"
}

case "$MODE" in
  check)     check_state ;;
  install)   do_install ;;
  verify)    do_verify ;;
  uninstall) do_uninstall ;;
  *)         printf 'usage: %s [check|install|verify|uninstall]\n' "$0"; ;;
esac
