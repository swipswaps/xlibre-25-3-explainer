#!/usr/bin/env bash
# scripts/xlab.sh: use XLibre 25.3.0 with your own programs. Your desktop's X server is not changed.
#
#   xlab.sh run NAME [PROGRAM ARGS]    run a program from this computer in a separate 25.3.0 window.
#                                      Each NAME you choose is its own X server and clipboard.
#                                      Without PROGRAM it picks one that you have
#                                      Programs such as htop get a terminal around them
#   xlab.sh open FILE                  open a file in a window, with the program that your desktop uses for it
#   xlab.sh test [PROGRAM ...]         open programs one after another, note which ones show a picture,
#                                      close them. Quote a program that has arguments: "kate a.txt".
#                                      Without PROGRAM it takes the next 6 that were not tested yet;
#                                      "all" takes every one of them, "again" those that failed,
#                                      "editors" your text editors: these also type and save, in a file of their own
#   xlab.sh compare [PROGRAM ...]      is 25.3.0 to blame? Opens a program on your own desktop, first with the
#                                      settings used here, then normally. Without PROGRAM: all that failed
#   xlab.sh menu PROGRAM               add "PROGRAM (XLibre 25.3.0)" to your desktop's menu
#   xlab.sh menu --remove PROGRAM      take it out again; without PROGRAM, menu lists them
#   xlab.sh apps                       list the programs you have
#   xlab.sh log                        what happened, with times; the page shows it too
#   xlab.sh sixel PROGRAM [ARGS]       run a program inside this terminal (works over ssh)
#   xlab.sh copy-in [NAME]             give a window the text that you copied on your desktop
#   xlab.sh copy-out [NAME]            give your desktop the text that you copied in a window
#   xlab.sh list                       show the open windows
#   xlab.sh check NAME OTHER           show that OTHER cannot reach NAME
#   xlab.sh stop [NAME]                close one window, or all of them. Programs may ask to save first;
#                                      stop --now does not wait for that
#   xlab.sh control                    open the page with working buttons: run, arrange and close programs, tools and
#                                      settings. "control site" shows it inside the public site, "control site speed" measures your nodes first, "control menu" adds it to your menu, "control stop" ends the helper
#   xlab.sh node ...                   run and manage programs on your other computers, through ssh: see "xlab.sh node help"
#   xlab.sh leftovers                  check that gparted has undone its temporary changes to your system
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

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE=xlibre-lab
DIR="${XDG_RUNTIME_DIR:-$HOME/.cache}/xlab"
SIZE="${XLAB_SIZE:-1100x700}"
mkdir -p "$DIR" && chmod 700 "$DIR" || exit 2

say() { printf '%s\n' "$*" >&2; }
need() { command -v "$1" >/dev/null || { say "missing: $1. What to do about it: bash $HERE/install.sh --check"; exit 2; }; }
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
report() { python3 "$HERE/scripts/host_probe.py" --xlab "$HERE/data/host_probe.json" >/dev/null || say "the page was not updated"; }
# Every step leaves one line: UTC time, INFO|SUCCESS|FAILURE, what happened.
event() { printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "$2" >> "$DIR/xlab.log"; say "[$1] $2"
  # Started from the menu, there is no terminal to read this in.
  if [ "$1" = FAILURE ] && [ ! -t 2 ] && [ -z "${TESTING:-}" ] && command -v notify-send >/dev/null; then notify-send "XLibre 25.3.0 window" "$2" || say "no notification shown"; fi
}
forget() { # name: remove the small state files of one window
  local n="${1:?}" d="${DIR:?}"
  rm -f -- "${d:?}/${n:?}.display" "${d:?}/${n:?}.xauth" "${d:?}/${n:?}.title" "${d:?}/${n:?}.program" "${d:?}/${n:?}.bus" "${d:?}/${n:?}.pid" "${d:?}/${n:?}.id"
}
program() { command -v "$1" >/dev/null || { say "no such program: $1"; exit 2; }; }

build() { # rebuilt only when lab/ changed
  local want have
  need docker
  want="$(cat "$HERE/lab/Dockerfile" "$HERE/lab/xsixel-demo" | sha256sum | cut -c1-16)"
  have="$(docker image ls -q --filter "label=xlab=${want}" "$IMAGE")"
  [ -n "$have" ] && return 0
  event INFO "building the 25.3.0 servers, once; 2 to 20 minutes, mostly downloads"; report
  SECONDS=0
  if docker build --label "xlab=${want}" -t "$IMAGE" "$HERE/lab" >&2; then event SUCCESS "servers built in ${SECONDS} s"
  else event FAILURE "the servers were not built; the reason is above"; report; return 2; fi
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
# One line per open window: id, then title. Password boxes and start-up pictures are marked:
# neither means that the program is ready.
LIST_WINDOWS="$(cat <<'SH'
export LC_ALL=C.UTF-8  # otherwise xprop prints a dash in a title as \342\200\224
for id in $(xprop -root _NET_CLIENT_LIST | grep -oE '0x[0-9a-f]+'); do
  printf '%s ' "$id"
  xprop -id "$id" WM_CLASS WM_NAME _NET_WM_NAME _NET_WM_WINDOW_TYPE | awk -F'"' '
    /^WM_CLASS/ { class = tolower($2 " " $4) } /^WM_NAME/ { name = $2 } /^_NET_WM_NAME/ { other = $2 }
    /^_NET_WM_WINDOW_TYPE.*SPLASH/ { mark = "Start-up picture: " }
    END { if (other != "") name = other; if (name == "") name = (class ~ /[a-z]/ ? "no title (" class ")" : "no title")
          if (class ~ /prompter|pinentry|askpass|polkit|kwallet/) mark = "Password box: "
          print mark name }'
done
SH
)"
windows_on() { docker exec "$@" bash -c "$LIST_WINDOWS" 2>>"$DIR/tools.log"; } # docker exec options..., container
windows_in() { windows_on -e "DISPLAY=:$(cat "$DIR/$1.display")" -e "XAUTHORITY=$DIR/$1.xauth" "xlab-$1"; }
titles() { windows_in "$1" | cut -d' ' -f2-; }
own_windows() { windows_in "$1" | grep -vE '^0x[0-9a-f]* (Password box|Start-up picture): '; }
own_titles() { own_windows "$1" | cut -d' ' -f2-; }
# A test has nobody to type a password. Closing the box is the same as pressing Cancel.
close_boxes() { # name
  local id title
  while read -r id title; do
    event INFO "closed a password box during the test (${title#Password box: }); no password was given"
    inside "$1" xkill -id "$id" >>"$DIR/tools.log" 2>&1
  done < <(windows_in "$1" | grep '^0x[0-9a-f]* Password box: ')
}

