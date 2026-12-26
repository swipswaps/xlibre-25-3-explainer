#!/usr/bin/env bash
# scripts/xlab.sh: use XLibre 25.3.0 with your own programs. Your desktop's X server is not changed.
#
#   xlab.sh run NAME PROGRAM [ARGS]    run a program from this computer in a separate 25.3.0 window.
#                                      Each NAME you choose is its own X server and clipboard
#   xlab.sh sixel PROGRAM [ARGS]       run a program inside this terminal (works over ssh)
#   xlab.sh list                       show the open windows
#   xlab.sh check NAME OTHER           show that OTHER cannot reach NAME
#   xlab.sh stop [NAME]                close one window, or all of them
#   xlab.sh build                      build the servers (the other commands do it when needed)
#
# HOW IT WORKS: the X server runs in a container; your programs run here, with your files and
# settings, and connect to its socket. Window size: XLAB_SIZE=1600x900 xlab.sh run ...
# WHY NOT XNAMESPACE: one server with several namespaces stops GTK programs with BadAccess
#   (hook-device.c blocks XIChangeCursor), and a window manager gets no events from windows in
#   other namespaces (hook-receive.c). Tested on 25.3.0. One server per name has neither problem.
#   https://github.com/X11Libre/xserver/tree/xlibre-xserver-25.3.0/Xext/namespace
# LIMIT: this keeps windows, keys and clipboards apart for ordinary programs. It is not a sandbox
#   for malware: a program still runs as you, with your files, network and desktop key.
# Rules: set -u only, no in-place stream editor, no discarded diagnostics.
set -u

HERE="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE=xlibre-lab
DIR="${XDG_RUNTIME_DIR:-$HOME/.cache}/xlab"
SIZE="${XLAB_SIZE:-1100x700}"
mkdir -p "$DIR" && chmod 700 "$DIR" || exit 2

say() { printf '%s\n' "$*" >&2; }
need() { command -v "$1" >/dev/null || { say "missing: $1 (sudo dnf install $2)"; exit 2; }; }
key() { python3 -c 'import secrets; print(secrets.token_hex(16))'; }
program() { command -v "$1" >/dev/null || { say "no such program: $1"; exit 2; }; }

build() { # rebuilt only when lab/ changed
  local want have
  need docker docker-cli
  want="$(cat "$HERE/lab/Dockerfile" "$HERE/lab/xsixel-demo" | sha256sum | cut -c1-16)"
  have="$(docker image ls -q --filter "label=xlab=${want}" "$IMAGE")"
  [ -n "$have" ] && return 0
  say "Building XLibre 25.3.0 once. This takes a few minutes."
  docker build --label "xlab=${want}" -t "$IMAGE" "$HERE/lab" >&2
}

free_display() { # first number from 90 up that no X server uses; removes sockets left by a crash
  python3 - <<'PY'
import os, socket
for n in range(90, 200):
    path = f"/tmp/.X11-unix/X{n}"
    if os.path.exists(f"/tmp/.X{n}-lock"):
        continue
    if os.path.exists(path):
        with socket.socket(socket.AF_UNIX) as s:
            try:
                s.connect(path)
                continue  # in use
            except ConnectionRefusedError:
                pass
            except OSError:
                continue
        try:
            os.unlink(path)
        except OSError:
            continue
    print(n)
    break
else:
    raise SystemExit("no free display")
PY
}

wait_for() { # display, key file
  local i
  for i in $(seq 1 60); do
    if DISPLAY=":$1" XAUTHORITY="$2" x_ok; then return 0; fi
    sleep 0.25
  done
  say "display :$1 did not start"; return 1
}
x_ok() { xdpyinfo >"$DIR/last.txt" 2>&1; }

# The server needs this computer's X socket folder; label=disable lets it through SELinux.
# --ipc host: programs hand pictures to the server in shared memory. Without it GTK 4 stays blank.
# Ref: https://docs.docker.com/reference/cli/docker/container/run/#ipc
server() { docker run --rm --ipc host --user "$(id -u):$(id -g)" --network none --security-opt label=disable \
  --hostname "$(uname -n)" -v /tmp/.X11-unix:/tmp/.X11-unix -v "$DIR:$DIR" "$@"; }

