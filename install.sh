#!/usr/bin/env bash
# install.sh: this project on your computer with one command. Run the same command again to update it.
#
#   bash install.sh                 from a copy that you made with git clone
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/swipswaps/xlibre-25-3-explainer/main/install.sh)"
#                                   without a copy; options go after a name: ... xlab --check
#
#   --check           say what is missing, and change nothing
#   --uninstall       remove the page, its storage program and the servers. Your notes and results stay
#   --version NAME    a tag or commit instead of the newest state; "--version main" goes back to that
#   --dir FOLDER      where to put it (usually ~/xlibre-25-3-explainer)
#   --port NUMBER     the port of the page (usually the first free one from 8080 on)
#   --from ADDRESS    another repository, for example your fork
#   --no-servers      do not build the 25.3.0 servers now (2 to 20 minutes); the first program does it then
#   --no-open         do not open the page
#   --rebuild         build the images again from the newest base images, also if this version is built already
#
# It never uses sudo: what needs an administrator is printed for you to run. It asks nothing, so it also works when its text
# comes through a pipe. Each step is a gate: its result is written down with the time, and after an error it shows the
# lines around it and what to do. The log is in ~/.cache/xlab. Nothing below runs before the last line has arrived.
# Rules: set -u only, no in-place stream editor, no discarded diagnostics.
if [ -z "${BASH_VERSION:-}" ]; then echo "this needs bash: bash install.sh" >&2; exit 2; fi
{
set -u
NAME=xlibre-25-3-explainer
PROJECT="${COMPOSE_PROJECT_NAME:-$NAME}"
SITE="https://github.com/swipswaps/${NAME}"
URL="${SITE}.git"
STAMP="$(date -u +%Y%m%d%H%M%S)"
LOG="${XDG_CACHE_HOME:-$HOME/.cache}/xlab/install_${STAMP}.txt"
STEP="${LOG}.step" RESULTS="${LOG}.results"
FOLDER="" HERE="" ASKED_DIR="" ASKED_PORT="" ASKED_FROM="" VERSION="" MODE=install SERVERS=yes OPEN=yes REBUILD=no
TODO=()

say() { printf '%s\n' "$*"; }
have() { command -v "$1" >/dev/null; }
usage() { say "bash install.sh [--check | --uninstall] [--version NAME] [--dir FOLDER] [--port NUMBER] [--from ADDRESS] [--no-servers] [--no-open] [--rebuild]"; }

result() { # step, PASS|FAIL|SKIP, detail
  printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$RESULTS"
  printf '[%s] %s %s: %s\n' "$2" "$(date -u +%FT%TZ)" "$1" "$3"
}

gate() { # step, command... Code 9 of the command: nothing is wrong, but it was not done, and its last line says why
  local name="$1" began="$SECONDS" rc; shift
  printf '\n--- %s\n' "$name"
  "$@" > >(tee "$STEP") 2>&1; rc=$?
  wait "$!"  # until all of it is written. Ref: https://www.gnu.org/software/bash/manual/html_node/Process-Substitution.html
  if [ "$rc" -eq 0 ]; then result "$name" PASS "$((SECONDS - began)) s"; return 0; fi
  if [ "$rc" -eq 9 ]; then result "$name" SKIP "$(tail -n 1 "$STEP")"; return 0; fi
  result "$name" FAIL "code $rc after $((SECONDS - began)) s"
  explain "$name"
  return "$rc"
}

said() { grep -qiE -- "$1" "$STEP"; }
NETWORK='could not resolve|no such host|name resolution|i/o timeout|TLS handshake timeout|connection (reset|refused|timed out)|network is unreachable|EAI_AGAIN|ETIMEDOUT|ECONNRESET|unexpected EOF|tunnel failed|50[0234] (bad|service|gateway)|error: 50[0234]'

explain() { # step: the lines around the first error, and what to do about it
  local why=""
  [ "$1" != requirements ] && ! said '^\[FAILURE\]' || return 0  # these say it themselves
  printf '\nWhere it went wrong:\n'
  awk '{ line[NR] = $0 } !at && tolower($0) ~ /error|fatal|fail|denied|cannot|unhealthy|not found/ { at = NR }
    END { if (!at) at = NR; for (i = at - 3; i <= at + 3; i++) if (i in line) printf "%s %s\n", (i == at ? ">>" : "  "), line[i] }' "$STEP"
  if said 'permission denied.*docker'; then why="your login may not use Docker: bash install.sh --check says what to do"
  elif said '(cannot|failed to) connect to the docker'; then why="Docker does not run: bash install.sh --check says what to do"
  elif said 'toomanyrequests|rate limit'; then why="Docker Hub has given this address enough for now. Wait an hour, or sign in with: docker login"
  elif said 'no space left'; then why="the disk is full. docker system df shows what Docker has; docker builder prune frees what is left over from building"
  elif said 'address already in use|port is already allocated'; then why="another program took a port in the meantime. Run the same command again"
  elif said "unknown flag: --wait"; then why="your Docker Compose is too old for this; update it"
  elif said "permission denied: '/data|unable to open database"; then why="the storage may not write to ${FOLDER}/data. It must belong to you: ls -ldZ ${FOLDER}/data"
  elif said 'fast-forward|would be overwritten|divergent|unmerged'; then why="this copy has changes of its own, and nothing was overwritten. See them with: git -C ${FOLDER} status"
  elif said 'could not read username|repository .*not found'; then why="there is no public repository at ${URL}"
  elif said "couldn't find remote ref|not our ref"; then why="there is no version ${VERSION}. The commits: ${SITE}/commits"
  elif said 'certificate|x509'; then why="a certificate was refused. Is the clock right? Behind a proxy, Docker needs its settings: https://docs.docker.com/engine/daemon/proxy/"
  elif said "$NETWORK"; then why="a download failed. Check the connection and run the same command again; finished parts are kept"
  else why="this error is not a known one. Please report it with the log: ${SITE}/issues"; fi
  printf '\nWhat to do: %s\n' "$why"
}

twice() { # a network that drops for a moment should not end this; every other error does
  local i
  for i in 1 2; do
    "$@" 2>&1 | tee "${STEP}.try"
    [ "${PIPESTATUS[0]}" -ne 0 ] || return 0
    [ "$i" -eq 1 ] && grep -qiE -- "$NETWORK" "${STEP}.try" || return 2
    say "a download failed; trying once more in 10 s"; sleep 10
  done
}

# --- what is needed ---

system() { # ID and family of this Linux. Ref: https://www.freedesktop.org/software/systemd/man/latest/os-release.html
  local ID="" ID_LIKE=""
  [ ! -r /etc/os-release ] || . /etc/os-release
  case " $ID $ID_LIKE " in *" fedora "*|*" rhel "*) say "$ID dnf" ;; *" debian "*) say "$ID apt" ;; *) say "${ID:-unknown} other" ;; esac
}

