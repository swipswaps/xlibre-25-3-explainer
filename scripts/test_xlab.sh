#!/usr/bin/env bash
# scripts/test_xlab.sh: tests for the parts of xlab.sh that decide what happened. No Docker, no X server.
# Most cases are mistakes that this project really made, so that they cannot come back.
# Output: TAP, as in scripts/test_xnamespace_logic.mjs. Ref: https://testanything.org/tap-version-13-specification.html
set -u
work="$(mktemp -d)"; trap 'rm -rf -- "${work:?}"' EXIT
# Nothing of this computer. Two tests failed or did harm on the real one, because they saw its settings or its services.
export HOME="$work" XDG_RUNTIME_DIR="$work" XDG_DATA_HOME="$work/data" XDG_DATA_DIRS="$work/none" XDG_CONFIG_HOME="$work/config" XDG_STATE_HOME="$work/state" XDG_CACHE_HOME="$work/cache"
. "$(dirname "$0")/xlab.sh"
MASKS=("$work/none" "$work/units")
# Nor may a test speak to whoever sits there. Until 2 Jan 2027 the invented failures of a package service below were shown on the real desktop, four with each update,
# and its owner removed dnfdragora because of them. A function comes before a program of the same name.
notify-send() { printf '%s: %s\n' "$@" >> "$work/popups"; }
n=0 bad=0
is() { # what, got, want
  n=$((n + 1))
  if [ "$2" = "$3" ]; then echo "ok $n - $1"; else bad=$((bad + 1)); printf 'not ok %s - %s\n  got:  %s\n  want: %s\n' "$n" "$1" "$2" "$3"; fi
}
yes() { if "${@:2}"; then is "$1" yes yes; else is "$1" no yes; fi; }
no() { if "${@:2}"; then is "$1" yes no; else is "$1" no no; fi; }
log() { printf '%s\n' "$@" > "$work/log"; }

log "Unexpected error: <class 'dnfdragora.dnfd_client.DaemonError'>" "Skipped exception: <[Errno 2] No such file or directory: './dnfdragora.yaml'>" "Logging disabled"
is "dnfdragora: the reason is not the last line" "$(reason "$work/log")" "Unexpected error: <class 'dnfdragora.dnfd_client.DaemonError'>"
log "[cplayer] Configuration: -Derror=enabled" "libEGL warning: failed to open"
is "mpv: its own settings are not a reason" "$(reason "$work/log")" ""
log "Traceback (most recent call last):" "ImportError: Typelib file for namespace 'xlib', version '2.0' not found"
is "a Python error is a reason" "$(reason "$work/log")" "ImportError: Typelib file for namespace 'xlib', version '2.0' not found"
log ""; : > "$work/log"
is "a crash is named" "$(ending 139 "$work/log")" "crashed (signal SEGV) before it showed a window, without a message"
is "being stopped is not a crash" "$(ending 143 "$work/log")" "was stopped (signal TERM) before it showed a window, without a message"

coredumpctl() { printf '%s\n' "           PID: 7 (mpv)" "                Stack trace of thread 7:" "                #0  0x0000000000000000 n/a (n/a + 0x0)" "                #1  0x00007f00000000aa dri2_swap_buffers (libEGL_mesa.so.0 + 0xaa)" "                Stack trace of thread 8:" "                #0  0x1 poll (libc.so.6 + 0x1)"; }
is "a crash trace, first thread only" "$(crashed_in 7)" "unknown code < dri2_swap_buffers (libEGL_mesa.so.0)"

pgrep() { printf '%s\n' "11 dbus-launch" "12 at-spi-bus-laun"; }
no "idle bus helpers are not the program" in_session 1
pgrep() { printf '%s\n' "11 dbus-launch" "13 gpartedbin"; }
is "the program itself is found" "$(in_session 1)" "13 gpartedbin"
unset -f pgrep

TESTING=1 NEEDS="" first_options /usr/bin/mpv
is "mpv never looks for a graphics card here" "${FIRST[*]}" "--vo=x11 --terminal=yes"
first_options /usr/bin/kate
is "kate gets no options" "${FIRST[*]}" ""

keys() { pressed="$*"; echo "$*" >> "$work/keys"; }
screen() { local i; i="$(wc -l < "$work/n")"; echo >> "$work/n"; case "$mode" in blink) [ -s "$work/keys" ] && [ -n "${answers:-}" ] && echo menu || echo "$((i % 2))" ;; clock) echo "$i" ;; esac; }
sleep() { :; }
: > "$work/n"; : > "$work/keys"; mode=blink answers=1; is "keys: a menu opens" "$(reacts x f)" yes
: > "$work/n"; : > "$work/keys"; mode=blink answers=""; is "keys: a blinking cursor is not an answer" "$(reacts x f)" no
: > "$work/n"; : > "$work/keys"; mode=clock; is "keys: a clock tells nothing" "$(reacts x f)" moves
is "keys: and nothing is pressed then" "$(cat "$work/keys")" ""
is "keys: nothing that an editor would write down" "$(declare -f reacts | grep -cE 'in F10 Shift\+Tab;')" 1
# An editor that works, one that swaps letters (a wrong keyboard layout) and one that never saves.
own_titles() { echo "note.txt - Editor"; }
keys() { case "$2:$mode" in type=*) ;; Control+s:good) printf 'Xlibre types and savesMade here\n' > "$work/note.txt" ;; Control+s:layout) printf 'Xlibre tzpes and savesMade here\n' > "$work/note.txt" ;; esac; }
for mode in good layout deaf; do
  printf 'Made here\n' > "$work/note.txt"
  case "$mode" in good) want=saves ;; *) want=lost ;; esac
  is "typing: $mode" "$(writes x "$work/note.txt")" "$want"