# One message bus per window, shared by its programs. Without it a program finds the copy on your
# desktop and opens there. It must outlive launchers such as "code", which exit at once.
# Ref: https://dbus.freedesktop.org/doc/dbus-daemon.1.html
bus_start() { # name, display, key file
  : > "$DIR/$1.bus"
  command -v dbus-daemon >/dev/null || { event INFO "no dbus-daemon here; a program that is open on your desktop may open there"; return 0; }
  program_env "$1" "$2" "$3"
  "${ENV[@]}" dbus-daemon --session --fork --print-address=1 --print-pid=1 > "$DIR/$1.bus" 2>>"$DIR/tools.log"
}
bus_stop() { # name
  local pid=""
  [ -s "$DIR/$1.bus" ] && pid="$(awk 'NR == 2' "$DIR/$1.bus")"
  if [ -n "$pid" ] && grep -qs dbus-daemon "/proc/$pid/comm"; then kill "$pid"; fi
}
# Wayland would bypass the window, so toolkits are told to use X11. The accessibility helper is off:
# a screen reader on your desktop cannot reach it, and it would keep the terminal version open.
program_env() { # name, display, key file; sets ENV
  ENV=(env -u WAYLAND_DISPLAY -u SESSION_MANAGER XDG_SESSION_TYPE=x11 GDK_BACKEND=x11 QT_QPA_PLATFORM=xcb
    ELECTRON_OZONE_PLATFORM_HINT=x11 NO_AT_BRIDGE=1 GTK_A11Y=none "DISPLAY=:$2" "XAUTHORITY=$3")
  # These windows have no direct path to the graphics card (DRI3), so go straight to the processor
  # instead of trying the card first. Ref: https://docs.mesa3d.org/envvars.html
  ENV+=("LIBGL_ALWAYS_SOFTWARE=${LIBGL_ALWAYS_SOFTWARE:-1}")
  # The same for Vulkan: some card drivers crash here (Ivy Bridge did, in mpv), so use only Mesa's
  # processor driver. Without it a program finds no Vulkan and falls back to OpenGL.
  # Ref: https://github.com/KhronosGroup/Vulkan-Loader/blob/main/docs/LoaderDriverInterface.md
  ENV+=("VK_LOADER_DRIVERS_SELECT=${VK_LOADER_DRIVERS_SELECT:-*lvp*}")
  if [ -n "${TESTING:-}" ]; then ENV+=(MPV_VERBOSE=1); fi
  if [ -s "$DIR/$1.bus" ]; then ENV+=("DBUS_SESSION_BUS_ADDRESS=$(head -n 1 "$DIR/$1.bus")"); fi
  # Links open in the browser on your desktop, if there is one (not over ssh): scripts/desktop-bin/xdg-open
  local v
  if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    ENV+=("PATH=$HERE/scripts/desktop-bin:$PATH")
    for v in DISPLAY XAUTHORITY WAYLAND_DISPLAY SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS XDG_SESSION_TYPE \
      GDK_BACKEND QT_QPA_PLATFORM ELECTRON_OZONE_PLATFORM_HINT NO_AT_BRIDGE GTK_A11Y LIBGL_ALWAYS_SOFTWARE VK_LOADER_DRIVERS_SELECT; do
      [ -z "${!v:-}" ] || ENV+=("XLAB_DESKTOP_$v=${!v}")
    done
  fi
}
opened() { # link or file: log only the site or the file name, because sign-in links hold secrets
  local what="$1"
  case "$what" in *://*) what="${what%%\?*}"; what="${what%%#*}"; what="$(printf '%s' "$what" | cut -d/ -f1-3)" ;; *) what="${what##*/}" ;; esac
  event INFO "opened on your desktop: $what"; report
}
# VS Code and browsers allow one copy per profile, whatever the display. If one is open, use a
# second profile; otherwise use yours. Sets EXTRA. "process" is the name to look for (15 letters at most).
# Ref: https://code.visualstudio.com/docs/configure/command-line
own_profile() { # name, program
  local base="${2##*/}" process dir; EXTRA=()
  case "$base" in
    code|code-insiders|codium) process="$base" ;;
    firefox) process='firefox|firefox-bin' ;;
    chromium*) process='chromium|chromium-browse' ;;
    google-chrome*) process=chrome ;;
    brave*) process=brave ;;
    vivaldi*) process='vivaldi|vivaldi-bin' ;;
    microsoft-edge*) process=msedge ;;
    *) return 0 ;;
  esac
  [ -n "${TESTING:-}" ] || { command -v pgrep >/dev/null && ! pgrep -u "$(id -u)" -x "$process" >/dev/null && return 0; }
  dir="${XDG_DATA_HOME:-$HOME/.local/share}/xlab/$1-$base"
  mkdir -p "$dir" || return 0
  if [ "$base" = firefox ]; then EXTRA=(--profile "$dir"); else EXTRA=("--user-data-dir=$dir"); fi
  # Chromium can stop without a word. In a test, have it say why.
  # Ref: https://www.chromium.org/for-testers/enable-logging/
  case "${TESTING:-}$base" in 1chromium*|1google-chrome*|1brave*|1vivaldi*|1microsoft-edge*) EXTRA+=(--enable-logging=stderr --no-first-run --password-store=basic) ;; 1code*|1codium) EXTRA+=(--password-store=basic) ;; esac
  if [ -n "${TESTING:-}" ]; then event INFO "$base is tested with an empty profile, so yours is not touched: $dir"
  else event INFO "$base is already open, so this one gets its own profile, without your settings: $dir"; fi
}

# What a program needs because these windows have no graphics card. mpv turns down OpenGL and Vulkan that the
# processor draws, then tries every other output it knows, down to the card itself, and crashes there. It does
# the same on your own desktop with these settings ("xlab.sh compare"), so this is not a fault of 25.3.0.
# Ref: https://mpv.io/manual/stable/#video-output-drivers-x11
always() { case "${1##*/}" in mpv) echo "--vo=x11" ;; esac; }
# Options to try when a program crashes all the same.
others() { case "${1##*/}" in mpv) echo "--no-config --load-scripts=no" ;; esac; }
# Options that go right after the program's name, because files come last. Sets FIRST.
# A test sets NEEDS; otherwise it is what an earlier test found out.
first_options() { # program
  local need; FIRST=()
  [ -n "$(others "$1")" ] || return 0
  if [ -n "${TESTING:-}" ]; then need="$NEEDS"; else need="$(python3 "$HERE/scripts/program_tests.py" needs "${1##*/}")"; fi
  read -r -a FIRST <<< "$(always "$1") $need"
  if [ -n "$need" ]; then event INFO "${1##*/} gets $need, because it crashed here without it"; fi
  # Without this, mpv says nothing after its first few lines.
  case "${TESTING:-}${1##*/}" in 1mpv) FIRST+=(--terminal=yes) ;; esac
}

# In which function and library a program crashed, newest call first. systemd keeps this for your own
# programs and needs a moment to write it. Ref: https://www.freedesktop.org/software/systemd/man/latest/coredumpctl.html
crashed_in() { # process id
  local i where=""
  [ -n "$1" ] && command -v coredumpctl >/dev/null || return 0
  for i in $(seq 1 15); do
    where="$(coredumpctl info --no-pager "$1" 2>>"$DIR/tools.log" | awk '
      /Stack trace of thread/ { if (seen++) exit; next }
      seen && $1 ~ /^#[0-9]+$/ { lib = $4; gsub(/[()]/, "", lib); if (lib == "n/a") lib = "unknown code"; sub(/^.*\//, "", lib)
        printf "%s%s", (n++ ? " < " : ""), ($3 == "n/a" ? lib : $3 " (" lib ")"); if (n == 6) exit }')"
    if [ -n "$where" ]; then printf '%s\n' "$where"; return 0; fi
    sleep 1
  done
}
# pkexec asks for the administrator password in a box on your desktop.
# Ref: https://www.freedesktop.org/software/polkit/docs/latest/pkexec.1.html
wants_admin() { # name
  local sid; sid="$(cat "$DIR/$1.pid")"
  [ -n "$sid" ] && command -v pgrep >/dev/null && pgrep -s "$sid" -x pkexec >/dev/null
}

# Runs for the life of a window and reports what is in it. The X server announces each change, so
# this waits instead of asking again and again.
watch() { # name, container id
  local t old=""
  inside "$1" xprop -root -spy _NET_CLIENT_LIST _NET_ACTIVE_WINDOW | while read -r _; do
    sleep 0.3
    t="$(titles "$1" | paste -sd'|' | cut -c1-200)"
    [ "$t" = "$old" ] && continue
    old="$t"; printf '%s\n' "$t" > "$DIR/$1.title"
    [ -z "$t" ] || : > "$DIR/used-window"
    report
  done
  # A new window may already have this name. Then its files are not ours to remove.
  if [ "$(window_id "$1")" = "${2:-}" ]; then bus_stop "$1"; forget "$1"; fi
  event INFO "window $1 closed"; report
}
window_id() { if [ -s "$DIR/$1.id" ]; then cat "$DIR/$1.id"; fi; }

# A name is not free while docker still removes the old container, which can take a while on a slow disk.
# Normally "stop" has renamed it already; this is for a window that you closed by hand. After 60 s, remove it.
free_name() { # name
  local i
  for i in $(seq 1 240); do
    [ -n "$(docker ps -aq --filter "name=^xlab-$1\$")" ] || return 0
    sleep 0.25
  done
  event INFO "removing what is left of window $1"
  docker rm -f "xlab-$1" >/dev/null
}

attend() { # name: give a window its message bus and its watcher
  bus_start "$1" "$(cat "$DIR/$1.display")" "$DIR/$1.xauth"
  setsid bash "$HERE/scripts/xlab.sh" _watch "$1" "$(window_id "$1")" >>"$DIR/tools.log" 2>&1 </dev/null &
}

# Two windows that open at the same moment would pick the same display number, so they take turns.
start_window() { # name
  local rc
  exec 9>"$DIR/start.lock"
  if command -v flock >/dev/null; then flock 9; fi
  open_window "$1"; rc=$?
  if command -v flock >/dev/null; then flock -u 9; fi
  exec 9>&-
  return "$rc"
}