todo() { TODO+=("$1"); }
get() { # packages for dnf, packages for apt
  case "$2" in dnf) todo "sudo dnf install $1" ;; apt) todo "sudo apt-get update && sudo apt-get install $1" ;; *) todo "install with your package manager: $1" ;; esac
}

get_docker() { # Fedora: https://docs.docker.com/engine/install/fedora/  Others: the packages of the system itself
  case "$1" in
    fedora\ *) todo "sudo dnf config-manager addrepo --from-repofile https://download.docker.com/linux/fedora/docker-ce.repo"
      todo "sudo dnf install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin" ;;
    ubuntu\ *) get "docker.io docker-compose-v2" apt ;;
    debian\ *) get "docker.io docker-cli docker-compose" apt ;;
    *) todo "install Docker with its Compose plugin: https://docs.docker.com/engine/install/" ;;
  esac
}

get_compose() { # it has another name for each source of Docker
  if have rpm && rpm -q docker-ce-cli >/dev/null; then get docker-compose-plugin dnf
  elif [ -e /var/lib/dpkg/info/docker-ce-cli.list ]; then get docker-compose-plugin apt
  else case "$1" in ubuntu\ *) get docker-compose-v2 apt ;; *) get docker-compose "${1#* }" ;; esac; fi
}

group_docker() { # is this login a member, now or after the next sign-in?
  [ "$(id -u)" -ne 0 ] || return 0
  if id -nG "$(id -un)" | grep -qw docker; then todo "log out and in again: you are in the group docker, but this session is older than that"
  else todo "sudo usermod -aG docker $(id -un)     # gives your login the rights of an administrator: https://docs.docker.com/go/daemon-access/"
    todo "log out and in again"; fi
}