valid() { case "${1:-}" in ''|*[!a-z0-9-]*|-*) say "NAME must be lower-case letters, digits or dashes"; return 2 ;; esac; }
running() { [ -n "$(docker ps -q --filter "name=^xlab-$1\$")" ] && [ -s "$DIR/$1.display" ]; }

start_window() { # name
  running "$1" && return 0
  need xauth xorg-x11-xauth; need xdpyinfo xdpyinfo; need xprop xprop
  [ -n "${DISPLAY:-}" ] || { say "no desktop here (DISPLAY is empty). Over ssh, use: xlab.sh sixel PROGRAM"; return 2; }
  build || return 2
  local n auth="$DIR/$1.xauth" host="$DIR/host.xauth"
  n="$(free_display)" || return 2
  rm -f "$auth" "$host"; touch "$auth" "$host"
  xauth -q -f "$auth" add ":$n" . "$(key)" || return 2
  # Xephyr is itself a client of your desktop, so it gets a copy of your desktop's key.
  xauth nlist "$DISPLAY" | xauth -q -f "$host" nmerge -
  server -d --name "xlab-$1" -e "DISPLAY=$DISPLAY" -e "XAUTHORITY=$host" "$IMAGE" \
    Xephyr ":$n" -screen "$SIZE" -resizeable -title "$1 (XLibre 25.3.0)" -nolisten tcp -auth "$auth" >/dev/null || return 2
  echo "$n" > "$DIR/$1.display"
  if ! wait_for "$n" "$auth"; then docker logs "xlab-$1" >&2; stop "$1"; return 2; fi
  docker exec -d -e "DISPLAY=:$n" -e "XAUTHORITY=$auth" "xlab-$1" openbox || return 2
  # A program that opens while the window manager is starting can stay invisible (seen with GTK).
  for _ in $(seq 1 40); do
    if DISPLAY=":$n" XAUTHORITY="$auth" xprop -root _NET_SUPPORTING_WM_CHECK 2>&1 | grep -q 'window id'; then break; fi
    sleep 0.1
  done
  sleep 1
  say "window $1 is open on :$n"
}

run() { # name, program
  valid "${1:-}" || return 2
  local name="$1"; shift
  [ "$#" -gt 0 ] || { say "usage: xlab.sh run $name PROGRAM"; return 2; }
  program "$1"; start_window "$name" || return 2
  with_display "$(cat "$DIR/$name.display")" "$DIR/$name.xauth" setsid "$@" >"$DIR/$name.log" 2>&1 </dev/null &
  local pid=$!
  sleep 2
  # Any event makes the window manager look again at windows it has not framed yet.
  DISPLAY=":$(cat "$DIR/$name.display")" XAUTHORITY="$DIR/$name.xauth" xprop -root -f XLAB 8s -set XLAB "$pid"
  if [ -d "/proc/$pid" ]; then say "$1 is running in $name (messages: $DIR/$name.log)"; return 0; fi
  # Some programs hand over to a copy that is already open on your desktop and then exit.
  say "$1 ended at once. If it is already open on your desktop, close it there first. Its messages:"
  tail -n 5 "$DIR/$name.log" >&2
  return 1
}

# Wayland would bypass the window, so toolkits are told to use X11.
with_display() { local n="$1" a="$2"; shift 2
  exec env -u WAYLAND_DISPLAY -u SESSION_MANAGER GDK_BACKEND=x11 QT_QPA_PLATFORM=xcb DISPLAY=":$n" XAUTHORITY="$a" "$@"; }

names() { docker ps --filter "name=^xlab-" --format '{{.Names}}' | cut -c6-; }

list() { local n; for n in $(names); do printf '%s\t:%s\n' "$n" "$(cat "$DIR/$n.display")"; done; }

stop() { # name, or everything
  local n
  for n in ${1:-$(names)}; do
    docker stop -t 3 "xlab-$n" >/dev/null && say "closed $n"
    rm -f "$DIR/$n.display" "$DIR/$n.xauth"
  done
}

