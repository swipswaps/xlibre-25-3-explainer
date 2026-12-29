#!/usr/bin/env bash
# scripts/test_install.sh: tests for install.sh. Output: TAP, as in scripts/test_xlab.sh.
#   without a word    what it says when something is missing, with stand-ins for docker. Changes nothing on this computer
#   real              installs, updates, breaks and removes it for real. Only where nothing uses port 8000: GitHub does it
#                     before every publication (.github/workflows/pages.yml)
set -u
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"; trap 'rm -rf -- "${work:?}"' EXIT
export HOME="$work/home" COMPOSE_PROJECT_NAME="xlab-test-$$"
unset XDG_CACHE_HOME XDG_CONFIG_HOME DISPLAY SUDO_USER
mkdir -p "$HOME" "$work/bin"
n=0 bad=0 out="" rc=0
ok() { # what, true or false as a code
  n=$((n + 1))
  if [ "$2" -eq 0 ]; then echo "ok $n - $1"; else bad=$((bad + 1)); printf 'not ok %s - %s\n--- code %s, it said:\n%s\n---\n' "$n" "$1" "$rc" "$out"; fi
}
run() { out="$("$@" 2>&1)"; rc=$?; }
code() { [ "$rc" -eq "$1" ]; ok "$2" "$?"; }
says() { grep -qF -- "$1" <<< "$out"; ok "${2:-it says: $1}" "$?"; }
silent() { ! grep -qF -- "$1" <<< "$out"; ok "${2:-it does not say: $1}" "$?"; }

# --- a computer without docker and git: a PATH with only what every Linux has, and python3 ---
for t in awk bash cat cut date df dirname env find grep head id ls mkdir mktemp mv python3 realpath rm rmdir sleep sort tail tee touch tr uname wc chmod; do
  ln -s "$(PATH=/usr/bin:/bin command -v "$t" || command -v "$t")" "$work/bin/$t"  # a wrapper, as pyenv has, needs more than this
done
bare() { run env PATH="$work/bin" "$@"; }
docker_is() { printf '#!/usr/bin/env bash\ncase "$*" in\n%s\nesac\n' "$1" > "$work/bin/docker"; chmod +x "$work/bin/docker"; }
GOOD='--version) echo "Docker version 29.0.0" ;; "compose version") echo "Docker Compose version v5.0.0" ;;'

bare bash "$REPO/install.sh" --check
code 2 "nothing is there: code 2"
says "MISSING  git"; says "MISSING  docker"; says "Nothing was changed"
if [ "$(id -u)" -ne 0 ]; then says "log out and in again"; fi
[ ! -e "$HOME/xlibre-25-3-explainer" ]; ok "and no folder was made" "$?"
[ -n "$(find "$HOME/.cache/xlab" -name 'install_*.txt')" ]; ok "but a log was" "$?"
[ -z "$(find "$HOME/.cache/xlab" -name '*.step*' -o -name '*.results')" ]; ok "and nothing else is left there" "$?"

docker_is "$GOOD"'info*) echo "permission denied while trying to connect to the docker API at unix:///var/run/docker.sock" >&2; exit 2 ;;'
bare bash "$REPO/install.sh" --check
says "MISSING  the right to use Docker"; silent "systemctl enable"
docker_is "$GOOD"'info*) echo "failed to connect to the docker API at unix:///var/run/docker.sock" >&2; exit 2 ;;'
bare bash "$REPO/install.sh" --check
says "MISSING  a running Docker"; silent "usermod"
docker_is '--version) echo "Docker version 29.0.0" ;; compose*) echo "docker: unknown command: docker compose" >&2; exit 2 ;; "info --format {{.ServerVersion}}"*) echo "29.0.0 Fedora" ;; *Root*) echo /nowhere ;; *) : ;;'
bare bash "$REPO/install.sh" --check
says "MISSING  Docker's Compose plugin"; says "docker-compose"
docker_is '--version) echo "podman version 5.8.1" ;; "compose version") echo v2 ;; "info --format {{.ServerVersion}}"*) echo "5.8.1 fedora" ;; *Root*) echo /nowhere ;; *) : ;;'
bare bash "$REPO/install.sh" --check
says "this is Podman under the name of Docker"

# --- how it is called ---
run bash "$REPO/install.sh" --nonsense; code 2 "an unknown word is refused"
run bash "$REPO/install.sh" --version; code 2 "a word without its value is refused"
run bash "$REPO/install.sh" --from --upload-pack=x; code 2 "an address cannot be an option for git"
run bash "$REPO/install.sh" --help; code 0 "help"
run bash -c "$(cat "$REPO/install.sh")" xlab --help; code 0 "help, as with curl"
if command -v dash >/dev/null; then run dash "$REPO/install.sh"; code 2 "another shell than bash is refused"; says "this needs bash"; fi