who_has() { # port: the program or container that uses it
  local name=""
  name="$(docker ps --filter "publish=$1" --format 'the container {{.Names}}')"
  if [ -z "$name" ] && have ss; then name="$(ss -ltnpH "sport = :$1" | grep -oE '"[^"]+",pid=[0-9]+' | head -n 1)"; fi
  say "${name:-a program of another user; sudo ss -ltnp 'sport = :$1' names it}"
}

requirements() {
  local os info t packages="" missing=0
  os="$(system)"
  say "system: ${os% *}, $(uname -m)"
  if [ "$(uname -s)" != Linux ]; then say "MISSING  Linux: this works with the X server of a Linux desktop"; return 2; fi
  if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]; then say "MISSING  your own login: run it without sudo, otherwise the files would belong to root"; return 2; fi
  for t in git python3; do
    if have "$t"; then say "ok       $("$t" --version)"; else say "MISSING  $t"; packages="$packages $t"; missing=1; fi
  done
  [ -z "$packages" ] || get "${packages# }" "${os#* }"
  if have python3 && ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 9))'; then say "MISSING  Python 3.9 or newer"; todo "update Python"; missing=1; fi
  if ! have docker; then
    say "MISSING  docker"; get_docker "$os"; missing=1
    case "$os" in *dnf) todo "sudo systemctl enable --now docker" ;; esac
    group_docker
  else
    say "ok       $(docker --version)"
    if docker --version | grep -qi podman; then say "NOTE     this is Podman under the name of Docker. Nobody has tested this project with it"; fi
    if info="$(docker compose version 2>&1)"; then say "ok       $info"; else say "MISSING  Docker's Compose plugin"; get_compose "$os"; missing=1; fi
    if info="$(docker info --format '{{.ServerVersion}} {{.OperatingSystem}}' 2>&1)"; then
      say "ok       Docker runs: $info"
      case "$info" in *"Docker Desktop"*) say "NOTE     Docker Desktop runs in a machine of its own, so the 25.3.0 windows cannot reach your screen. The page works" ;; esac
      if docker info --format '{{.SecurityOptions}}' | grep -q selinux; then say "ok       SELinux watches over the containers, so the folder data/ gets the mark that lets the storage in"; fi
      room
      storage_port || missing=1
    else
      missing=1
      case "$info" in
        *"permission denied"*) say "MISSING  the right to use Docker"; group_docker ;;
        *) say "MISSING  a running Docker: ${info##*$'\n'}"; if have systemctl; then todo "sudo systemctl enable --now docker"; else todo "start Docker"; fi ;;
      esac
    fi
  fi
  if ! screen; then say "NOTE     no X11 desktop here. The page works, but programs open in 25.3.0 windows only on a desktop"
  elif [ "${XDG_SESSION_TYPE:-}" = wayland ]; then say "NOTE     this desktop uses Wayland. Nobody has tested the 25.3.0 windows there; an X11 session is what they are made for"; fi
  [ "$missing" -eq 0 ] && return 0
  if [ "${#TODO[@]}" -gt 0 ]; then
    printf '\nDo this first, in this order:\n'
    printf '  %s\n' "${TODO[@]}"
  fi
  printf '\nThen run the same command again. Nothing was changed.\n'
  return 2
}

screen() { [ -n "${DISPLAY:-}" ]; }

room() { # Docker keeps about 1 GB of this project, and more while it builds
  local root free
  root="$(docker info --format '{{.DockerRootDir}}')"
  [ -d "$root" ] || return 0
  free="$(df -Pk "$root" | awk 'NR == 2 { print int($4 / 1048576) }')"
  if [ "${free:-9}" -lt 3 ]; then say "NOTE     only ${free} GB are free in ${root}; this needs about 3 while it builds"; fi
}

