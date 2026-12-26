#!/usr/bin/env bash
# scripts/xlab.sh: use XLibre 25.3.0 with your own programs. Your desktop's X server is not changed.
#
#   xlab.sh run NAME [PROGRAM ARGS]    run a program from this computer in a separate 25.3.0 window.
#                                      Each NAME you choose is its own X server and clipboard.
#                                      Without PROGRAM it picks one that you have
#   xlab.sh apps                       list the programs you have
#   xlab.sh sixel PROGRAM [ARGS]       run a program inside this terminal (works over ssh)
#   xlab.sh list                       show the open windows
#   xlab.sh check NAME OTHER           show that OTHER cannot reach NAME
#   xlab.sh stop [NAME]                close one window, or all of them
#   xlab.sh build                      build the servers (the other commands do it when needed)
#
# NEEDS: docker and python3. X tools and a SIXEL terminal are in the container.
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
# A new random key for one display. Ref: file format in https://gitlab.freedesktop.org/xorg/lib/libxau (README)
new_key() { # file, display number
  python3 - "$1" "$2" <<'PY'
import os, secrets, struct, sys
field = lambda b: struct.pack(">H", len(b)) + b
with os.fdopen(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
    f.write(struct.pack(">H", 0xFFFF) + field(b"") + field(sys.argv[2].encode())  # 0xFFFF: any host name
            + field(b"MIT-MAGIC-COOKIE-1") + field(secrets.token_bytes(16)))
PY
}
# The page reads this file through the backend: open windows, finished tasks, your programs.
report() { python3 "$HERE/scripts/host_probe.py" "$HERE/data/host_probe.json" >/dev/null || say "the page was not updated"; }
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

# The server needs this computer's X socket folder; label=disable lets it through SELinux.
# --ipc host: programs hand pictures to the server in shared memory. Without it GTK 4 stays blank.
# Ref: https://docs.docker.com/reference/cli/docker/container/run/#ipc
server() { docker run --rm --ipc host --user "$(id -u):$(id -g)" --network none --security-opt label=disable \
  --hostname "$(uname -n)" -v /tmp/.X11-unix:/tmp/.X11-unix -v "$DIR:$DIR" "$@"; }

valid() { case "${1:-}" in ''|*[!a-z0-9-]*|-*) say "NAME must be lower-case letters, digits or dashes"; return 2 ;; esac; }
running() { [ -n "$(docker ps -q --filter "name=^xlab-$1\$")" ] && [ -s "$DIR/$1.display" ]; }

# The X server window is itself a client of your desktop, so it may read your desktop's key.
desktop() { # more docker options, image, command
  local a=(-e "DISPLAY=$DISPLAY") key="${XAUTHORITY:-$HOME/.Xauthority}"
  [ -r "$key" ] && a+=(-e XAUTHORITY=/desktop.xauth -v "$key:/desktop.xauth:ro")
  server "${a[@]}" "$@"
}

