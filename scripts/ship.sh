#!/usr/bin/env bash
# scripts/ship.sh PATCH SHA256
#
# Everything else is in the patch, above its first "diff" line, as git format-patch writes it:
#   Subject: the commit message
#   After: scripts/xlab.sh ...     what to run when it is published (only xlab.sh is allowed)
# Ref: https://git-scm.com/docs/git-format-patch
# The older form, scripts/ship.sh PATCH "commit message", still works.
#
# Applies a git patch, then builds, tests, commits, pushes, deploys and checks the live site.
# If anything fails before the commit, the files are put back and nothing is published.
# Safe to repeat: a patch that is already applied is not applied twice.
# Replaces scripts/upgrade_labs.sh, which carried a second copy of every source file.
#
# RULES: set -u only. No in-place stream editor, no discarded stderr.
# Implements rules 3 9 15 20 21 28 29 30 37 39 40 43 47 48 53 54 55 57 of your list.
set -u

PATCH="${1:?usage: scripts/ship.sh PATCH SHA256}"
MESSAGE="${2:?usage: scripts/ship.sh PATCH SHA256}"
AFTER=""
STAMP="$(date -u +%Y%m%d%H%M%S)"
BACKUP=".backups/${STAMP}"
RESULTS="${BACKUP}/results.tsv"
LOG="${BACKUP}/run.txt"
NOTE="notes/ship_${STAMP}.txt"
FILES=()

log_result() { # name PASS|FAIL|SKIP detail
  printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$RESULTS"
  printf '[%s] %s %s: %s\n' "$2" "$(date -u +%FT%TZ)" "$1" "$3" >&2
}

# What Python, its threads, Node.js and bash print about an error that nothing caught. A program can print this and still end
# with 0: three runs passed that way before anybody saw it. So 0 alone is no proof. Tested in scripts/test_xlab.sh.
# Ref: https://docs.python.org/3/library/threading.html#threading.excepthook
UNCAUGHT='^Traceback \(most recent call last\)|^Exception (in thread|ignored)|UnhandledPromiseRejection|^[^ ]+: line [0-9]+: '

gate() { # name command...
  local name="$1" out="${BACKUP}/gate.txt" to copy rc i bad=""; shift
  local began="$SECONDS" before; before="$(python3 scripts/build_times.py --before)"
  printf '\n--- %s\n' "$name"
  exec {to}> >(tee "$out"); copy=$!  # not a pipe: what a gate finds out (the files, the port) has to stay in this shell
  "$@" >&"$to" 2>&1; rc=$?
  exec {to}>&-; for ((i = 0; i < 50; i++)); do kill -0 "$copy" 2>> "${BACKUP}/ended.txt" || break; sleep 0.1; done  # what it left running may keep this open
  python3 scripts/build_times.py --since "$before"  # why it was slow, if it was
  if [ "$rc" -eq 0 ] && bad="$(grep -aEm1 "$UNCAUGHT" "$out")"; then rc=1; log_result "$name" FAIL "exit 0, but nothing caught this error: ${bad}"
  elif [ "$rc" -eq 0 ]; then log_result "$name" PASS "exit 0, $((SECONDS - began)) s"
  else log_result "$name" FAIL "exit $rc, $((SECONDS - began)) s: $*"; fi
  return "$rc"
}

# npm ci removes and installs everything again, so skip it while the same packages are in place.
# Ref: https://docs.npmjs.com/cli/v11/commands/npm-ci
dependencies() {
  local want stamp=node_modules/.installed
  want="$({ cat package-lock.json; node --version; } | sha256sum | cut -c1-64)"
  if [ -s "$stamp" ] && [ "$(cat "$stamp")" = "$want" ]; then echo "packages: not changed, so not installed again"; return 0; fi
  npm ci --no-fund && printf '%s\n' "$want" > "$stamp"
}