storage_port() { # the page and the public site look for the storage on port 8000, so it cannot move
  [ "$(docker ps --filter publish=8000 --format '{{.Label "com.docker.compose.project"}}')" != "$PROJECT" ] || return 0
  python3 -c '
import socket
with socket.socket() as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", 8000))
    except OSError:
        raise SystemExit(2)' && return 0
  say "MISSING  port 8000: $(who_has 8000) uses it"
  todo "stop what uses port 8000. The storage needs exactly this port, because the page looks for it there"
  return 2
}

# --- the project ---

other_copy() { # the folder of a copy whose containers exist already
  local dir
  while read -r dir; do
    if [ -d "$dir/.git" ]; then say "$dir"; return 0; fi
  done < <(docker ps -a --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Label "com.docker.compose.project.working_dir"}}' | sort -u)
}

find_folder() { # one copy per computer: two would take the ports and the containers from each other
  local running dir
  running="$(other_copy)"
  FOLDER="${ASKED_DIR:-$HERE}"
  case "$FOLDER" in ''|/*) ;; *) FOLDER="$PWD/$FOLDER" ;; esac
  if [ -z "$FOLDER" ]; then
    FOLDER="$running"
    for dir in "$HOME/$NAME" "$HOME"/Documents/*/repo/"$NAME"; do
      if [ -z "$FOLDER" ] && [ -d "$dir/.git" ]; then FOLDER="$dir"; fi
    done
    FOLDER="${FOLDER:-$HOME/$NAME}"
  elif [ -n "$running" ] && [ "$(realpath -m "$running")" != "$(realpath -m "$FOLDER")" ]; then
    say "[FAILURE] another copy is installed in $running, and two cannot run at the same time"
    say "To update that one, leave out --dir, or go there:  cd $running"
    say "To use this one instead, remove the other first (its notes stay there):  cd $running && docker compose down"
    return 2
  fi
  if [ -e "$FOLDER" ] && [ ! -d "$FOLDER/.git" ] && [ -n "$(ls -A "$FOLDER")" ]; then
    say "[FAILURE] $FOLDER exists and is not a copy of this project. Choose another place with --dir"; return 2
  fi
  say "folder: $FOLDER"
}

project() {
  find_folder || return 2
  if [ ! -d "$FOLDER/.git" ]; then twice git clone --quiet "$URL" "$FOLDER" || return 2; fi
  cd "$FOLDER"
}

version() { # bring it up to date. Nothing of yours is overwritten: git refuses
  local offline=""
  if [ "$VERSION" = main ]; then git checkout --quiet main && twice git pull --quiet --ff-only || return 2
  elif [ -n "$VERSION" ]; then twice git fetch --quiet origin "$VERSION" && git checkout --quiet --detach FETCH_HEAD || return 2
  elif [ -z "$(git branch --show-current)" ]; then say "this copy stays at a fixed version; --version main brings back the newest"
  elif ! twice git pull --quiet --ff-only; then
    grep -qiE -- "$NETWORK" "${STEP}.try" || return 2
    offline=yes  # what is here already works without the Internet too
  fi
  say "version: $(git log -1 --format='%h of %cI')"
  [ -f scripts/page_port.py ] || { say "[FAILURE] this version is older than install.sh. Its README says how to install it"; return 2; }
  [ -z "$offline" ] || { say "no connection to $(git remote get-url origin), so this stays at $(git log -1 --format=%h)"; return 9; }
}

look() { # what the page says about this computer
  mkdir -p data && python3 scripts/host_probe.py data/host_probe.json >/dev/null
}

port() {
  if [ -n "$ASKED_PORT" ]; then python3 scripts/page_port.py "$ASKED_PORT"; else python3 scripts/page_port.py; fi
}