open_window() { # name
  if running "$1"; then
    [ -e "$DIR/$1.bus" ] || attend "$1"  # opened by an earlier version of this script
    return 0
  fi
  need docker
  [ -n "${DISPLAY:-}" ] || { event FAILURE "no desktop here (DISPLAY is empty). Over ssh, use: xlab.sh sixel PROGRAM"; return 2; }
  build || return 2
  local n i id why auth="$DIR/$1.xauth"
  free_name "$1" || return 2
  n="$(free_display)" && new_key "$auth" "$n" || return 2
  : > "$DIR/tools.log"; SECONDS=0
  local docker_took
  id="$(desktop -d --name "xlab-$1" "$IMAGE" \
    Xephyr ":$n" -screen "$SIZE" -resizeable -title "$1 (XLibre 25.3.0)" -nolisten tcp -auth "$auth")" || { event FAILURE "docker could not start the 25.3.0 window $1; the reason is above"; return 2; }
  docker_took="$SECONDS"
  echo "$id" > "$DIR/$1.id"; echo "$n" > "$DIR/$1.display"
  for i in $(seq 1 60); do
    inside "$1" xdpyinfo >"$DIR/tools.log" 2>&1 && break
    if ! docker container inspect "$id" >>"$DIR/tools.log" 2>&1; then
      # It has ended, and Docker removed what it said along with it. So once more, for at most 5 s, to hear why.
      why="$(desktop "$IMAGE" timeout 5 Xephyr ":$n" -screen "$SIZE" -nolisten tcp -auth "$auth" 2>&1 | grep . | tail -n 1)"
      event FAILURE "the 25.3.0 window $1 ended at once: ${why:-it gave no reason} (your desktop: $DISPLAY)"; forget "$1"; return 2
    fi
    sleep 0.25
  done
  if [ "$i" -eq 60 ]; then event FAILURE "the 25.3.0 window $1 did not open:"; docker logs "xlab-$1" >&2; tail -n 3 "$DIR/tools.log" >&2; stop "$1"; return 2; fi
  docker exec -d -e "DISPLAY=:$n" -e "XAUTHORITY=$auth" "xlab-$1" openbox || return 2
  # A program that opens while the window manager is starting can stay invisible (seen with GTK).
  for i in $(seq 1 40); do inside "$1" xprop -root _NET_SUPPORTING_WM_CHECK 2>&1 | grep -q 'window id' && break; sleep 0.1; done
  sleep 1
  attend "$1"
  event SUCCESS "window $1 is open on display :$n, XLibre 25.3.0, after ${SECONDS} s (${docker_took} s of that was docker)"
}

first_program() { python3 "$HERE/scripts/host_probe.py" --programs | head -n 1 | cut -f1; }

reason() { # log file: the line that sounds most like an explanation
  grep -aim1 -E 'unexpected error|fatal error' "$1" | cut -c1-200 | grep . && return 0
  grep -aiE 'error|unsupported|require|cannot|could not|failed|no such|unable|missing' "$1" | grep -avE 'libEGL warning|VDPAU|Configuration:|List of enabled|Setting option|Skipped exception|^scripts/|/xlab.sh: line' | tail -n 1 | cut -c1-200
}
ending() { # exit code, log file: how a program ended, in words, with its own explanation if it gave one
  local how="stopped with code $1" why
  if [ "$1" -gt 128 ]; then how="crashed (signal $(kill -l $(($1 - 128))))"; fi
  case "$1" in 129|130|137|143) how="was stopped (signal $(kill -l $(($1 - 128))))" ;; esac
  why="$(reason "$2")"
  if [ -n "$why" ]; then printf '%s: %s' "$how" "$why"
  elif [ -s "$2" ]; then printf '%s before it showed a window' "$how"
  else printf '%s before it showed a window, without a message' "$how"; fi
}

belongs() { # program, command that prints a WM_CLASS: is that window the program's?
  local base="${1##*/}" class; shift
  class="$("$@" 2>>"$DIR/tools.log" </dev/null | cut -d'"' -f2)"
  base="${base,,}"; class="${class,,}"
  [ -n "$class" ] && [[ "$class" == *"$base"* || "$base" == *"$class"* ]]
}

# Does this program need a terminal around it, as htop does? Its menu entry says so.
# Ref: https://specifications.freedesktop.org/desktop-entry-spec/latest/recognized-keys.html
in_terminal() { # program
  local d dirs files=()
  IFS=: read -r -a dirs <<< "${XDG_DATA_HOME:-$HOME/.local/share}:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
  for d in "${dirs[@]}"; do
    for d in "$d"/applications/*.desktop; do if [ -r "$d" ]; then files+=("$d"); fi; done
  done
  [ "${#files[@]}" -gt 0 ] || return 1
  awk -v want="${1##*/}" 'FNR == 1 { exe = term = "" } /^\[/ { main = /^\[Desktop Entry\]/ }
    main && /^Exec=/ { split(substr($0, 6), word, " "); exe = word[1]; gsub(/"/, "", exe); sub(/.*\//, "", exe) }
    main && /^Terminal=true/ { term = 1 }
    term && exe == want { found = 1; exit } END { exit !found }' "${files[@]}"
}
# The first terminal that you have, with the option that makes it run a program. Sets TERM_WORDS.
a_terminal() {
  local line
  for line in "xfce4-terminal --disable-server -x" "konsole -e" "kitty" "alacritty -e" "xterm -e" "wezterm start --"; do
    read -r -a TERM_WORDS <<< "$line"
    if command -v "${TERM_WORDS[0]}" >/dev/null; then TERM_WORDS[0]="$(command -v "${TERM_WORDS[0]}")"; return 0; fi
  done
  return 1
}

# Each start has its own log and its own file for the exit code. A program that is still ending must
# not write into those of the next one: that made Chromium and Firefox look as if they had failed.
run() { # name, program
  local LOG CODE rc; BLAME=""
  STARTS=$((${STARTS:-0} + 1)); CODE="$DIR/${1:-}.$$.$STARTS.exit"; LOG="$DIR/${1:-}.log"
  if [ -n "${2:-}" ]; then LOG="$DIR/$1-$(basename -- "$2").log"; fi
  start_program "$@"; rc=$?
  rm -f -- "${CODE:?}"
  if [ "$rc" -eq 1 ] && [ -z "$ADMIN" ] && ask_service "${2:-}"; then
    event INFO "so ${2##*/} gets a second try"
    start_program "$@"; rc=$?
    rm -f -- "${CODE:?}"
  fi
  return "$rc"
}

MASKS=(/etc/systemd/system /run/systemd/system)
off_since() { # unit: the day on which somebody masked it, from the link that "systemctl mask" makes, or nothing
  local folder
  for folder in "${MASKS[@]}"; do
    if [ -L "$folder/$1.service" ]; then stat -c %.10y "$folder/$1.service"; return 0; fi
  done
}

# dnfdragora does its work through a service of this computer. It waits 25 s for it, and then says only that there was "an
# error". Asked directly, with more patience, the service starts, or the message bus says why it cannot.
# Ref: https://www.freedesktop.org/software/systemd/man/latest/busctl.html
ask_service() { # program: 0 if its service answers. Otherwise WHY gets the reason
  local unit said wrote label="${1##*/}" began="$SECONDS"
  case "$label" in dnfdragora) unit=dnf5daemon-server; set -- org.rpm.dnf.v0 /org/rpm/dnf/v0 org.rpm.dnf.v0.SessionManager open_session 'a{sv}' 0 ;; *) return 1 ;; esac
  command -v busctl >/dev/null || { event INFO "its service $unit cannot be asked, because busctl is not installed"; return 1; }
  event INFO "asking its service $unit directly, for up to 2 minutes"
  if said="$(busctl --system --timeout=120 call "$@" 2>&1)"; then event SUCCESS "$unit answers, after $((SECONDS - began)) s"; return 0; fi
  event FAILURE "$unit, after $((SECONDS - began)) s: $said"
  if [[ "$said" == *masked* ]]; then
    # An administrator did that, perhaps for a good reason, so it is only told. The link has the date.
    # Ref: https://www.freedesktop.org/software/systemd/man/latest/systemctl.html#mask%20UNIT%E2%80%A6
    wrote="$(off_since "$unit")"
    BLAME=service; WHY="its service $unit is switched off on this computer${wrote:+ since $wrote}. To allow it again: sudo systemctl unmask $unit"
    event INFO "$label: $WHY"
    return 1
  fi
  WHY="${WHY% }. Asked directly, its service $unit says: $said"
  if command -v journalctl >/dev/null; then
    wrote="$(journalctl -q --no-pager -o cat -u "$unit" --since "-5min" 2>&1 | tail -n 12)"
    say "The journal of $unit, last 5 minutes: ${wrote:-nothing that your login may read}"
  fi
  return 1
}