# --- cut off: whatever arrives, nothing runs before the last line is there ---
size="$(wc -c < "$REPO/install.sh")" ran=0
for ((i = 1; i < size - 20; i += 997)); do
  got="$(head -c "$i" "$REPO/install.sh" | env HOME="$work/cut" bash -s -- --check 2>&1)"
  if [ -e "$work/cut" ] || grep -q requirements: <<< "$got"; then ran=$((ran + 1)); echo "# it ran after $i of $size bytes"; fi
done
ok "cut off at $((size / 997)) places, it never does anything" "$ran"

# --- the port ---
port() { run python3 - "$REPO" "$work" "$@" <<'PY'
import pathlib, sys
sys.path.insert(0, sys.argv[1] + "/scripts")
import page_port as p
env, note = pathlib.Path(sys.argv[2], ".env"), pathlib.Path(sys.argv[2], "data/page.port")
busy = {8080, 9000}
p.free = lambda port: port not in busy
for want, got in ((8081, p.choose(0, 0, [])[0]), (8080, p.choose(0, 8080, [])[0]), (8090, p.choose(0, 0, [8090])[0]), (8081, p.choose(0, 0, [8080])[0]), (8200, p.choose(8200, 8080, [])[0])):
    assert want == got, (want, got)
for wrong in (80, 9000, 70000):
    try:
        p.choose(wrong, 0, [])
    except SystemExit:
        continue
    raise AssertionError(wrong)
for before, after in (("", "FRONTEND_PORT=8085\n"), ("A=1", "A=1\nFRONTEND_PORT=8085\n"), ("FRONTEND_PORT=80\nB=2\n", "FRONTEND_PORT=8085\nB=2\n"), ('FRONTEND_PORT="8081"\n', "FRONTEND_PORT=8085\n")):
    env.write_text(before)
    p.save(8085, env, note)
    assert env.read_text() == after, (before, env.read_text())
assert note.read_text() == "8085\n"
PY
}
port; code 0 "the page keeps its port, avoids a taken one, and .env keeps its other lines"

# --- why something was slow ---
run python3 - "$REPO" "$work" <<'PY'
import pathlib, sys
sys.path.insert(0, sys.argv[1] + "/scripts")
import build_times as b
log = "#3 [internal] load metadata for docker.io/library/nginx:1@sha256:0a1b\n#3 DONE 47.2s\n#6 [web 1/2] FROM docker.io/library/nginx:1@sha256:0a1b\n#6 resolve docker.io/library/nginx:1@sha256:0a1b 61.5s done\n#6 CACHED\n#7 [web 2/2] COPY a b\n#7 DONE 4.5s\n"
assert b.steps(log)[:2] == [(61.5, "[web 1/2] FROM docker.io/library/nginx:1"), (47.2, "[internal] load metadata for docker.io/library/nginx:1")], b.steps(log)
folder = pathlib.Path(sys.argv[2], "pressure")
folder.mkdir()
(folder / "io").write_text("some avg10=5.02 avg60=3.74 avg300=0.99 total=3212651\nfull avg10=0 avg60=0 avg300=0 total=9\n")
got = b.pressure(folder)
assert got["io"] == 3.212651 and "cpu" not in got, got
said = lambda **after: b.verdict(b.shares({"at": 100, "io": 1, "memory": 0, "cpu": 2}, {"at": 200, "io": 1, "memory": 0, "cpu": 2, **after}))
assert said(io=71).endswith("for a processor in 0 %: mostly the disk"), said(io=71)
assert said().endswith("or on purpose") and said(io=31).endswith("no single cause") and "does not count" in b.verdict({})
assert "not found" in b.reach("nothing.invalid")
assert b.slowest(log) == ("docker.io/library/nginx:1@sha256:0a1b", 47.2) and b.slowest(log.replace("47.2", "4.2")) is None
PY
code 0 "a slow step is explained by what the kernel counted"
run python3 "$REPO/scripts/build_times.py" --since "$(python3 "$REPO/scripts/build_times.py" --before)"; [ -z "$out" ]; ok "about a quick one it says nothing" "$?"

finish() { echo "1..$n"; [ "$bad" -eq 0 ] || { echo "# $bad of $n failed"; exit 2; }; echo "# all $n passed"; }
if [ "${1:-}" != real ]; then finish; exit; fi

# --- for real ---
export COMPOSE_PROJECT_NAME=xlibre-25-3-explainer
if ! python3 -c 'import socket; s = socket.socket(); s.setsockopt(1, 2, 1); s.bind(("127.0.0.1", 8000))' || [ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME")" ]; then
  echo "this computer has a copy already, or something else on port 8000. This test would take its place, so it does not start"; exit 2