# What the images are made of, and which images came out of it. If both are as they were, building again would only
# take time and need the Internet. An image that something else built, such as scripts/ship.sh, has another number.
made_of() { git ls-files -z -- backend src index.html nginx.conf package.json package-lock.json vite.config.js Dockerfile.frontend | xargs -0 sha256sum | sha256sum | cut -c1-16; }
images() { docker image ls --no-trunc --format '{{.Repository}} {{.ID}}' | grep -E "^${PROJECT}-(backend|frontend) " | sort | tr '\n' ' '; }
built() { [ "$REBUILD" = no ] && [ -s data/install.built ] && [ "$(images | wc -w)" -eq 4 ] && [ "$(cat data/install.built)" = "$(made_of) $(images)" ]; }

build_and_start() {
  if [ "$REBUILD" = yes ]; then docker compose build --pull || return 2; fi
  docker compose up -d --build --wait --wait-timeout 180
}

start() { # if this fails while building, what ran before goes on running
  # On systems without systemd this folder may be missing, and Docker would make one that belongs to root and that no X server can use.
  [ -d /tmp/.X11-unix ] || mkdir -m 1777 /tmp/.X11-unix || return 2
  local before; before="$(python3 scripts/build_times.py --before)"
  if built; then
    say "the images are of this version already, so nothing is built (--rebuild does it anyway)"
    docker compose up -d --no-build --wait --wait-timeout 180 && return 0
  else
    if twice build_and_start; then
      printf '%s\n' "$(made_of) $(images)" > data/install.built
      python3 scripts/build_times.py "${STEP}.try" "$before" || say "how long its steps took is not known"
      return 0
    fi
  fi
  say "What the containers say:"
  docker compose ps -a
  docker compose logs --tail 20
  return 2
}

answers() { # from outside, as a browser does, and only this project counts
  python3 - "$(cat data/page.port)" <<'PY'
import json, sys, time, urllib.request
get = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # a proxy cannot reach this computer's own address
page, health = f"http://127.0.0.1:{sys.argv[1]}/", "http://127.0.0.1:8000/api/health"
for left in range(20, -1, -1):
    try:
        with get(page, timeout=5) as res:
            if b"XLibre" not in res.read():
                raise SystemExit(f"[FAILURE] something else answers at {page}")
        with get(health, timeout=5) as res:
            print(f"{page} answers; its storage says {json.load(res)}")
        break
    except (OSError, ValueError) as exc:
        if not left:
            raise SystemExit(f"[FAILURE] no answer from {page} or {health}: {exc}")
        time.sleep(1)
PY
}

servers() { bash scripts/xlab.sh build; }
open_page() { bash scripts/xlab.sh control; }

# --- the end ---

write_down() { # in the project's own record, as scripts/ship.sh does, and read back
  python3 - "$RESULTS" <<'PY'
import datetime, pathlib, sqlite3, sys
rows = [line.split("\t") for line in pathlib.Path(sys.argv[1]).read_text().splitlines()]
rules = {"requirements": 28, "project": 9, "version": 9, "this computer": 1, "port": 50, "start": 32, "answers": 29, "servers": 4, "open": 3}
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
db = sqlite3.connect("data/audit.db")
db.execute("CREATE TABLE IF NOT EXISTS rule_compliance(rule_id, script_name, passed, evidence, ts)")
db.executemany("INSERT INTO rule_compliance VALUES (?,?,?,?,?)", [(rules.get(n, 48), "install.sh", s == "PASS", f"{n}: {s} {d}", now) for n, s, d in rows])
db.commit()
if db.execute("SELECT count(*) FROM rule_compliance WHERE ts = ?", (now,)).fetchone()[0] != len(rows):
    raise SystemExit("[FAILURE] the record in data/audit.db is not complete")
PY
}

finish() { # hard gate: every step that was asked for must be PASS. Only looking for a newer version may wait for a connection
  local step bad=""
  printf '\nRESULT\n'
  awk -F '\t' '{ printf "  %-14s %-4s %s\n", $1, $2, $3 }' "$RESULTS"
  for step in "$@"; do
    [ "$step" != version ] || ! grep -q $'^version\tSKIP\t' "$RESULTS" || continue
    grep -q "^${step}"$'\tPASS\t' "$RESULTS" || bad="$bad, $step"
  done
  if [ -n "$bad" ]; then printf 'NOT DONE: %s. The log: %s\n' "${bad#, }" "$LOG"; return 2; fi
  printf 'DONE. The log: %s\n' "$LOG"
}