start_program() { # name, program
  valid "${1:-}" || return 2
  local name="$1" i id t before desk code=""; shift
  if [ "$#" -eq 0 ]; then
    local pick; pick="$(first_program)"
    if [ -n "$pick" ]; then read -r -a pick <<< "$pick"; set -- "${pick[@]}"; say "picked $1; see xlab.sh apps for others"; fi
  fi
  local label="${1:-xterm}"; label="${XLAB_LABEL:-${label##*/}}"
  if [ "$#" -gt 0 ]; then
    program "$1"; set -- "$(command -v "$1")" "${@:2}"
    if in_terminal "$1"; then
      a_terminal || { event FAILURE "$label needs a terminal, and none that xlab.sh knows is installed. For example the package xterm"; return 2; }
      set -- "${TERM_WORDS[@]}" "$@"
    fi
  fi
  start_window "$name" || return 2
  before="$(own_windows "$name" | wc -l)"; desk="$(windows_on "xlab-$name")"
  rm -f -- "${LOG:?}"; : > "$LOG"; : > "$CODE"; : > "$DIR/$name.pid"; SECONDS=0
  local mark="$name.$$.$STARTS" gone=0
  local limit="${LIMIT:-60}" tell=15 asked="" admin=0 typed=0; WHY=""; ENDED=0; ADMIN=""; AS_ROOT=""
  if [ "$#" -eq 0 ]; then
    event INFO "no graphical programs found in your menus, so $name opens a terminal from the container"
    docker exec -d -e "DISPLAY=:$(cat "$DIR/$name.display")" -e "XAUTHORITY=$DIR/$name.xauth" "xlab-$name" xterm
  else
    own_profile "$name" "$1"; first_options "$1"; set -- "$1" "${FIRST[@]}" "${@:2}"
    program_env "$name" "$(cat "$DIR/$name.display")" "$DIR/$name.xauth"
    # An editor under test starts empty. With your settings it could open your last files again, and the test types.
    # Ref: https://specifications.freedesktop.org/basedir-spec/latest/ and https://docs.gtk.org/gio/overview.html
    if [ -n "${EMPTY:-}" ]; then ENV+=("XDG_CONFIG_HOME=$EMPTY/config" "XDG_DATA_HOME=$EMPTY/data" "XDG_STATE_HOME=$EMPTY/state" GSETTINGS_BACKEND=memory); fi
    event INFO "starting in $name: $* ${EXTRA[*]}"
    # All output goes to the file, so "xlab.sh ... | tee" ends when this script does, not with the program.
    ( "${ENV[@]}" "XLAB_RUN=$mark" setsid bash -c 'echo $$ > "$1"; shift; exec "$@"' xlab "$DIR/$name.pid" "$@" "${EXTRA[@]}"
      rc=$?; if [ -e "$CODE" ]; then echo "$rc" > "$CODE"; fi ) >"$LOG" 2>&1 </dev/null &
  fi
  # Success means that a window appeared, not that a process exists: launchers such as "code" exit at once.
  for i in $(seq 1 999); do
    [ "$SECONDS" -lt "$limit" ] || break
    if [ "$SECONDS" -lt 10 ]; then sleep 0.7; else sleep 2; fi  # each look costs time that a slow program needs
    # Any event makes the window manager look again at windows it has not framed yet.
    inside "$name" xprop -root -f XLAB 32c -set XLAB "$i" || { event FAILURE "window $name was closed"; return 1; }
    t="$(titles "$name")"
    case "$t" in *"Password box: "*)
      if [ -n "${TESTING:-}" ]; then close_boxes "$name"
      elif [ -z "$asked" ]; then asked=1; event INFO "a password box is open in $name. Type the password there, or press Cancel in it"; report; fi
      if [ "$limit" -lt 300 ]; then limit=$((SECONDS + 60)); fi ;;
    esac
    t="$(printf '%s\n' "$t" | grep -vE '^(Password box|Start-up picture): ')"
    if [ -n "$t" ] && [ "$(printf '%s\n' "$t" | wc -l)" -gt "$before" ]; then
      echo "$label" > "$DIR/$name.program"
      # Your typing is not part of how long the program took.
      if [ "$asked" = admin ]; then SECONDS=$((SECONDS - typed)); fi
      OPENED_AFTER="$SECONDS"
      event SUCCESS "$label is visible in $name after ${SECONDS} s: $(printf '%s\n' "$t" | tail -n 1)"; report
      return 0
    fi
    # Did it open on your desktop instead?
    while read -r id t; do
      case "$desk" in *"$id"*) continue ;; esac
      if belongs "$1" docker exec "xlab-$name" xprop -id "$id" WM_CLASS; then
        event FAILURE "${1##*/} opened on your desktop, not in $name: $t. Close the copy on your desktop, then run this again"; report
        return 1
      fi
    done < <(windows_on "xlab-$name")
    if [ -s "$CODE" ]; then code="$(cat "$CODE")"; fi
    # Twice in a row, because an administrator rule may let it through without a question.
    if wants_admin "$name"; then admin=$((admin + 1)); typed="$SECONDS"; AS_ROOT=1; else admin=0; fi
    if [ "$admin" -eq 2 ]; then
      asked=admin; limit=$((SECONDS + 300)); tell=$((SECONDS + 30))
      event INFO "$label asks for the administrator password, in a box on your desktop. Type it there, or press Cancel. Waiting up to 5 minutes"
      printf '\a' >&2; report
    elif [ "$admin" -eq 0 ] && [ "$asked" = admin ] && [ -z "$code" ]; then
      asked=answered; SECONDS=0; limit="${LIMIT:-60}"; tell=15; event INFO "the password box is closed; waiting for $label"
    fi
    if [ -n "$code" ] && [ "$code" != 0 ] && [ "$i" -gt 3 ]; then break; fi
    # It ended without an error and left nothing behind. Allow 6 s for one that the message bus starts.
    if [ "$code" = 0 ] && [ "$before" -eq 0 ] && ! alive "$mark"; then
      [ "$gone" -ne 0 ] || gone="$SECONDS"
      if [ $((SECONDS - gone)) -ge 6 ]; then break; fi
    fi
    # Many programs keep one copy: started again, they hand over to it without a new window. Most end
    # then; some, such as "kate -b", stay until you close the file.
    if [ "$before" -gt 0 ] && { { [ "$code" = 0 ] && [ "$i" -ge 6 ]; } || [ "$SECONDS" -ge 10 ]; }; then
      while read -r id t; do
        if belongs "$1" inside "$name" xprop -id "$id" WM_CLASS; then
          echo "${1##*/}" > "$DIR/$name.program"
          event SUCCESS "${1##*/} is already open in $name: $t"; report; return 0
        fi
      done < <(windows_in "$name")
    fi
    if [ "$SECONDS" -ge "$tell" ]; then say "still waiting for $([ "$admin" -lt 2 ] || echo 'your password for ')${label}: ${SECONDS} s of ${limit}${code:+ (its first process has ended, as launchers do)}"; tell=$((SECONDS + 15)); fi
  done
  if [ -n "$code" ] && [ "$code" != 0 ]; then
    sleep 0.5; ENDED="$code"; WHY="$(ending "$code" "$LOG")"
    case "$code$asked" in 126a*|127a*) ADMIN=1; WHY="did not start, because the administrator password was not given" ;; esac
    case "$code" in 132|134|135|136|139) t="$(crashed_in "$(cat "$DIR/$name.pid")")"; [ -z "$t" ] || WHY="crashed (signal $(kill -l $((code - 128)))) in: $t" ;; esac
  elif [ "$admin" -ge 2 ]; then
    ADMIN=1; WHY="did not start, because the administrator password was not given within 5 minutes"
    pkill -TERM -s "$(cat "$DIR/$name.pid")" 2>>"$DIR/tools.log"
  elif [ "$code" = 0 ]; then WHY="$(reason "$LOG")"; WHY="ended by itself after ${SECONDS} s without a window${WHY:+: $WHY}"
    [ -s "$LOG" ] || WHY="$WHY. It gave no reason; some programs need a file to open"
  else WHY="showed no window in $name within ${SECONDS} s. If it appears later, the page will show it"; fi
  if [ -n "$ADMIN" ]; then event INFO "$label $WHY"; else event FAILURE "$label $WHY"; fi
  report
  if [ -s "$LOG" ]; then say "Its last messages, from $LOG:"; tail -n 8 "$LOG" >&2; fi
  say "To try another program: xlab.sh apps"
  return 1
}

# Wait until the newest window looks the same three times in a row and no start-up picture is left,
# for at most 45 s. Leaves its picture in FILE and prints how many colors it has, and when its title
# last changed: LibreOffice shows "LibreOffice 25.8" long before there is a document.
settle() { # name, file, title so far, seconds so far
  local now title="$3" since="$4" id look="" last="" same=0 found=0 until=$((SECONDS + 45))
  while [ "$SECONDS" -lt "$until" ] && [ "$same" -lt 2 ]; do
    sleep 1.5
    close_boxes "$1"
    id="$(own_windows "$1" | tail -n 1 | cut -d' ' -f1)"
    [ -n "$id" ] && inside "$1" xwd -silent -id "$id" > "$2.new" 2>>"$DIR/tools.log" || continue
    mv "$2.new" "$2"; look="$(python3 "$HERE/scripts/program_tests.py" look "$2")"; found="${look% *}"
    if [ "$look" = "$last" ] && [ "$found" -gt 1 ]; then same=$((same + 1)); else same=0; fi
    last="$look"
    now="$(own_titles "$1" | tail -n 1)"
    if [ "$now" != "$title" ]; then title="$now"; since="$SECONDS"; fi
  done
  echo "$found $since"
}