inside() { # name, command: run an X tool on that window's display
  local n="$1"; shift
  docker exec -e "DISPLAY=:$(cat "$DIR/$n.display")" -e "XAUTHORITY=$DIR/$n.xauth" "xlab-$n" "$@"
}
titles() { inside "$1" bash -c '
  for id in $(xprop -root _NET_CLIENT_LIST | grep -oE "0x[0-9a-f]+"); do xprop -id "$id" WM_NAME | cut -d\" -f2; done' 2>>"$DIR/tools.log"; }

start_window() { # name
  running "$1" && return 0
  need docker docker-cli
  [ -n "${DISPLAY:-}" ] || { say "no desktop here (DISPLAY is empty). Over ssh, use: xlab.sh sixel PROGRAM"; return 2; }
  build || return 2
  local n i auth="$DIR/$1.xauth"
  n="$(free_display)" && new_key "$auth" "$n" || return 2
  : > "$DIR/tools.log"
  desktop -d --name "xlab-$1" "$IMAGE" \
    Xephyr ":$n" -screen "$SIZE" -resizeable -title "$1 (XLibre 25.3.0)" -nolisten tcp -auth "$auth" >/dev/null || return 2
  echo "$n" > "$DIR/$1.display"
  for i in $(seq 1 60); do inside "$1" xdpyinfo >"$DIR/tools.log" 2>&1 && break; sleep 0.25; done
  if [ "$i" -eq 60 ]; then say "the 25.3.0 window did not open:"; docker logs "xlab-$1" >&2; tail -n 3 "$DIR/tools.log" >&2; stop "$1"; return 2; fi
  docker exec -d -e "DISPLAY=:$n" -e "XAUTHORITY=$auth" "xlab-$1" openbox || return 2
  # A program that opens while the window manager is starting can stay invisible (seen with GTK).
  for i in $(seq 1 40); do inside "$1" xprop -root _NET_SUPPORTING_WM_CHECK 2>&1 | grep -q 'window id' && break; sleep 0.1; done
  sleep 1
  # When you close the window, tidy up and tell the page.
  ( docker wait "xlab-$1"; rm -f "$DIR/$1.display" "$DIR/$1.xauth" "$DIR/$1.title"; report ) >>"$DIR/tools.log" 2>&1 </dev/null &
  say "window $1 is open on :$n"
}

first_program() { python3 "$HERE/scripts/host_probe.py" --programs | head -n 1 | cut -f1; }

run() { # name, program
  valid "${1:-}" || return 2
  local name="$1" pick i t before pid; shift
  if [ "$#" -eq 0 ]; then
    pick="$(first_program)"
    if [ -n "$pick" ]; then read -r -a pick <<< "$pick"; set -- "${pick[@]}"; say "picked $1; see xlab.sh apps for others"; fi
  fi
  [ "$#" -eq 0 ] || program "$1"
  start_window "$name" || return 2
  before="$(titles "$name" | wc -l)"
  if [ "$#" -eq 0 ]; then
    say "no graphical programs found in your menus, so this opens a terminal from the container"
    docker exec -d -e "DISPLAY=:$(cat "$DIR/$name.display")" -e "XAUTHORITY=$DIR/$name.xauth" "xlab-$name" xterm; pid=self
  else
    with_display "$(cat "$DIR/$name.display")" "$DIR/$name.xauth" setsid "$@" >"$DIR/$name.log" 2>&1 </dev/null &
    pid=$!
  fi
  # Success means that a window appeared there, not that a process exists.
  for i in $(seq 1 40); do
    sleep 0.5
    # Any event makes the window manager look again at windows it has not framed yet.
    inside "$name" xprop -root -f XLAB 32c -set XLAB "$i" || break
    t="$(titles "$name")"
    if [ -n "$t" ] && [ "$(printf '%s\n' "$t" | wc -l)" -gt "$before" ]; then
      printf '%s\n' "$t" | tail -n 1 > "$DIR/$name.title"; : > "$DIR/used-window"; report
      say "visible in $name: $(cat "$DIR/$name.title")"
      return 0
    fi
    [ -d "/proc/$pid" ] || [ "$i" -lt 8 ] || break
  done
  report
  say "${1:-xterm} did not show a window in $name. Its last messages:"
  tail -n 5 "$DIR/$name.log" >&2
  say "If it is already open on your desktop, close it there and try again. For another program: xlab.sh apps"
  return 1
}

# Wayland would bypass the window, so toolkits are told to use X11. A private message bus stops a
# program from handing over to the copy that is already open on your desktop.
# Ref: https://dbus.freedesktop.org/doc/dbus-run-session.1.html
with_display() {
  local n="$1" a="$2" bus=(); shift 2
  command -v dbus-run-session >/dev/null && bus=(dbus-run-session --)
  exec env -u WAYLAND_DISPLAY -u SESSION_MANAGER GDK_BACKEND=x11 QT_QPA_PLATFORM=xcb DISPLAY=":$n" XAUTHORITY="$a" "${bus[@]}" "$@"
}

names() { docker ps --filter "name=^xlab-" --format '{{.Names}}' | cut -c6-; }

list() { local n; for n in $(names); do printf '%s\t:%s\t%s\n' "$n" "$(cat "$DIR/$n.display")" "$(titles "$n" | tr '\n' ' ')"; done; }

stop() { # name, or everything
  local n
  for n in ${1:-$(names)}; do
    docker stop -t 3 "xlab-$n" >/dev/null && say "closed $n"
    rm -f "$DIR/$n.display" "$DIR/$n.xauth" "$DIR/$n.title"
  done
  report
}

check() { # the same request, with the right key and with the other window's key
  valid "${1:-}" && valid "${2:-}" || return 2
  local n
  for n in "$1" "$2"; do running "$n" || { say "window $n is not open; start it with: xlab.sh run $n PROGRAM"; return 2; }; done
  n="$(cat "$DIR/$1.display")"
  for k in "$1" "$2"; do
    if docker exec -e "DISPLAY=:$n" -e "XAUTHORITY=$DIR/$k.xauth" "xlab-$1" xdpyinfo >"$DIR/tools.log" 2>&1; then echo "$k key on $1: accepted"; else echo "$k key on $1: refused"; fi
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
  [ "$#" -gt 0 ] || { say "usage: xlab.sh sixel PROGRAM (see xlab.sh apps)"; return 2; }
  program "$1"
  build || return 2
  local n auth rc x=() where=here
  if ! has_sixel; then
    [ -n "${DISPLAY:-}" ] || { say "this terminal does not support SIXEL. Use one that does, such as foot, WezTerm, Konsole or xterm -ti vt340."; return 2; }
    where=new
    say "this terminal cannot show pictures, so a new one opens"
  fi
  n="$(free_display)" || return 2
  auth="$DIR/sixel-$n.xauth"
  new_key "$auth" "$n" || return 2
  # Only look at the socket file: a test connection would be the first program to leave, and end the server.
  ( for _ in $(seq 1 80); do [ -S "/tmp/.X11-unix/X$n" ] && break; sleep 0.25; done
    sleep 0.5
    with_display "$n" "$auth" "$@" &
    sleep 3; if [ -S "/tmp/.X11-unix/X$n" ]; then : > "$DIR/used-terminal"; report; fi
    wait ) >"$DIR/sixel.log" 2>&1 </dev/null &
  # -terminate: the server ends when your program does, and your terminal comes back.
  x=(Xsixel ":$n" -nolisten tcp -auth "$auth" -terminate)
  if [ "$where" = new ]; then
    # xterm silently drops pictures above maxGraphicSize, which is small by default.
    desktop -d "$IMAGE" xterm -T "$1 in a terminal (Xsixel 25.3.0)" -ti vt340 -xrm '*numColorRegisters: 256' \
      -xrm '*maxGraphicSize: 4000x4000' -geometry 130x45 -e "${x[@]}" >/dev/null
    return
  fi
  server -it "$IMAGE" "${x[@]}"; rc=$?
  rm -f "$auth"
  [ "$rc" -eq 0 ] || say "Xsixel ended with code $rc; messages: $DIR/sixel.log"
  return "$rc"
}

apps() { python3 "$HERE/scripts/host_probe.py" --programs; }

cmd="${1:-help}"; [ "$#" -gt 0 ] && shift
case "$cmd" in
  build) build ;;
  run) run "$@" ;;
  sixel) sixel "$@" ;;
  check) check "$@" ;;
  list) list ;;
  apps) apps ;;
  stop) stop "$@" ;;
  *) awk 'NR > 1 && /^#/ { print substr($0, 3); next } NR > 1 { exit }' "$0" ;;
esac
# END xlab.sh