# The tools themselves instead of npm and npx: these take about a second each time, and repeat what they think of your settings.
vite() { node_modules/.bin/vite "$@"; }
playwright() { node_modules/.bin/playwright "$@"; }

unit_tests() { node scripts/test_xnamespace_logic.mjs && bash scripts/test_xlab.sh && bash scripts/test_install.sh; }

preflight() {
  local t missing=0
  for t in git python3 node npm curl docker gh; do
    command -v "$t" >/dev/null || { printf 'missing: %s\n' "$t"; missing=2; }
  done
  [ "$missing" -eq 0 ] || return 2
  [ "$(git branch --show-current)" = main ] || { echo "switch to main first"; return 2; }
  git diff --cached --quiet || { echo "you have staged changes; commit or unstage them first"; return 2; }
  git fetch origin main || return 2
  git merge-base --is-ancestor origin/main HEAD || { echo "origin/main is ahead; run: git pull --ff-only"; return 2; }
  git push --dry-run origin main || { echo "cannot push; run: gh auth login && gh auth setup-git"; return 2; }
  local f
  while read -r _ _ f; do FILES+=("$f"); done < <(git apply --unidiff-zero --numstat "$PATCH")
  [ "${#FILES[@]}" -gt 0 ] || { echo "no files in ${PATCH}"; return 2; }
  printf 'files in this patch: %s\n' "${FILES[*]}"
  patch_state
}

# The patch records the git hash of every file before and after. Files that match neither are yours
# or newer, so nothing is touched. Ref: "index <hash>..<hash>", https://git-scm.com/docs/diff-format
patch_state() { # prints "before" or "after"
  python3 - "$PATCH" <<'PY'
import hashlib, pathlib, re, sys
seen, path = {}, None
for line in pathlib.Path(sys.argv[1]).read_text().splitlines():
    if m := re.match(r"diff --git a/(\S+) b/\1$", line):
        path = m[1]
    elif m := re.match(r"index ([0-9a-f]{40})\.\.([0-9a-f]{40})", line):
        data = pathlib.Path(path).read_bytes() if pathlib.Path(path).exists() else None
        blob = "0" * 40 if data is None else hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        seen[path] = "after" if blob == m[2] else "before" if blob == m[1] else "other"
other = [p for p, s in seen.items() if s == "other"]
if other or not seen or len(set(seen.values())) > 1:
    print("this patch was made for other versions of:", ", ".join(other or seen))
    raise SystemExit(2)
print(set(seen.values()).pop())
PY
}

backup() {
  local f
  for f in "${FILES[@]}"; do
    [ -e "$f" ] || continue
    mkdir -p "${BACKUP}/$(dirname "$f")" && cp -p "$f" "${BACKUP}/${f}" && cmp "$f" "${BACKUP}/${f}" || return 2
  done
}

restore() {
  local f
  for f in "${FILES[@]}"; do
    if [ -e "${BACKUP}/${f}" ]; then cp -p "${BACKUP}/${f}" "$f" && cmp "$f" "${BACKUP}/${f}"; else rm -f "$f"; fi
  done
  log_result restore PASS "files restored from ${BACKUP}; this patch was not committed"
}

apply_patch() {
  if [ "$(patch_state)" = before ]; then git apply --unidiff-zero "$PATCH" || return 2; fi
  [ "$(patch_state)" = after ] && echo "every file matches the tested version"
}