# Ask every window to close, and cut off those that do not after PATIENCE half seconds. A program that runs
# as administrator gets a minute, because it may have to undo what it did to your system first.
close_windows() { # name, patience, "keep" to leave them open after that
  local i id ids
  for i in $(seq 1 "$(($2 + 10))"); do
    ids="$(windows_in "$1" | cut -d' ' -f1)"; [ -n "$ids" ] || return 0
    if [ "$i" -eq 9 ] && [ "$2" -gt 8 ]; then say "still open in $1: $(titles "$1" | paste -sd'|'). If it asks something, answer it there within $((($2 - 8) / 2)) s"; fi
    if [ "$i" -gt "$2" ] && [ -n "${3:-}" ]; then return 1
    elif [ "$i" -gt "$2" ]; then
      for id in $ids; do inside "$1" xkill -id "$id" >>"$DIR/tools.log" 2>&1; done
    # Ask once, or your answer box would be closed as well. In a test nobody answers, so ask again.
    elif [ "$i" -eq 1 ] || { [ -n "${TESTING:-}" ] && [ $((i % 6)) -eq 1 ]; }; then
      # shellcheck disable=SC2086
      DISPLAY=":$(cat "$DIR/$1.display")" XAUTHORITY="$DIR/$1.xauth" python3 "$HERE/scripts/close_windows.py" $ids >>"$DIR/tools.log" 2>&1
    fi
    sleep 0.5
  done
}

# Does the program answer the keyboard? Presses F10 (menu), then Shift+Tab (the field before), then Escape. None
# of these starts, deletes or writes anything. Letters are commands in some mail programs, and Tab is text in an
# editor: GNOME Text Editor kept it as a draft. Prints yes, no, moves (the picture changes by itself) or error.
reacts() { # name, file
  local seen=() key i
  for i in 1 2 3 4 5 6; do seen+=("$(screen "$1" "$2")"); sleep 0.4; done
  # A blinking cursor gives two pictures. More than two means a clock, a game or a video.
  [ "$(printf '%s\n' "${seen[@]}" | sort -u | wc -l)" -le 2 ] || { echo moves; return 0; }
  for key in F10 Shift+Tab; do
    keys "$1" "$key" || { echo error; return 0; }
    sleep 1
    i="$(screen "$1" "$2")"
    if ! printf '%s\n' "${seen[@]}" | grep -qxF -- "$i"; then keys "$1" Escape; echo yes; return 0; fi
  done
  keys "$1" Escape; echo no
}
screen() { # name, file: a short name for what the whole window shows now
  inside "$1" xwd -silent -root > "$2.root" 2>>"$DIR/tools.log"
  python3 "$HERE/scripts/program_tests.py" look "$2.root"; : > "$2.root"
}
keys() { # name, keys
  DISPLAY=":$(cat "$DIR/$1.display")" XAUTHORITY="$DIR/$1.xauth" python3 "$HERE/scripts/press_keys.py" "${@:2}" 2>>"$DIR/tools.log"
}

# Text editors get a harder test: type a sentence, press Ctrl+S, and look at the file itself. The file decides, not
# the picture. Each has its own way to save under a new name, so the file exists before.
EDITORS="kate kwrite mousepad gnome-text-editor gedit xed pluma geany featherpad"
FIRST_LINE="Made by xlab.sh test."
# LibreOffice Writer gets a file in its own format, as plain text: .fodt. For .txt it would ask about the format.
# Ref: https://docs.oasis-open.org/office/OpenDocument/v1.3/OpenDocument-v1.3-part3-schema.html
test_file() { # folder, program and options; prints the file's name
  case "${2##*/}${3:-}" in
    libreoffice--writer)
      # New settings make it greet you in a window of its own, which would catch the typing.
      mkdir -p "$1/config/libreoffice/4/user"
      printf '%s' '<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="FirstRun" oor:op="fuse"><value>false</value></prop></item><item oor:path="/org.openoffice.Setup/Product"><prop oor:name="ooSetupLastVersion" oor:op="fuse"><value>'"$("$2" --version | cut -d' ' -f2 | cut -d. -f1,2)"'</value></prop></item></oor:items>' > "$1/config/libreoffice/4/user/registrymodifications.xcu"
      printf '%s' '<?xml version="1.0" encoding="UTF-8"?><office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text"><office:body><office:text><text:p>'"$FIRST_LINE"'</text:p></office:text></office:body></office:document>' > "$1/typing-test.fodt"; echo "$1/typing-test.fodt" ;;
    *) printf '%s\n' "$FIRST_LINE" > "$1/typing-test.txt"; echo "$1/typing-test.txt" ;;
  esac
}
SENTENCE="Xlibre types and saves"
edits() { # program and options: is it one of them, and was it named without a file?
  local w
  if [ "${1##*/}" = libreoffice ]; then [ "$#" = 2 ] && [ "$2" = --writer ]; return; fi
  case " $EDITORS " in *" ${1##*/} "*) ;; *) return 1 ;; esac
  for w in "${@:2}"; do case "$w" in -*) ;; *) return 1 ;; esac; done
}
# Prints saves, lost, or error. The title must name the file first, so that nothing is typed anywhere else.
writes() { # name, file
  local i before after
  before="$(cat "$2")"
  own_titles "$1" | grep -qF -- "${2##*/}" || { echo "no window shows the test file" >> "$DIR/tools.log"; echo error; return 0; }
  keys "$1" "type=$SENTENCE" || { echo error; return 0; }
  sleep 1; keys "$1" Control+s
  for i in $(seq 1 20); do
    after="$(cat "$2")"
    # Exactly this sentence was added, once, and the rest is as it was.
    if [ "$after" != "$before" ] && [ "${after/"$SENTENCE"/}" = "$before" ]; then echo saves; return 0; fi
    # Writer adds its styles to the file, so there the sentence must stand right before the first line.
    case "$2$(printf '%s' "$after" | awk '{ gsub(/<[^>]*>/, "") } 1')" in *.fodt*"$SENTENCE$FIRST_LINE"*) echo saves; return 0 ;; esac
    sleep 0.5
  done
  echo lost
}

# After a test: wait until the program has ended, so that it does not slow down or disturb the next one.
# It was started in a session of its own, so this cannot reach anything else.
finish_program() { # name, label
  local sid i; sid="$(cat "$DIR/$1.pid")"
  [ -n "$sid" ] && command -v pgrep >/dev/null || return 0
  if [ -n "${AS_ROOT:-}" ]; then
    for i in $(seq 1 120); do
      in_session "$sid" >/dev/null || break
      if [ "$i" -eq 20 ]; then say "waiting for $2 to undo its changes and end"; fi
      sleep 0.5
    done
    case "$2$ADMIN" in
      gparted) leftovers ;;
      *) if in_session "$sid" >/dev/null; then event INFO "$2 still runs as administrator: $(in_session "$sid" | paste -sd','). To end it: sudo pkill -s $sid"; fi ;;
    esac
    return 0
  fi
  for i in $(seq 1 40); do
    in_session "$sid" >/dev/null || return 0
    if [ "$i" -eq 20 ]; then say "still ending; asking it to stop"; pkill -TERM -s "$sid" 2>>"$DIR/tools.log"; fi
    if [ "$i" -eq 36 ]; then pkill -KILL -s "$sid" 2>>"$DIR/tools.log"; fi
    sleep 0.5
  done
}

# While it runs, gparted keeps your disks from being mounted and switches some device rules off. It undoes
# both when it ends normally. This only looks. Both also end with a restart, because /run is emptied then.
# Ref: /usr/bin/gparted, which is a readable script
leftovers() {
  local found="" text
  text="$(pgrep -a -x gpartedbin)"
  if [ -n "$text" ]; then found=1; event FAILURE "gparted still runs as administrator: process $text"; fi
  if command -v systemctl >/dev/null; then
    text="$(systemctl list-unit-files --state=masked-runtime --type=mount --no-legend --no-pager | awk '{ print $1 }' | paste -sd' ')"
    if [ -n "$text" ]; then found=1; event FAILURE "these disks cannot be mounted until you restart, or run: sudo systemctl --runtime unmask -- $text"; fi
  fi
  if [ -d /run/udev/rules.d ]; then
    text="$(find /run/udev/rules.d -name '*.rules' -size 0 | paste -sd' ')"
    if [ -n "$text" ]; then found=1; event FAILURE "these device rules are off until you restart, or run: sudo rm $text"; fi
  fi
  if [ -z "$found" ]; then event SUCCESS "gparted left nothing behind: no process, blocked disk or switched-off device rule"; fi
  report
  [ -z "$found" ]
}

