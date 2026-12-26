#!/usr/bin/env bash
# xlibre_deps.sh -- check, install, verify or remove XLibre on Fedora.
#
#   check      report what is installed; changes nothing
#   install    back up, write a rollback script, enable the Copr, replace Xorg with XLibre
#   verify     show which package owns the X server, and its version
#   uninstall  disable the Copr, then put the stock Xorg back
#
# Safe to repeat: if XLibre is present, install only refreshes the rollback script. Backups are kept.
# It never reboots. set -u only, and no diagnostics are discarded.
# Ref: https://copr.fedorainfracloud.org/coprs/g/xlibre/xlibre-xserver/
# Ref: kkofler/xlibre-xserver is deprecated in favor of the group Copr, so it is only a fallback:
#      https://discussion.fedoraproject.org/t/kkofler-xlibre-xserver/157875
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
STOCK_PKGS="xorg-x11-server-Xorg xorg-x11-server-common xorg-x11-drv-libinput"
XORG_BIN="/usr/libexec/Xorg"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

is_fedora() { grep -qE '^ID="?fedora"?$' /etc/os-release; }
# rpm prints "no package provides ..." on stdout, so only pass its output on when it succeeds.
provider_pkg() { local p; p="$(rpm -q --whatprovides "$XORG_BIN")" && printf '%s\n' "$p"; }
packages() { rpm -qa "$1" | sort | tr '\n' ' '; }
xlibre_installed() { case "$(provider_pkg)" in xlibre-xserver*) return 0 ;; *) return 1 ;; esac; }
copr_enabled() {
  local r list; list="$(dnf copr list)"
  for r in $COPR_CANDIDATES; do printf '%s\n' "$list" | grep -F "$r" | grep -qv disabled && printf '%s\n' "$r"; done
  return 0
}

check_state() {
  log "provider of ${XORG_BIN}: $(provider_pkg || echo missing)"
  log "xlibre packages: $(packages 'xlibre-*')"
  log "stock xorg packages: $(packages 'xorg-x11-server*')"
  log "copr enabled: $(copr_enabled | tr '\n' ' ')"
  if xlibre_installed; then log "host X server is XLibre"; else log "host X server is not XLibre"; fi
}

backup() {
  mkdir -p "$BACKUP_DIR" || { err "cannot create $BACKUP_DIR"; return 1; }
  local f
  for f in /etc/X11/xorg.conf /etc/X11/xorg.conf.d; do
    if [ -e "$f" ] && [ ! -e "${BACKUP_DIR}/${f##*/}" ]; then cp -a "$f" "${BACKUP_DIR}/" || return 1; log "backed up $f"; fi
  done
  [ -s "${BACKUP_DIR}/packages-before.txt" ] || rpm -qa 'xorg-x11-*' 'xlibre-*' | sort > "${BACKUP_DIR}/packages-before.txt"
  # A copy of this script, so undo works from a text console even without the repository.
  [ "$0" -ef "${BACKUP_DIR}/xlibre_deps.sh" ] || cp "$0" "${BACKUP_DIR}/xlibre_deps.sh" || return 1
  printf '#!/usr/bin/env bash\nexec bash "%s/xlibre_deps.sh" uninstall\n' "$BACKUP_DIR" > "$ROLLBACK" && chmod +x "$ROLLBACK" || return 1
  log "if the desktop does not start: Ctrl+Alt+F3, log in, run $ROLLBACK"
}

do_install() {
  backup || { err "backup failed, so nothing was installed"; return 1; }
  if xlibre_installed; then log "XLibre already installed: $(provider_pkg)"; return 0; fi
  local r enabled=""
  for r in $COPR_CANDIDATES; do
    if $SUDO dnf copr enable -y "$r"; then enabled="$r"; break; fi
  done
  [ -n "$enabled" ] || { err "could not enable any Copr candidate"; return 1; }
  if ! $SUDO dnf install -y "$PKG_SERVER" "$PKG_LIBINPUT" --allowerasing; then
    warn "install with $PKG_SERVER failed; trying $PKG_META"
    $SUDO dnf install -y "$PKG_META" "$PKG_LIBINPUT" --allowerasing || { err "dnf install failed"; return 1; }
  fi
  do_verify
}

do_verify() {
  log "provider: $(provider_pkg || echo missing)"
  if [ -x "$XORG_BIN" ]; then "$XORG_BIN" -version 2>&1 | head -n 4; fi
  xlibre_installed
}

do_uninstall() {
  if ! xlibre_installed; then log "XLibre is not the X server; nothing to remove"; return 0; fi
  local r p out=() in=()
  read -r -a in <<< "$STOCK_PKGS"
  for p in $(rpm -qa --qf '%{NAME}\n' 'xlibre-*' | sort); do
    out+=("$p")
    case "$p" in
      xlibre-xserver-*) in+=("xorg-x11-server-${p#xlibre-xserver-}") ;;
      xlibre-xf86-input-*) in+=("xorg-x11-drv-${p#xlibre-xf86-input-}") ;;
      xlibre-xf86-video-*) in+=("xorg-x11-drv-${p#xlibre-xf86-video-}") ;;
    esac
  done
  # XLibre obsoletes the stock packages, so dnf would pick it again while the Copr is on.
  for r in $(copr_enabled); do $SUDO dnf copr disable "$r" || { err "could not disable $r"; return 1; }; done
  # XLibre also provides the stock names: a plain "dnf install xorg-x11-server-Xorg" answers
  # "Nothing to do", and removing XLibre after that leaves no X server. So do both in one transaction.
  # Ref: https://dnf5.readthedocs.io/en/latest/commands/do.8.html
  $SUDO dnf do -y --allowerasing --skip-unavailable --action=remove "${out[@]}" --action=install "${in[@]}" \
    || { err "stock Xorg was not installed; XLibre is still in place"; return 1; }
  case "$(provider_pkg)" in xorg-x11-server-Xorg*) ;; *) err "stock Xorg is not in place; do not reboot yet"; return 1 ;; esac
  log "stock Xorg restored: $(provider_pkg). Reboot to use it."
}

if ! is_fedora; then err "this script supports Fedora only"; exit 2; fi
case "$MODE" in
  check) check_state ;;
  install) do_install ;;
  verify) do_verify ;;
  uninstall) do_uninstall ;;
  *) printf 'usage: %s [check|install|verify|uninstall]\n' "$0"; exit 2 ;;
esac