syntax() {
  local f
  for f in backend/*.py scripts/*.py; do python3 -m py_compile "$f" || return 2; done
  for f in install.sh scripts/*.sh scripts/desktop-bin/* lab/xsixel-demo; do bash -n "$f" || return 2; done
}

bundle() { vite build && test -s dist/index.html; }
asset() { grep -oE 'assets/index-[A-Za-z0-9_-]+\.js' "$@"; }

page_port() { # the one that the page has already; saved for the next "docker compose up" too
  FRONTEND_PORT="$(python3 scripts/page_port.py)" && export FRONTEND_PORT && API="http://127.0.0.1:${FRONTEND_PORT}" && printf 'the page: port %s\n' "$FRONTEND_PORT"
}

image() { # service, files: build its image only when one of the files changed
  local source; source="$(cat "${@:2}" | sha256sum | cut -c1-16)"
  if [ -n "$(docker compose images -q "$1")" ] && grep -qxs "$source" "data/$1.built"; then echo "$1 image: not changed, so not built"; return 0; fi
  local before; before="$(python3 scripts/build_times.py --before)"
  FRONTEND_TARGET=prebuilt docker compose build "$1" 2>&1 | tee "$BACKUP/build-$1.txt"
  [ "${PIPESTATUS[0]}" -eq 0 ] && printf '%s\n' "$source" > "data/$1.built" || return 2
  python3 scripts/build_times.py "$BACKUP/build-$1.txt" "$before" || echo "how long its steps took is not known"
}

stack() {
  image backend backend/Dockerfile backend/requirements.txt backend/main.py && image frontend Dockerfile.frontend nginx.conf || return 2
  chmod -R a+rX dist  # the web server in the container runs as another user
  COMPOSE_FILE=docker-compose.yml:docker-compose.dist.yml docker compose up -d --no-build --wait --wait-timeout 180 || return 2
  local got want; want="$(asset dist/index.html)"
  got="$(curl -fsS --retry 30 --retry-delay 2 --retry-all-errors "http://127.0.0.1:${FRONTEND_PORT}/" | asset)"
  [ "$got" = "$want" ] || { printf 'local page has %s, this build is %s\n' "$got" "$want"; return 2; }
  printf 'local page: %s\n' "$got"
  curl -fsS --retry 30 --retry-delay 2 --retry-all-errors "${API}/api/health" || return 2
  printf '\n'
  curl -fsS "${API}/api/host/probe" | python3 -c '
import json, sys
p = json.load(sys.stdin)
if not p["probed_at"]: raise SystemExit("backend cannot read data/host_probe.json")
for c in p["cards"]:
    print(c["node"], c["driver"], "timeline=%s eventfd=%s" % (c.get("timeline"), c.get("eventfd")), c.get("error", ""))
print("X server:", p["x"]["vendor"] or "not detected", p["x"]["release"], "present:", p["x"].get("present"))'
}

notes_api() {
  python3 - "$API" <<'PY'
import json, sys, time, urllib.error, urllib.parse, urllib.request
base = sys.argv[1] + "/api/"


def call(path, method="GET", body=None):
    req = urllib.request.Request(base + path, method=method, headers={"Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body else None)
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res), round((time.perf_counter() - start) * 1000)


note = f"apicheck {time.time_ns()}"
saved, save_ms = call("checkpoints", "POST", {"note": note})
query = "search?q=" + urllib.parse.quote(note)
found, search_ms = call(query)
call(f"checkpoints/{saved['id']}", "DELETE")
left, _ = call(query)
print(f"save {save_ms} ms, search {search_ms} ms, mode {found['mode']}, found {len(found['items'])}, after delete {len(left['items'])}")
if (found["mode"], len(found["items"]), len(left["items"])) != ("fts5", 1, 0):
    raise SystemExit("save, search or delete is wrong in the backend itself")
try:
    urllib.request.urlopen(urllib.request.Request(base + "health", headers={"Host": "another.example"}), timeout=20)
    raise SystemExit("the backend answers under the name of another site")
except urllib.error.HTTPError as exc:
    print(f"under another name: refused with {exc.code}")
PY
}

commit() {
  local f n
  for f in "${FILES[@]}"; do
    if git check-ignore -v "$f"; then echo "ignored by git: $f"; return 2; fi
    git add -- "$f" || return 2
  done
  n="$(git diff --cached --name-only | wc -l)"
  printf 'staged files: %s (at most %s expected)\n' "$n" "${#FILES[@]}"
  git diff --cached --stat
  [ "$n" -le "${#FILES[@]}" ] || return 2
  if [ "$n" -eq 0 ]; then echo "nothing new to commit"; else git commit -m "$MESSAGE"; fi
}

slug() {
  git remote get-url origin | python3 -c '
import re, sys
m = re.search(r"github\.com[:/]([^/]+)/(.+?)(?:\.git)?$", sys.stdin.read().strip())
if not m: raise SystemExit("origin is not a GitHub remote")
print(m[1] + "/" + m[2])'
}

run_id() { gh api "repos/$1/actions/workflows/pages.yml/runs?head_sha=$2" --jq '.workflow_runs[0].id // empty'; }

# Ref: https://docs.github.com/en/rest/actions/workflow-runs
deploy() {
  local repo sha id="" state="" last="" i
  repo="$(slug)" || return 2
  sha="$(git rev-parse HEAD)"
  # Only an evidence commit has no run. After any other push, wait for GitHub's own tests, also if the page did not change.
  if git log -1 --format=%s | grep -qF '[skip ci]' && is_live "$(page_url)" 0; then echo "this build is live already, so there is nothing to deploy"; return 0; fi
  # A rerun may sit on top of an evidence commit, which has no run of its own.
  for i in 1 2 3 4 5 6; do id="$(run_id "$repo" "$sha")"; [ -n "$id" ] && break; sleep 5; done
  if [ -z "$id" ]; then
    echo "no run for ${sha}; starting one"
    gh workflow run pages.yml -R "$repo" || return 2
    for i in 1 2 3 4 5 6; do sleep 5; id="$(run_id "$repo" "$sha")"; [ -n "$id" ] && break; done
  fi
  case "$id" in ''|*[!0-9]*) echo "no workflow run found"; return 2 ;; esac
  for i in $(seq 1 90); do
    state="$(gh api "repos/${repo}/actions/runs/${id}" --jq '.status + " " + (.conclusion // "-")')"
    if [ "$state" != "$last" ]; then printf '%s run %s: %s\n' "$(date -u +%TZ)" "$id" "$state"; last="$state"; fi
    case "$state" in "completed success") return 0 ;; completed*) gh run view "$id" -R "$repo" --log-failed; return 2 ;; esac
    sleep 5
  done
  return 2
}

page_url() { local repo; repo="$(slug)" && printf 'https://%s.github.io/%s/\n' "${repo%%/*}" "${repo##*/}"; }