# Is anything that this start brought to life still there? Launchers such as "code" end at once and leave
# their program behind in a session of its own, but every descendant inherits the mark in its environment.
# Ref: https://man7.org/linux/man-pages/man5/proc_pid_environ.5.html
alive() { # mark
  local f
  for f in /proc/[0-9]*/environ; do
    if [ -r "$f" ] && grep -qsz "^XLAB_RUN=$1\$" "$f"; then return 0; fi
  done
  return 1
}
# Programs still in this session. Helpers of the message bus do not count: a program that runs as
# administrator starts its own (dbus-launch), and they stay without doing anything.
# Ref: https://dbus.freedesktop.org/doc/dbus-launch.1.html
in_session() { # session
  pgrep -l -s "$1" | grep -vE ' (dbus-(launch|daemon|broker.*)|at-spi.*|dconf-service|gvfsd.*)$'
}

# Try several programs without watching. "Opened" needs a window with more than one color in it: a
# window can exist and stay empty. Whether the program works well is for you to say, on the page.
try_all() { # programs
  local TESTING=1 LIMIT=120 NEEDS="" name=test cmd words again worked list=() admin=0 label i n=0 ok=0 shot="$DIR/test.xwd" found status text took told log why typed asked EMPTY="" file=()
  # "next" stands for the next 6 untested ones, "all" for every untested one. One window does for all.
  [ "$#" -gt 0 ] || set -- next
  asked="$*"
  for cmd in "$@"; do
    if [ "$cmd" = again ]; then mapfile -t words < <(python3 "$HERE/scripts/program_tests.py" failed); list+=("${words[@]}"); continue; fi
    if [ "$cmd" = editors ]; then
      n=0; for i in $EDITORS; do if command -v "$i" >/dev/null; then list+=("$i"); n=1; fi; done
      if command -v libreoffice >/dev/null; then list+=("libreoffice --writer"); n=1; fi
      if [ "$n" = 0 ]; then say "no program for this test is installed. It knows: $EDITORS, LibreOffice Writer"; [ "$#" -gt 1 ] || return 0; fi
      continue
    fi
    case "$cmd" in next) n=6 ;; all) n=999 ;; *) list+=("$cmd"); continue ;; esac
    mapfile -t words < <(python3 "$HERE/scripts/host_probe.py" --untested | head -n "$n" | cut -f1); list+=("${words[@]}")
  done
  set -- "${list[@]}"; n=0
  [ "$#" -gt 0 ] || { python3 "$HERE/scripts/program_tests.py" summary >&2
    if [ "$asked" = again ]; then say "No test has failed, so there is nothing to repeat."; else say "Nothing is left to test. To repeat what failed: xlab.sh test again. For one program: xlab.sh test PROGRAM"; fi; return 0; }
  start_window "$name" || return 2
  event INFO "testing $# programs"
  for cmd in "$@"; do
    n=$((n + 1)); read -r -a words <<< "$cmd"; label="${words[0]##*/}"
    case "${words[1]:-}" in --*) label="$label ${words[1]}" ;; esac  # libreoffice --draw is not libreoffice
    say ""; say "--- $n of $#: $cmd"
    running "$name" || { event FAILURE "the test window was closed, so $(($# - n + 1)) programs were not tested"; return 1; }
    : > "$shot"; status=""; found=0; took=0; told=""; typed=""; OPENED_AFTER=0; EMPTY=""; file=()
    if ! command -v "${words[0]}" >/dev/null; then status=missing; text="not installed"
    else
      worked=""; NEEDS=""
      if edits "${words[@]}"; then
        # In memory, and gone when you log out.
        EMPTY="$(mktemp -d "$DIR/editor.XXXXXX")"; mkdir -p "$EMPTY/config" "$EMPTY/data" "$EMPTY/state"
        file=("$(test_file "$EMPTY" "${words[@]}")")
        event INFO "$label is tested with empty settings and a file of its own, so yours are not touched"
      fi
      if run "$name" "${words[@]}" "${file[@]}"; then worked=1
      elif [ "$ENDED" -gt 128 ]; then
        mapfile -t again < <(others "${words[0]}")
        for NEEDS in "${again[@]}"; do
          finish_program "$name"
          if run "$name" "${words[@]}"; then worked=1; break; fi
        done
      fi
    fi
    if [ "${status:-}" = missing ]; then :
    elif [ -z "$worked" ]; then status=failed; told=1; text="$WHY"; NEEDS=""
      if [ -n "$ADMIN" ]; then status=admin; admin=$((admin + 1)); fi
    else
      status=opened; text="$(own_titles "$name" | tail -n 1)"; took="$OPENED_AFTER"
      read -r found took < <(settle "$name" "$shot" "$text" "$took"); text="$(own_titles "$name" | tail -n 1)"
      if [ -n "$text" ]; then event INFO "$label settled on: $text, after $took s"; fi
      if [ -z "$text" ]; then status=failed; text="its window closed again"
      elif [ "$found" -eq 0 ]; then text="$text (no picture could be taken)"
      elif [ "$found" -eq 1 ]; then
        status=empty; text="its window stayed empty"; log="$DIR/$name-${words[0]##*/}.log"
        if [ -s "$log" ]; then say "Its last messages, from $log:"; tail -n 12 "$log" >&2; why="$(reason "$log")"; text="$text${why:+: $why}"; fi
      fi
    fi
    # Never press keys in a program that runs as administrator.
    if [ "$status" = opened ] && [ -z "$AS_ROOT" ]; then
      if [ -n "$EMPTY" ]; then typed="$(writes "$name" "${file[0]}")"; else typed="$(reacts "$name" "$shot")"; fi
      case "$typed" in saves) event SUCCESS "$label: a typed sentence is in the saved file" ;;
        lost) event INFO "$label: the typed sentence did not reach the file as it should. The file says: $(head -c 120 "${file[0]}" | paste -sd'|')" ;;
        yes) event INFO "$label answers the keyboard" ;; no) event INFO "$label showed no reaction to F10 or Shift+Tab; some programs do not use them" ;;
        moves) event INFO "$label: keyboard not tested, because its picture changes all the time" ;; *) event INFO "$label: keyboard not tested: $(tail -n 1 "$DIR/tools.log" | cut -c1-150)"; typed="" ;; esac
    fi
    python3 "$HERE/scripts/program_tests.py" save "$label" "$status" "$took" "$text" "$shot" "$cmd" "$NEEDS" "$typed" || say "this result was not saved"
    if [ "$status" = failed ] && [ -n "$BLAME" ]; then python3 "$HERE/scripts/program_tests.py" cause "$label" "$BLAME" || say "its cause was not saved"; fi
    if [ "$status" = opened ]; then ok=$((ok + 1)); elif [ -z "$told" ]; then event FAILURE "$label: $text"; fi
    report
    # Close its windows before the next one.
    close_windows "$name" "$([ -n "$AS_ROOT" ] && echo 120 || echo 8)"
    finish_program "$name" "$label"
  done
  rm -f -- "${shot:?}" "${shot:?}.root"
  stop "$name"
  text="$ok of $# programs opened"; if [ "$admin" -gt 0 ]; then text="$text; $admin did not get the administrator password"; fi
  if [ "$ok" -eq "$#" ]; then event SUCCESS "$text"; elif [ "$((ok + admin))" -eq "$#" ]; then event INFO "$text"; else event FAILURE "$text"; fi
  report; python3 "$HERE/scripts/program_tests.py" summary >&2; say "Pictures and details are on the page, in step 1."
  if [ -n "$(python3 "$HERE/scripts/program_tests.py" unexplained)" ]; then say "To find out whether 25.3.0 is to blame: scripts/xlab.sh compare"; fi
  [ "$((ok + admin))" -eq "$#" ]
}