install() {
  local steps=(requirements project version "this computer" port start answers)
  gate requirements requirements && gate project project && gate version version && gate "this computer" look && gate port port \
    && gate start start && gate answers answers || { [ -z "$FOLDER" ] || [ ! -d "$FOLDER/data" ] || (cd "$FOLDER" && write_down); finish "${steps[@]}"; return 2; }
  # The page can be used while the servers are built.
  if [ "$OPEN" = yes ] && screen; then steps+=(open); gate open open_page; else result open SKIP "later: $FOLDER/scripts/xlab.sh control"; fi
  if [ "$SERVERS" = yes ] && screen; then steps+=(servers); gate servers servers; else result servers SKIP "the first program builds them, or: $FOLDER/scripts/xlab.sh build"; fi
  steps+=(record); gate record write_down
  finish "${steps[@]}" || return 2
  printf 'The page: http://127.0.0.1:%s/   With working buttons: %s/scripts/xlab.sh control\n' "$(cat data/page.port)" "$FOLDER"
}

uninstall() {
  gate folder find_folder || { finish folder; return 2; }
  if [ ! -d "$FOLDER/.git" ]; then result folder SKIP "there is no copy in $FOLDER"; return 0; fi
  cd "$FOLDER" || return 2
  gate windows bash scripts/xlab.sh stop    # programs may ask to save first
  gate helper bash scripts/xlab.sh control stop
  gate containers docker compose down --rmi local
  gate image drop_servers
  finish folder windows helper containers image || return 2
  say "Still there: $FOLDER with your notes, results and history in data/, your list of nodes in ~/.config/xlab,"
  say "profiles of programs in ~/.local/share/xlab, and the logs in ${LOG%/*}. Delete them yourself if you want."
  say "In your menu (scripts/xlab.sh menu --remove NAME takes one out):"
  bash scripts/xlab.sh menu
}

drop_servers() {
  local user
  if [ -z "$(docker image ls -q xlibre-lab)" ]; then say "the servers were never built"; return 0; fi
  user="$(docker ps -a --filter ancestor=xlibre-lab --format '{{.Names}} ({{.Status}})')"
  if [ -n "$user" ]; then say "[FAILURE] the servers are still used by this container: $user. Remove it with docker rm, then run this again"; return 2; fi
  docker image rm xlibre-lab
}

main() {
  local rc
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --check) MODE=check ;;
      --uninstall) MODE=uninstall ;;
      --no-servers) SERVERS=no ;;
      --no-open) OPEN=no ;;
      --rebuild) REBUILD=yes ;;
      --version|--dir|--port|--from)
        [ -n "${2:-}" ] || { say "$1 needs a value"; usage; return 2; }
        case "$1" in --version) VERSION="$2" ;; --dir) ASKED_DIR="$2" ;; --port) ASKED_PORT="$2" ;; --from) ASKED_FROM="$2" ;; esac
        shift ;;
      --help|-h) usage; return 0 ;;
      *) say "unknown: $1"; usage; return 2 ;;
    esac
    shift
  done
  case "$VERSION$ASKED_FROM" in -*) say "a version or address cannot begin with a dash"; return 2 ;; esac
  # Run from a file inside a copy: that copy is meant. Through curl there is no file.
  if [ -f "${BASH_SOURCE[0]:-}" ]; then HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"; [ -f "$HERE/scripts/xlab.sh" ] || HERE=""; fi
  if [ -n "$ASKED_FROM" ]; then URL="$ASKED_FROM"; fi
  export GIT_TERMINAL_PROMPT=0  # a wrong address must fail instead of asking for a password
  mkdir -p "${LOG%/*}" && : > "$RESULTS" || return 2
  { case "$MODE" in check) gate requirements requirements && say "Everything is there." ;; uninstall) uninstall ;; *) install ;; esac; } 2>&1 | tee "$LOG"
  rc="${PIPESTATUS[0]}"
  rm -f -- "$STEP" "${STEP}.try" "$RESULTS"
  return "$rc"
}

main "$@"
}
# END install.sh