is_live() { # the page names this build's script, and that script has arrived complete
  local url="$1" want; want="$(asset dist/index.html)"
  [ "$(curl -fsS "${url}?t=${STAMP}${2}" | asset)" = "$want" ] || return 1
  [ "$(curl -fsS "${url}${want}?t=${STAMP}${2}" | sha256sum)" = "$(sha256sum < "dist/${want}")" ]
}

live() { # the file name holds a hash of the content, so an equal name means this exact build is live
  local url want i
  url="$(page_url)" || return 2
  want="$(asset dist/index.html)"
  for i in $(seq 1 24); do
    if is_live "$url" "$i"; then printf 'live: %s%s\n' "$url" "$want"; return 0; fi
    sleep 5
  done
  printf 'the live site does not have this build yet: %s\n' "$want"
  return 2
}

browser() { # Playwright's own browser, fetched once for each version of it
  local place n=0 missing=0
  while read -r place; do n=$((n + 1)); [ -e "$place/INSTALLATION_COMPLETE" ] || missing=1; done \
    < <(playwright install --dry-run chromium | awk 'sub(/^ *Install location: */, "")')
  if [ "$n" -gt 0 ] && [ "$missing" -eq 0 ]; then echo "the browser for the tests is here"; return 0; fi
  playwright install chromium
}