# Does a program show a window on your own desktop? "same" keeps every setting of the 25.3.0 windows, so only
# the X server differs. "normal" starts it as your menu does.
# Returns 0 yes, 1 no or only an empty window, 2 no password given, 3 cannot tell: it is open there already.
on_desktop() { # container with your desktop's key, same|normal, program
  local box="$1" mode="$2" key="${XAUTHORITY:-$HOME/.Xauthority}" mark before i id title new="" code="" gone=0 limit=120 rc=1 asked="" open=""; shift 2
  local CODE="$DIR/compare.$$.exit" LOG="$DIR/compare-${1##*/}.log"
  mark="compare.$$.$mode.$SECONDS.$RANDOM"
  set -- "$(command -v "$1")" "${@:2}"
  if in_terminal "$1"; then a_terminal || return 1; set -- "${TERM_WORDS[@]}" "$@"; fi
  own_profile compare "$1"; NEEDS="" first_options "$1"
  if [ "$mode" = normal ]; then FIRST=(); fi
  set -- "$1" "${FIRST[@]}" "${@:2}"
  ENV=(env)
  if [ "$mode" = same ]; then
    bus_start compare "${DISPLAY#:}" "$key"; program_env compare "${DISPLAY#:}" "$key"
  fi
  before=" $(windows_on "$box" | cut -d' ' -f1 | paste -sd' ') "
  for id in $before; do if belongs "$1" docker exec "$box" xprop -id "$id" WM_CLASS; then open=1; fi; done
  : > "$CODE"; : > "$DIR/compare.pid"; SECONDS=0
  ( "${ENV[@]}" "XLAB_RUN=$mark" setsid bash -c 'echo $$ > "$1"; shift; exec "$@"' xlab "$DIR/compare.pid" "$@" "${EXTRA[@]}"
    rc=$?; if [ -e "$CODE" ]; then echo "$rc" > "$CODE"; fi ) >"$LOG" 2>&1 </dev/null &
  while [ "$SECONDS" -lt "$limit" ]; do
    sleep 1
    while read -r id title; do
      case "$before" in *" $id "*) continue ;; esac
      case "$title" in "Password box: "*|"Start-up picture: "*) continue ;; esac
      if belongs "$1" docker exec "$box" xprop -id "$id" WM_CLASS || started_by "$mark" "$box" "$id"; then new="$new $id"; fi
    done < <(windows_on "$box")
    # A crash may follow the first window, so look again.
    if [ -n "$new" ]; then
      sleep 2; id="${new##* }"
      if windows_on "$box" | grep -q "^$id "; then
        if has_picture "$box" "$id"; then rc=0; fi
        break
      fi
      new=""
    fi
    if [ -s "$CODE" ]; then code="$(cat "$CODE")"; fi
    if wants_admin compare && [ -z "$asked" ]; then asked=1; limit=300; event INFO "${1##*/} asks for the administrator password, in a box on your desktop. Type it there, or press Cancel"; fi
    case "$code$asked" in 1261|1271) rc=2; break ;; esac
    if [ -n "$code" ] && [ "$code" != 0 ]; then break; fi
    if [ "$code" = 0 ] && ! alive "$mark"; then
      [ "$gone" -ne 0 ] || gone="$SECONDS"
      if [ $((SECONDS - gone)) -ge 6 ]; then break; fi
    fi
  done
  # shellcheck disable=SC2086
  if [ -n "$new" ]; then XAUTHORITY="$key" python3 "$HERE/scripts/close_windows.py" $new >>"$DIR/tools.log" 2>&1; fi
  AS_ROOT="$asked" ADMIN="" finish_program compare "${1##*/}"
  # A program that is open already gets the request and shows no new window. That is not a failure.
  if [ "$rc" -eq 1 ] && [ -z "$new" ] && [ -n "$open" ]; then rc=3; fi
  if [ "$mode" = same ]; then bus_stop compare; fi
  rm -f -- "${CODE:?}" "${DIR:?}/compare.pid" "${DIR:?}/compare.bus"
  return "$rc"
}
has_picture() { # container, window: more than one color within 10 s? The picture is not kept.
  local i colors shot="$DIR/compare.xwd"
  for i in 1 2 3 4 5; do
    if docker exec "$1" xwd -silent -id "$2" > "$shot" 2>>"$DIR/tools.log"; then
      colors="$(python3 "$HERE/scripts/program_tests.py" look "$shot" | cut -d' ' -f1)"; : > "$shot"
      if [ "${colors:-0}" -gt 1 ]; then return 0; fi
    fi
    sleep 2
  done
  return 1
}
has_failed() { python3 "$HERE/scripts/program_tests.py" failed | grep -qxF -- "$1"; } # command: on 25.3.0, last time
# The cause, from what on_desktop returned with the same and with normal settings, and from a second try of
# what failed. One failure can be chance, so nothing is blamed for a failure that does not repeat.
verdict() { # same, normal, again (0 worked, 1 failed)
  case "$1$2" in *3*) echo open; return ;; *2*) echo password; return ;; esac
  if [ "$3" = 0 ]; then echo varies
  elif [ "$1" = 0 ]; then echo server
  elif [ "$2" = 0 ]; then echo setup; else echo program; fi
}
started_by() { # mark, container, window: was the window made by a process with this mark?
  local pid; pid="$(docker exec "$2" xprop -id "$3" _NET_WM_PID 2>>"$DIR/tools.log" | awk '{ print $3 }')"
  # Old programs such as xcalc do not say who they are. Then a new window counts while the program runs.
  case "$pid" in ''|*[!0-9]*) alive "$1"; return ;; esac
  [ -r "/proc/$pid/environ" ] && grep -qsz "^XLAB_RUN=$1\$" "/proc/$pid/environ"
}
# Two controls, one change at a time. Ref: https://en.wikipedia.org/wiki/Differential_testing
compare() { # programs
  local TESTING=1 list=() cmd words label n=0 cause text box="xprobe-$$" same normal again
  if [ "$#" -gt 0 ]; then list=("$@"); else mapfile -t list < <(python3 "$HERE/scripts/program_tests.py" failed); fi
  [ "${#list[@]}" -gt 0 ] || { say "no tested program has failed, so there is nothing to compare"; return 0; }
  need docker
  [ -n "${DISPLAY:-}" ] || { event FAILURE "no desktop here (DISPLAY is empty)"; return 2; }
  build || return 2
  desktop -d --name "$box" "$IMAGE" sleep 3600 >/dev/null || return 2
  # shellcheck disable=SC2064
  trap "docker rm -f $box >/dev/null; if [ -s '$DIR/compare.pid' ]; then pkill -TERM -s \$(cat '$DIR/compare.pid'); fi; exit 130" INT TERM
  event INFO "comparing $(printf '%s; ' "${list[@]}" | cut -c1-200)each opens on your desktop for a moment and closes again; please leave it alone"
  for cmd in "${list[@]}"; do
    n=$((n + 1)); read -r -a words <<< "$cmd"; label="${words[0]##*/}"
    case "${words[1]:-}" in --*) label="$label ${words[1]}" ;; esac
    say ""; say "--- $n of ${#list[@]}: $cmd"
    command -v "${words[0]}" >/dev/null || { event FAILURE "$label: not installed"; continue; }
    normal=""; again=""
    on_desktop "$box" same "${words[@]}"; same=$?
    if [ "$same" -eq 1 ]; then
      say "it does not work on your desktop with these settings; now with its normal ones"
      on_desktop "$box" normal "${words[@]}"; normal=$?
      if [ "$normal" -eq 0 ]; then say "it does; now once more with these settings, in case the failure was chance"; on_desktop "$box" same "${words[@]}"; again=$?; fi
    elif [ "$same" -eq 0 ] && ! has_failed "$cmd"; then
      event INFO "$label works on your own X server and on 25.3.0, so there is nothing to explain"; continue
    elif [ "$same" -eq 0 ]; then
      say "it works on your desktop; now once more on 25.3.0, in case the failure was chance"
      try_all "$cmd"
      again=0; if has_failed "$cmd"; then again=1; fi
    fi
    cause="$(verdict "$same" "$normal" "$again")"
    case "$cause" in
      open) event INFO "$label: cannot tell, because it is open on your desktop. Close it there, then compare again"; continue ;;
      password) event INFO "$label: not compared, because the password was not given"; continue ;;
      server) text="works on your own X server and failed twice here. So 25.3.0, or running in a window, is the cause" ;;
      varies) text="failed once and worked the second time. So the failure comes and goes; test it a few more times" ;;
      setup) text="works on your desktop only with its normal settings. So the settings of xlab.sh are the cause, not 25.3.0" ;;
      program) text="does not work on your own desktop either. So 25.3.0 is not the cause" ;;
    esac
    event INFO "$label $text"
    python3 "$HERE/scripts/program_tests.py" cause "$label" "$cause" || say "this result was not saved"
    report
  done
  trap - INT; docker rm -f "$box" >/dev/null
  say ""; say "The results are on the page, in step 1."
}

# Like a double click in your file manager, but in a 25.3.0 window.
open_file() { # file
  local file cmd words
  file="${1:-}"; case "$file" in "~/"*) file="$HOME/${file:2}" ;; esac
  file="$(realpath -e -- "$file")" || { event FAILURE "no such file: ${1:-}"; return 2; }
  cmd="$(python3 "$HERE/scripts/host_probe.py" --for "$file")" || { event FAILURE "$cmd"; return 2; }
  mapfile -t words <<< "$cmd"
  run open "${words[@]}" "$file"
}