done
keys() { echo typed >> "$work/wrong"; }; own_titles() { echo "letter to the bank.odt"; }
is "typing: never into another file" "$(writes x "$work/note.txt")$(cat "$work/wrong" 2>&1 | grep -c typed)" error0
edits /usr/bin/kate -b; is "typing: kate is an editor" "$?" 0
edits libreoffice --writer; is "typing: LibreOffice needs --writer" "$?" 0
printf '<x>Made by xlab.sh test.</x>' > "$work/note.fodt"; keys() { printf '<p><b>%s</b>%s</p>' "$SENTENCE" "$FIRST_LINE" > "$work/note.fodt"; }; own_titles() { echo note.fodt; }
is "typing: LibreOffice marks up the text" "$(writes x "$work/note.fodt")" saves
edits kate notes.txt; is "typing: not when you name a file" "$?" 1
unset -f sleep

mkdir -p "$work/data/applications"
printf '[Desktop Entry]\nExec=/usr/bin/htop\nTerminal=true\n' > "$work/data/applications/a.desktop"
printf '[Desktop Entry]\nExec=kate -b %%U\nTerminal=false\n[Desktop Action x]\nExec=vim\nTerminal=true\n' > "$work/data/applications/b.desktop"
yes "htop needs a terminal" in_terminal /usr/bin/htop
no "kate does not" in_terminal /usr/bin/kate

XLAB_RUN="test.$$" sleep 20 & child=$!
sleep 0.2
yes "a program is found by its mark" alive "test.$$"
kill "$child"; wait "$child"
no "and is gone when it has ended" alive "test.$$"

DIR="$work"; : > "$work/xlab.log"
opened "https://login.example.com/oauth?code=secret#token" 2>"$work/said"
no "a sign-in link is logged without its secret" grep -q secret "$work/xlab.log"

is "compare: works there, failed twice here" "$(verdict 0 "" 1)" server
is "compare: one failure can be chance" "$(verdict 0 "" 0)" varies
is "compare: works only with normal settings" "$(verdict 1 0 1)" setup
is "compare: chance with normal settings" "$(verdict 1 0 0)" varies
is "compare: works nowhere" "$(verdict 1 1 "")" program
is "compare: open on the desktop already" "$(verdict 1 3 "")" open
is "compare: no password" "$(verdict 2 "" "")" password
busctl() { [ "$SERVICE" = well ] || { echo "Call failed: $SERVICE"; return 1; }; }; journalctl() { echo "a line of its journal"; }
ADMIN=""; WHY="ended by itself"; SERVICE=well
yes "its service answers: a second try" ask_service /usr/bin/dnfdragora 2>> "$work/said"
SERVICE="no such unit"
no "its service is broken: no second try" ask_service dnfdragora 2>> "$work/said"
is "but its reason" "$WHY" "ended by itself. Asked directly, its service dnf5daemon-server says: Call failed: no such unit"
SERVICE="activation request failed: unit is masked"; BLAME=""
no "its service is switched off: no second try" ask_service dnfdragora 2>> "$work/said"
is "but the way to switch it on" "$BLAME $WHY" "service its service dnf5daemon-server is switched off on this computer. To allow it again: sudo systemctl unmask dnf5daemon-server"
mkdir "$work/units"; ln -s /dev/null "$work/units/dnf5daemon-server.service"; touch -h -d 2026-03-02T12:00 "$work/units/dnf5daemon-server.service"
no "still no second try" ask_service dnfdragora 2>> "$work/said"
is "and since when" "$WHY" "its service dnf5daemon-server is switched off on this computer since 2026-03-02. To allow it again: sudo systemctl unmask dnf5daemon-server"
no "other programs have no such service" ask_service kate
is "a failure without a terminal is shown on the desktop, but not that of a test" "$(tail -n 1 "$work/popups")" "XLibre 25.3.0 window: dnf5daemon-server, after 0 s: Call failed: activation request failed: unit is masked"
is "and only what matters is said" "$(grep -c "a line of its journal" "$work/said")" 1
start_program() { tries=$((tries + 1)); ADMIN=""; WHY=""; [ "$tries" -eq 2 ]; }
SERVICE=well; tries=0; yes "a second try, and it opens" run try dnfdragora 2>> "$work/said"
SERVICE=gone; tries=0; run try dnfdragora 2>> "$work/said"; is "only one try without its service" "$?$tries" 11
UNCAUGHT="$(awk -F"'" '/^UNCAUGHT=/ { print $2 }' "$HERE/scripts/ship.sh")"
for i in "Traceback (most recent call last):" "Exception in thread Thread-73 (work):" "Exception ignored in: <function f>" "scripts/xlab.sh: line 7: foo: command not found"; do
  yes "ship.sh: an error that nothing caught: ${i%% (*}" grep -qE "$UNCAUGHT" <<< "$i"
done
for i in "ok 3 - a Python error is a reason" "  ✓  1 tests/x.spec.ts:60:1 › local: a tour (4.3s)" "[INFO] this took 47 s" "Skipped exception: <[Errno 2]>"; do
  no "ship.sh: not an error: ${i:0:24}" grep -qE "$UNCAUGHT" <<< "$i"
done
is "control: obeys only your page" "$(python3 "$HERE/scripts/test_control.py" "$(mktemp -d -p "$work")")" fine
is "the live picture in single packets: all arrives, in order, or through ssh" "$(python3 "$HERE/scripts/test_packets.py")" fine
is "nodes: ssh gets words, never options or commands" "$(python3 "$HERE/scripts/test_nodes.py" "$(mktemp -d -p "$work")")" fine
echo "1..$n"
[ "$bad" -eq 0 ]
# END test_xlab.sh