live_tests() { # a network that drops for a moment says nothing about the page, so wait for it and look again
  local i out=".backups/live-${STAMP}.log"
  for i in 1 2 3; do
    playwright test --retries=1 -g "GitHub Pages" 2>&1 | tee "$out"
    if [ "${PIPESTATUS[0]}" -eq 0 ]; then return 0; fi
    # Ref: https://source.chromium.org/chromium/chromium/src/+/main:net/base/net_error_list.h
    grep -qE 'net::ERR_(NETWORK_CHANGED|NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|ADDRESS_UNREACHABLE|CONNECTION_TIMED_OUT)' "$out" || return 1
    [ "$i" -lt 3 ] || return 1
    echo "your network dropped during this check; waiting for it, then checking again"
    curl -fsS -o /dev/null --retry 24 --retry-delay 5 --retry-all-errors "$(page_url)" || return 1
  done
}

finish() { # hard gate: every required result must be PASS; SKIP is never PASS
  python3 - "$RESULTS" <<'PY'
import datetime, pathlib, sqlite3, sys
rows = [line.split("\t") for line in pathlib.Path(sys.argv[1]).read_text().splitlines()]
rules = {"preflight": 28, "backup": 21, "patch": 9, "dependencies": 28, "unit tests": 3, "syntax": 20, "build": 4,
         "docker stack": 32, "notes API": 29, "e2e local": 29, "commit": 43, "push": 47, "deploy": 33,
         "live site": 55, "e2e live": 29}
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
pathlib.Path("data").mkdir(exist_ok=True)
db = sqlite3.connect("data/audit.db")
db.execute("CREATE TABLE IF NOT EXISTS rule_compliance(rule_id, script_name, passed, evidence, ts)")
db.executemany("INSERT INTO rule_compliance VALUES (?,?,?,?,?)",
               [(rules.get(n, 48), "ship.sh", s == "PASS", f"{n}: {s} {d}", now) for n, s, d in rows])
db.commit()
print("\nRESULT (read back from data/audit.db)")
for row in db.execute("SELECT rule_id, evidence FROM rule_compliance WHERE ts = ?", (now,)):
    print("  rule %-3s %s" % row)
status = {n: s for n, s, _ in rows}
bad = [n for n in rules if status.get(n) != "PASS"]
if bad:
    raise SystemExit("NOT DONE. Missing, skipped or failed: " + ", ".join(bad))
print("DONE. Every required gate passed.")
PY
}

work() {
  gate preflight preflight || return 2
  gate backup backup || return 2
  if ! gate patch apply_patch || ! gate dependencies dependencies \
    || ! gate "unit tests" unit_tests \
    || ! gate syntax syntax || ! gate build bundle; then restore; return 2; fi
  gate "page port" page_port || { restore; return 2; }
  printf '\n--- host probe\n'
  if python3 scripts/host_probe.py data/host_probe.json >/dev/null; then log_result "host probe" PASS "data/host_probe.json"
  else log_result "host probe" FAIL "see the error above; the site still works"; fi
  gate "docker stack" stack || { restore; return 2; }
  gate "notes API" notes_api || { restore; return 2; }
  gate "test browser" browser || { restore; return 2; }
  LOCAL_URL="http://127.0.0.1:${FRONTEND_PORT}/" gate "e2e local" playwright test -g local || { restore; return 2; }
  gate commit commit || return 2
  gate push git push origin main || return 2
  gate deploy deploy || return 2
  gate "live site" live || return 2
  printf '\nLocal copy, never needs permission: http://127.0.0.1:%s/\n' "$FRONTEND_PORT"
  LOCAL_URL="http://127.0.0.1:${FRONTEND_PORT}/" PAGES_URL="$(page_url)" gate "e2e live" live_tests
}