names() { docker ps --filter "name=^xlab-" --format '{{.Names}}' | cut -c6-; }

list() { local n; for n in $(names); do printf '%s\t:%s\t%s\n' "$n" "$(cat "$DIR/$n.display")" "$(titles "$n" | tr '\n' ' ')"; done; }

stop() { # name, or everything; --now does not wait for unsaved work
  local n p old now="${TESTING:-}"
  if [ "${1:-}" = --now ]; then now=1; shift; fi
  for n in ${1:-$(names)}; do
    p=""; if [ -s "$DIR/$n.program" ]; then p="$(cut -c1-15 "$DIR/$n.program")"; fi
    # Let programs save first. One that asks a question gets 30 s for your answer; without one it stays.
    if [ -z "$now" ] && running "$n" && ! close_windows "$n" 60 keep; then
      event INFO "window $n stays open, so that you do not lose work in: $(titles "$n" | paste -sd'|'). To close it anyway: xlab.sh stop --now $n"
      continue
    fi
    # A new name first, so that the old one is free at once.
    old="closing-$n-$$-$EPOCHSECONDS"
    docker rename "xlab-$n" "$old" || old="xlab-$n"
    docker stop -t 3 "$old" >/dev/null || continue
    for _ in $(seq 1 30); do [ -e "$DIR/$n.display" ] || break; sleep 0.1; done  # the watcher tidies up
    if [ -e "$DIR/$n.display" ]; then bus_stop "$n"; forget "$n"; event INFO "window $n closed"; report; else say "closed $n"; fi
    # Let its program end as well, for at most 5 s. Otherwise the next run finds "code" still there and
    # gives it a second profile. A copy on your desktop has the same name, hence the limit.
    if [ -n "$p" ] && command -v pgrep >/dev/null; then
      for _ in $(seq 1 20); do pgrep -u "$(id -u)" -x "$p" >/dev/null || break; sleep 0.25; done
    fi
  done
}

# Each window has its own clipboard on purpose. These two commands carry text across, once, when you ask.
# Only the length is logged. Ref: https://github.com/astrand/xclip
clipboard() { # read|write
  if command -v xclip >/dev/null; then
    if [ "$1" = read ]; then xclip -o -selection clipboard; else xclip -i -selection clipboard; fi
  elif command -v xsel >/dev/null; then
    if [ "$1" = read ]; then xsel --output --clipboard; else xsel --input --clipboard; fi
  fi
}
carry() { # in|out, name
  local name="${2:-}" text window
  command -v xclip >/dev/null || command -v xsel >/dev/null || { event FAILURE "copying text needs the package xclip"; return 2; }
  if [ -z "$name" ]; then
    name="$(names)"
    [ "$(printf '%s\n' "$name" | wc -l)" -eq 1 ] || { event FAILURE "several windows are open, so name one: $(printf '%s' "$name" | tr '\n' ' ')"; return 2; }
  fi
  [ -n "$name" ] || { event FAILURE "no 25.3.0 window is open"; return 2; }
  valid "$name" || return 2
  running "$name" || { event FAILURE "window $name is not open"; return 2; }
  window=(env "DISPLAY=:$(cat "$DIR/$name.display")" "XAUTHORITY=$DIR/$name.xauth")
  if [ "$1" = in ]; then text="$(clipboard read 2>>"$DIR/tools.log")"; else text="$("${window[@]}" bash "$0" _clip read 2>>"$DIR/tools.log")"; fi
  [ -n "$text" ] || { event FAILURE "there is no text to copy: select some and press Ctrl+C first"; return 1; }
  # The tool stays in the background to hand the text out, so it must not keep this script's output open.
  if [ "$1" = in ]; then printf '%s' "$text" | "${window[@]}" bash "$0" _clip write >>"$DIR/tools.log" 2>&1
  else printf '%s' "$text" | clipboard write >>"$DIR/tools.log" 2>&1; fi || { event FAILURE "the text was not copied"; return 1; }
  if [ "$1" = in ]; then event SUCCESS "copied ${#text} characters from your desktop into $name"; else event SUCCESS "copied ${#text} characters from $name to your desktop"; fi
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
  program "$1"; set -- "$(command -v "$1")" "${@:2}"
  build || return 2
  local n auth rc pid code shown x=() where=here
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
    sleep 0.5; bus_start "sixel-$n" "$n" "$auth"
    own_profile "sixel" "$1"; program_env "sixel-$n" "$n" "$auth"
    SECONDS=0; "${ENV[@]}" "$@" "${EXTRA[@]}" & pid=$!
    ( sleep 5; if [ -S "/tmp/.X11-unix/X$n" ]; then : > "$DIR/used-terminal"; event SUCCESS "${1##*/} is running inside a terminal"; report; fi ) & shown=$!
    wait "$pid"; code=$?
    if [ "$code" -ne 0 ] && [ "$SECONDS" -lt 5 ]; then
      kill "$shown"; event FAILURE "${1##*/} stopped with code $code; its messages are in $DIR/sixel.log"; report
    fi
    # A launcher such as "code" ends at once while its window stays. Otherwise the program is gone, so
    # end the helpers on its bus. If it never connected, one visitor makes the server notice that it is empty.
    if [ "$code" -ne 0 ] || [ "$SECONDS" -ge 5 ]; then
      bus_stop "sixel-$n"; sleep 1
      if [ -S "/tmp/.X11-unix/X$n" ]; then docker exec -e "DISPLAY=:$n" -e "XAUTHORITY=$auth" "xsixel-$n" xdpyinfo | head -n 1; fi
    fi
    while [ -S "/tmp/.X11-unix/X$n" ]; do sleep 2; done
    bus_stop "sixel-$n"; forget "sixel-$n" ) >"$DIR/sixel.log" 2>&1 </dev/null &
  # -terminate: the server ends when your program does, and your terminal comes back.
  x=(Xsixel ":$n" -nolisten tcp -auth "$auth" -terminate)
  if [ "$where" = new ]; then
    # xterm silently drops pictures above maxGraphicSize, which is small by default.
    desktop -d --name "xsixel-$n" "$IMAGE" xterm -T "${1##*/} in a terminal (Xsixel 25.3.0)" -ti vt340 -xrm '*numColorRegisters: 256' \
      -xrm '*maxGraphicSize: 4000x4000' -geometry 130x45 -e "${x[@]}" >/dev/null
    return
  fi
  server -it --name "xsixel-$n" "$IMAGE" "${x[@]}"; rc=$?
  [ "$rc" -eq 0 ] || say "Xsixel ended with code $rc; messages: $DIR/sixel.log"
  return "$rc"
}

apps() { python3 "$HERE/scripts/host_probe.py" --programs; say ""; python3 "$HERE/scripts/host_probe.py" --left-out >&2; }

# scripts/test_xlab.sh loads the functions above without running a command.
if [ "${BASH_SOURCE[0]}" != "$0" ]; then return 0; fi
cmd="${1:-help}"; [ "$#" -gt 0 ] && shift
case "$cmd" in
  build) build ;;
  run) run "$@" ;;
  sixel) sixel "$@" ;;
  check) check "$@" ;;
  list) list ;;
  open) open_file "${1:-}" ;;
  test) try_all "$@" ;;
  compare) compare "$@" ;;
  menu) case "${1:-}" in
      '') python3 "$HERE/scripts/menu_entry.py" list ;;
      --remove) entry="$(python3 "$HERE/scripts/menu_entry.py" remove "${*:2}")" && event SUCCESS "removed from your menu: $entry" ;;
      *) entry="$(python3 "$HERE/scripts/menu_entry.py" add "$*")" && event SUCCESS "added to your menu: $entry" ;;
    esac; report ;;
  copy-in) carry in "${1:-}" ;;
  copy-out) carry out "${1:-}" ;;
  _clip) clipboard "$1" ;;
  apps) apps ;;
  leftovers) leftovers ;;
  control) python3 "$HERE/scripts/control.py" "$@" ;;
  node) python3 "$HERE/scripts/nodes.py" "$@" ;;
  # In a terminal window of its own on your desktop, which stays open until you press Enter.
  _terminal) a_terminal || { event FAILURE "no terminal that xlab.sh knows is installed"; exit 2; }
    exec "${TERM_WORDS[@]}" bash -c '"$@"; printf "\n(code %s) Press Enter to close this window. " "$?"; read -r _' xlab "$@" ;;
  log) cat "$DIR/xlab.log" ;;
  _watch) watch "$1" "${2:-}" ;;
  _opened) opened "$1" ;;
  stop) stop "$@" ;;
  *) awk 'NR > 1 && /^#/ { print substr($0, 3); next } NR > 1 { exit }' "$0" ;;
esac
# END xlab.sh