fi
F="$HOME/xlibre-25-3-explainer"
piped() { run bash -c "$(cat "$REPO/install.sh")" xlab --from "$work/origin.git" --no-servers "$@"; }
taken() { python3 -m http.server "$1" --bind 127.0.0.1 > "$work/taken.log" 2>&1 & holder=$!; sleep 1; }
page() { curl -fsS --noproxy 127.0.0.1 "http://127.0.0.1:$(cat "$F/data/page.port")/" | grep -q XLibre; }
git clone -q --bare "$REPO" "$work/origin.git"
trap '[ ! -d "$F" ] || (cd "$F" && docker compose down --rmi local); rm -rf -- "${work:?}"' EXIT

taken 8000; piped; code 2 "port 8000 is taken: it stops"; says "MISSING  port 8000"; says "$holder" "and names the program"
[ ! -e "$F" ]; ok "before anything was downloaded" "$?"; kill "$holder"; wait "$holder"

taken 8080; piped; code 0 "installed as with curl, with port 8080 taken"; says "so the page gets 8081"; says "DONE."
page; ok "the page answers" "$?"
kill "$holder"; wait "$holder"
echo "my note" > "$F/data/mine.txt"
(cd "$F" && docker compose up -d > "$work/up.log" 2>&1); page; ok "a plain docker compose up keeps the port" "$?"
[ "$(docker inspect --format '{{.State.Health.Status}}' "$(cd "$F" && docker compose ps -q frontend)")" = healthy ]; ok "Docker knows that the page answers" "$?"

run bash "$F/install.sh" --no-servers; code 0 "the same again, from its own folder"; says "nothing is built"
git -C "$F" remote set-url origin https://nothing.invalid/x.git
run bash "$F/install.sh" --no-servers; code 0 "without a connection, what is here still starts"; says "[SKIP]"; says "so this stays at"
git -C "$F" remote set-url origin "$work/origin.git"
run bash "$F/install.sh" --no-servers --rebuild; code 0 "--rebuild"; silent "nothing is built" "builds again"
[ "$(docker ps -q --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME" | wc -l)" = 2 ]; ok "there is still one page and one storage" "$?"

git clone -q "$work/origin.git" "$work/second"
run bash "$work/second/install.sh" --no-servers; code 2 "a second copy is refused"; says "another copy is installed in $F"
piped; code 0 "with curl, the copy that is there is updated"; says "folder: $F"

echo "changed here" >> "$F/README.md"
git clone -q "$work/origin.git" "$work/author"
(cd "$work/author" && echo "changed there" >> README.md && git -c user.name=t -c user.email=t@example.org commit -qam new && git push -q)
piped; code 2 "own changes in the way: it stops"; says "this copy has changes of its own"
grep -q "changed here" "$F/README.md"; ok "and they are still there" "$?"
page; ok "and the page goes on" "$?"
git -C "$F" checkout -q README.md
piped; code 0 "without them it updates"; says "nothing is built" "a new README needs no new image"; grep -q "changed there" "$F/README.md"; ok "to the newest state" "$?"

old="$(git -C "$REPO" rev-parse HEAD)"
piped --version "$old"; code 0 "a fixed version"; [ "$(git -C "$F" rev-parse HEAD)" = "$old" ]; ok "is the one asked for" "$?"
piped; code 0 "it stays there"; says "stays at a fixed version"
piped --version main; code 0 "and back"; grep -q "changed there" "$F/README.md"; ok "to the newest state again" "$?"
piped --version no-such-version; code 2 "a version that does not exist"

(cd "$work/author" && echo "RUN echo broken-on-purpose && false" >> backend/Dockerfile && git -c user.name=t -c user.email=t@example.org commit -qam broken && git push -q)
piped; code 2 "a new version that cannot be built"; says ">> " "it shows the line that went wrong"; says "What to do:"
page; ok "the page goes on with the old one" "$?"

run bash "$F/install.sh" --uninstall; code 0 "removed"
[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME")" ]; ok "no container is left" "$?"
[ "$(cat "$F/data/mine.txt")" = "my note" ]; ok "the notes are" "$?"
run bash "$F/install.sh" --uninstall; code 0 "removing it twice does no harm"

# What it says on other systems, in their own words
for system in "fedora:43|config-manager addrepo" "debian:trixie-slim|apt-get install docker.io docker-cli docker-compose" "ubuntu:24.04|apt-get install docker.io docker-compose-v2"; do
  run docker run --rm -v "$REPO/install.sh:/install.sh:ro" "${system%%|*}" bash /install.sh --check
  code 2 "${system%%|*}, empty"; says "${system#*|}"
done
finish
# END test_install.sh
