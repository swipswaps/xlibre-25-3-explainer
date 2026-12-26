#!/usr/bin/env bash
set -u

MODE="${1:-check}"
SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"

BACKUP_DIR="${HOME}/xlibre-backup"
ROLLBACK="${HOME}/xlibre-rollback.sh"
COPR_CANDIDATES="@xlibre/xlibre-xserver kkofler/xlibre-xserver"
PKG_SERVER="xlibre-xserver-Xorg"
PKG_META="xlibre-xserver"
PKG_LIBINPUT="xlibre-xf86-input-libinput"
STOCK_PKGS="xorg-x11-server-Xorg xorg-x11-server-common"
XORG_BIN="/usr/libexec/Xorg"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

provider_pkg() { rpm -q --whatprovides "$XORG_BIN" 2>/dev/null; }
xlibre_installed() {
  provider_pkg | grep -q '^xlibre-xserver' && return 0
  rpm -qa 'xlibre-xserver*' 2>/dev/null | grep -q . && return 0
  return 1
}

copr_enabled() {
  for r in $COPR_CANDIDATES; do
    if dnf copr list 2>/dev/null | grep -q "$r"; then printf '%s\n' "$r"; return 0; fi
  done
  return 1
}

check_state() {
  log "provider of ${XORG_BIN}: $(provider_pkg || echo missing)"
  log "xlibre packages: $(rpm -qa 'xlibre-xserver*' 2>/dev/null | tr '\n' ' ')"
  log "stock xorg packages: $(rpm -qa 'xorg-x11-server*' 2>/dev/null | tr '\n' ' ')"
  log "copr enabled: $(copr_enabled || echo none)"
  if xlibre_installed; then log "host X server is XLibre"; else log "host X server is not XLibre"; fi
}

do_install() {
  if xlibre_installed; then
    log "XLibre already installed: $(provider_pkg)"
  else
    local enabled=""
    for r in $COPR_CANDIDATES; do
      if $SUDO dnf copr enable -y "$r"; then enabled="$r"; break; fi
    done
    if [ -z "$enabled" ]; then err "could not enable any Copr candidate"; return 0; fi
    if ! $SUDO dnf install -y "$PKG_SERVER" "$PKG_LIBINPUT" --allowerasing; then
      warn "install with $PKG_SERVER failed; trying meta package $PKG_META"
      $SUDO dnf install -y "$PKG_META" "$PKG_LIBINPUT" --allowerasing || { err "dnf install failed"; return 0; }
    fi
  fi
  do_verify
}

do_verify() {
  log "provider: $(provider_pkg || echo missing)"
  if command -v Xorg >/dev/null 2>&1; then
    $SUDO Xorg -version 2>&1 | head -n 3 || true
  fi
}

do_uninstall() {
  $SUDO dnf install -y $STOCK_PKGS --allowerasing || warn "stock xorg install non-zero"
  $SUDO dnf remove -y "$PKG_SERVER" "$PKG_META" "$PKG_LIBINPUT" 2>/dev/null || true
  log "uninstall complete; reboot"
}

case "$MODE" in
  check) check_state ;;
  install) do_install ;;
  verify) do_verify ;;
  uninstall) do_uninstall ;;
  *) printf 'usage: %s [check|install|verify|uninstall]\n' "$0" ;;
esac