evidence() {
  local sha url repo last
  repo="$(slug)" || return 2
  last="$(git ls-files 'notes/ship_*' | tail -n 1)"
  # The same version again, all gates passed, and its evidence says so already: a second copy would say nothing new.
  if [ "$RC" -eq 0 ] && [ "$(git rev-parse HEAD)" = "$BEFORE" ] && git log -1 --format=%s | grep -q '^docs: ship evidence ' && grep -qxF 'DONE. Every required gate passed.' "$last"; then
    printf 'nothing new was published, so there is no new evidence either. This run is in %s; the evidence of this version:\n' "$LOG"
    printf 'https://raw.githubusercontent.com/%s/%s/%s\n' "$repo" "$BEFORE" "$last"
    return 0
  fi
  mkdir -p notes && cp "$LOG" "$NOTE" && git add -f -- "$NOTE" || return 2
  git commit -q -m "docs: ship evidence ${STAMP} [skip ci]" -- "$NOTE" && git push -q origin main || return 2
  sha="$(git rev-parse HEAD)"
  url="https://raw.githubusercontent.com/${repo}/${sha}/${NOTE}"
  curl -fsS --retry 12 --retry-delay 5 --retry-all-errors -o /dev/null "$url" || return 2
  printf '%s\n' "$url"
}

if [ "$(tail -n 1 "$0")" != "# END ship.sh" ]; then echo "script is truncated; paste it again" >&2; exit 2; fi
PATCH="$(realpath "$PATCH")"
cd "$(dirname "$0")/.." || exit 2
[ -d .git ] || { echo "not a git repository: $PWD" >&2; exit 2; }
[ -s "$PATCH" ] || { echo "patch not found: $PATCH" >&2; exit 2; }
header() { awk -v k="$1: " '/^diff --git / { exit } index($0, k) == 1 { print substr($0, length(k) + 1); exit }' "$PATCH"; }
if [[ "$MESSAGE" =~ ^[0-9a-f]{64}$ ]]; then
  if [ "$(sha256sum < "$PATCH" | cut -c1-64)" != "$MESSAGE" ]; then
    echo "The patch did not arrive complete, so nothing was changed. Copy the whole block again." >&2; exit 2
  fi
  MESSAGE="$(header Subject)"; AFTER="$(header After)"
  [ -n "$MESSAGE" ] || { echo "the patch has no Subject: line" >&2; exit 2; }
  case "$AFTER" in ''|"scripts/xlab.sh "*) ;; *) echo "not allowed after an update: $AFTER" >&2; exit 2 ;; esac
fi
mkdir -p "$BACKUP" && : > "$RESULTS"
BEFORE="$(git rev-parse HEAD)"
{ work; printf '\nTotal time: %s s\n' "$SECONDS"; finish; } 2>&1 | tee "$LOG"
RC="${PIPESTATUS[0]}"
if grep -q "$(printf 'push\tPASS')" "$RESULTS"; then
  # An open page offers to reload when it is out of date, so only the first run opens a tab.
  if [ -z "$(git ls-files 'notes/ship_*')" ] && command -v xdg-open >/dev/null; then xdg-open "$(page_url)"; fi
  evidence || { echo "evidence was not published; it is in ${LOG}" >&2; RC=2; }
fi
if [ "$RC" -eq 0 ] && [ -n "$AFTER" ]; then
  read -r -a AFTER <<< "$AFTER"
  gate "after publishing" env PYTHONUNBUFFERED=1 bash "${AFTER[@]}"; RC=$?
  cat "${BACKUP}/gate.txt" >> "$LOG"  # only in the log here: it names your nodes, so it does not belong into the evidence
  if [ "$RC" -ne 0 ]; then echo "The update itself is published and complete. Only this last step failed."; fi
fi
# Whatever happened above: the control desk's helper must not go on with files that are not there any more. When the build on GitHub
# failed on 30 Dec 2026, the last step was left out, and the old helper sent new files to the nodes. It says so if there is nothing to do.
printf 'control desk: '; bash scripts/xlab.sh control renew || echo "its helper could not be renewed. Start it with: scripts/xlab.sh control" >&2
exit "$RC"
# END ship.sh