check() { # the same request, with the right key and with the other window's key
  valid "${1:-}" && valid "${2:-}" || return 2
  local n
  for n in "$1" "$2"; do running "$n" || { say "window $n is not open; start it with: xlab.sh run $n PROGRAM"; return 2; }; done
  n="$(cat "$DIR/$1.display")"
  for k in "$1" "$2"; do
    if DISPLAY=":$n" XAUTHORITY="$DIR/$k.xauth" x_ok; then echo "$k key on $1: accepted"; else echo "$k key on $1: refused"; fi
  done
}

# Ask the terminal what it can do: attribute 4 in the reply means SIXEL.
# Ref: https://invisible-island.net/xterm/ctlseqs/ctlseqs.html (Primary Device Attributes)
has_sixel() {
  python3 - <<'PY'
import os, re, select, sys, termios, tty
try:
    fd = os.open("/dev/tty", os.O_RDWR)
except OSError:
    sys.exit(1)
old, reply = termios.tcgetattr(fd), b""
try:
    tty.setcbreak(fd)
    os.write(fd, b"\033[c")
    while not reply.endswith(b"c") and select.select([fd], [], [], 1.0)[0]:
        reply += os.read(fd, 64)
finally:
    termios.tcsetattr(fd, termios.TCSANOW, old)
m = re.search(rb"\033\[\?([\d;]+)c", reply)
sys.exit(0 if m and b"4" in m[1].split(b";") else 1)
PY
}

sixel() {
  [ "$#" -gt 0 ] || { say "usage: xlab.sh sixel PROGRAM"; return 2; }
  program "$1"; need xauth xorg-x11-xauth; need xdpyinfo xdpyinfo
  build || return 2
  if ! has_sixel; then
    if [ -n "${DISPLAY:-}" ] && command -v xterm >/dev/null && [ -z "${XLAB_XTERM:-}" ]; then
      say "this terminal cannot show pictures; opening xterm instead"
      # xterm silently drops pictures above maxGraphicSize, which is small by default.
      XLAB_XTERM=1 setsid xterm -ti vt340 -xrm '*numColorRegisters: 256' -xrm '*maxGraphicSize: 4000x4000' -geometry 130x45 \
        -e bash "$HERE/scripts/xlab.sh" sixel "$@" >"$DIR/xterm.log" 2>&1 </dev/null &
      return 0
    fi
    say "this terminal does not support SIXEL. Use one that does, such as xterm -ti vt340, foot or WezTerm."
    [ -z "${XLAB_XTERM:-}" ] || sleep 8
    return 2
  fi
  local n auth
  n="$(free_display)" || return 2
  auth="$DIR/sixel-$n.xauth"
  rm -f "$auth"; touch "$auth"; xauth -q -f "$auth" add ":$n" . "$(key)" || return 2
  # Only look at the socket file: a test connection would be the first program to leave, and end the server.
  ( for _ in $(seq 1 60); do [ -S "/tmp/.X11-unix/X$n" ] && break; sleep 0.25; done
    sleep 0.5; with_display "$n" "$auth" "$@" ) >"$DIR/sixel.log" 2>&1 </dev/null &
  # -terminate: the server ends when your program does, and your terminal comes back.
  server -it "$IMAGE" Xsixel ":$n" -nolisten tcp -auth "$auth" -terminate
  local rc=$?
  rm -f "$auth"
  [ "$rc" -eq 0 ] || say "Xsixel ended with code $rc; messages: $DIR/sixel.log"
  return "$rc"
}

cmd="${1:-help}"; [ "$#" -gt 0 ] && shift
case "$cmd" in
  build) build ;;
  run) run "$@" ;;
  sixel) sixel "$@" ;;
  check) check "$@" ;;
  list) list ;;
  stop) stop "$@" ;;
  *) awk 'NR > 1 && /^#/ { print substr($0, 3); next } NR > 1 { exit }' "$0" ;;
esac
# END xlab.sh
