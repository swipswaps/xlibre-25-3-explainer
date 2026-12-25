#!/usr/bin/env bash
# Experiment 3: isolate framework floor with bare POST endpoints.
#
# Baseline (commit a40aeb8, after exp1 async def + exp2 pure ASGI):
#   /api/checkpoints: TTFB 207.0ms, X-Process-Time 203.7ms,
#     pre-handler 130.4ms (proc - handler), handler 73.3ms (commit 72.2ms)
#   X-Receive-Ms 0.0ms -> body arrives immediately.
#
# Add:
#   POST /api/echo            bare, no pydantic, with Response param
#   POST /api/echo_pydantic   with pydantic CheckpointIn param
#
# Measure all three; pre-handler = proc - handler (handler forced to 0.0).
# If /api/echo pre-handler is ~5ms:
#   framework fine; ~125ms is pydantic/CheckpointIn-specific.
# If /api/echo pre-handler is ~130ms:
#   framework/uvicorn/host floor; pydantic innocent.
set -u

if [ -z "${REPO_DIR:-}" ]; then
  if [ -d "$PWD/.git" ] && [ "$(basename "$PWD")" = "xlibre-25-3-explainer" ]; then
    REPO_DIR="$PWD"
  else
    REPO_DIR="$PWD/xlibre-25-3-explainer"
  fi
fi

FULL_REPO="${FULL_REPO:-swipswaps/xlibre-25-3-explainer}"
HEALTH="http://127.0.0.1:8000/api/health"
CPS="http://127.0.0.1:8000/api/checkpoints"
ECHO="http://127.0.0.1:8000/api/echo"
ECHOP="http://127.0.0.1:8000/api/echo_pydantic"
BASELINE_PRE="130.4"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

[ -d "$REPO_DIR/.git" ] || { err "no repo at $REPO_DIR"; exit 0; }

log "Adding /api/echo and /api/echo_pydantic to backend/main.py"
python3 - "$REPO_DIR/backend/main.py" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

if "/api/echo_pydantic" in text:
    print("[INFO] echo endpoints already present; skipping")
    sys.exit(0)

anchor = '@app.get("/api/search")'
if anchor not in text:
    print("[ERROR] /api/search anchor not found")
    sys.exit(0)

insert = '''@app.post("/api/echo")
async def echo(response: Response):
    response.headers["X-Handler-Ms"] = "0.0"
    return {"ok": True}


@app.post("/api/echo_pydantic")
async def echo_pydantic(payload: CheckpointIn, response: Response):
    response.headers["X-Handler-Ms"] = "0.0"
    return {"ok": True, "len": len(payload.note)}


'''
text = text.replace(anchor, insert + anchor, 1)
path.write_text(text, encoding="utf-8")
print("[INFO] echo endpoints added")
PY

log "py_compile check"
python3 -m py_compile "$REPO_DIR/backend/main.py" || { err "py_compile failed"; exit 0; }

log "Rebuilding backend"
(cd "$REPO_DIR" && docker compose up -d --build backend) || { err "rebuild failed"; exit 0; }

log "Waiting for health"
i=1
while [ "$i" -le 20 ]; do
  curl -fsS -m 2 "$HEALTH" >/dev/null && { log "healthy"; break; }
  sleep 2; i=$((i + 1))
done

log "Warm-up all three endpoints"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' -d '{}' "$ECHO" || warn "warmup echo failed"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' -d '{"note":"warmup"}' "$ECHOP" || warn "warmup echo_pydantic failed"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' -d '{"note":"warmup-exp3"}' "$CPS" || warn "warmup checkpoints failed"

TMP="$(mktemp -d)"
measure() {
  local name="$1"; local url="$2"; local body="$3"
  local j=1
  : > "$TMP/${name}_timings.txt"
  while [ "$j" -le 5 ]; do
    local m="exp3-${name}-$(date +%s%N)-$j"
    local payload
    if [ "$body" = "NOTE" ]; then payload="{\"note\":\"$m\"}"; else payload="$body"; fi
    curl -sS -o /dev/null -D "$TMP/${name}_hdr_$j.txt" -w '%{time_starttransfer} %{http_code}\n' \
      -X POST -H 'Content-Type: application/json' \
      -d "$payload" "$url" >> "$TMP/${name}_timings.txt" 2>&1 \
      || printf '0 000\n' >> "$TMP/${name}_timings.txt"
    j=$((j + 1))
  done
}

log "Measuring /api/echo (5x)"
measure echo "$ECHO" '{}'
log "Measuring /api/echo_pydantic (5x)"
measure echo_pydantic "$ECHOP" 'NOTE'
log "Measuring /api/checkpoints (5x)"
measure checkpoints "$CPS" 'NOTE'

log "Breakdown"
python3 - "$TMP" "$BASELINE_PRE" <<'PY_STATS'
import sys, os

tmp = sys.argv[1]
baseline_pre = float(sys.argv[2])

def load(name):
    rows = []
    timings_path = os.path.join(tmp, f"{name}_timings.txt")
    if not os.path.exists(timings_path):
        return rows
    with open(timings_path, encoding="utf-8") as fh:
        for i, line in enumerate(fh, 1):
            p = line.strip().split()
            if len(p) < 2: continue
            try:
                ttfb = float(p[0]) * 1000
                code = p[1]
            except ValueError:
                continue
            headers = {}
            hdr_path = os.path.join(tmp, f"{name}_hdr_{i}.txt")
            try:
                with open(hdr_path, encoding="utf-8") as hf:
                    for hl in hf:
                        if ":" in hl:
                            k, v = hl.split(":", 1)
                            headers[k.strip().lower()] = v.strip()
            except Exception:
                pass
            rows.append({
                "ttfb": ttfb, "code": code,
                "proc": float(headers.get("x-process-time", 0) or 0),
                "handler": float(headers.get("x-handler-ms", 0) or 0),
                "commit": float(headers.get("x-commit-ms", 0) or 0),
            })
    return rows

def med(rows, key):
    if not rows: return 0.0
    vals = sorted(r[key] for r in rows)
    n = len(vals)
    return vals[n//2] if n % 2 else (vals[n//2 - 1] + vals[n//2]) / 2

def code_summary(rows):
    codes = {}
    for r in rows:
        codes[r["code"]] = codes.get(r["code"], 0) + 1
    return ",".join(f"{k}x{v}" for k, v in sorted(codes.items()))

echo = load("echo")
echop = load("echo_pydantic")
cps = load("checkpoints")

if not echo or not echop or not cps:
    print("no samples in one or more endpoints"); sys.exit(0)

e_ttfb = med(echo, "ttfb"); e_proc = med(echo, "proc"); e_handler = med(echo, "handler")
ep_ttfb = med(echop, "ttfb"); ep_proc = med(echop, "proc"); ep_handler = med(echop, "handler")
c_ttfb = med(cps, "ttfb"); c_proc = med(cps, "proc"); c_handler = med(cps, "handler"); c_commit = med(cps, "commit")

e_pre = e_proc - e_handler
ep_pre = ep_proc - ep_handler
c_pre = c_proc - c_handler

print(f"/api/echo            codes={code_summary(echo)}")
print(f"  TTFB={e_ttfb:.1f}ms  proc={e_proc:.1f}ms  handler={e_handler:.1f}ms  pre={e_pre:.1f}ms")
print(f"/api/echo_pydantic   codes={code_summary(echop)}")
print(f"  TTFB={ep_ttfb:.1f}ms  proc={ep_proc:.1f}ms  handler={ep_handler:.1f}ms  pre={ep_pre:.1f}ms")
print(f"/api/checkpoints     codes={code_summary(cps)}")
print(f"  TTFB={c_ttfb:.1f}ms  proc={c_proc:.1f}ms  handler={c_handler:.1f}ms  commit={c_commit:.1f}ms  pre={c_pre:.1f}ms  (baseline {baseline_pre:.1f}ms)")
print("")
pydantic_cost = ep_pre - e_pre
db_commit_cost = c_handler - c_commit
print(f"pydantic cost (echo_pydantic.pre - echo.pre) : {pydantic_cost:+.1f}ms")
print(f"checkpoint handler minus commit               : {db_commit_cost:+.1f}ms")
print("")

if e_pre < 30:
    print(f"VERDICT: framework floor is {e_pre:.0f}ms (bare POST is fast).")
    if pydantic_cost > 50:
        print(f"        pydantic CheckpointIn costs ~{pydantic_cost:.0f}ms - that is the 130ms.")
        print("        Next: exp 4 - bypass pydantic by parsing await request.json() manually.")
    else:
        print(f"        pydantic cost is only {pydantic_cost:+.0f}ms.")
        print("        Then pre-handler 130ms for checkpoints must be Response injection")
        print("        or something specific to the checkpoint route.")
        print("        Next: exp 4 - remove Response param, set headers via ASGI middleware.")
elif e_pre < 80:
    print(f"VERDICT: framework floor is {e_pre:.0f}ms (elevated but not dominant).")
    print(f"        pydantic adds {pydantic_cost:+.0f}ms.")
else:
    print(f"VERDICT: framework floor is ~{e_pre:.0f}ms - uvicorn/loop/host is the cost.")
    print("        pydantic is innocent (only adds "
          f"{pydantic_cost:+.0f}ms).")
    print("        Investigate: CPU contention, GC pauses, container throttling,")
    print("        or check if another process is holding the uvicorn event loop.")
PY_STATS

rm -rf "$TMP"

log "Committing"
(
  cd "$REPO_DIR" || exit 0
  git branch -M main || warn "branch normalize failed"
  [ -n "$(git config user.name || true)" ] || git config user.name "swipswaps"
  [ -n "$(git config user.email || true)" ] || git config user.email "swipswaps@users.noreply.github.com"
  git add -A
  if ! git diff --cached --quiet; then
    git commit -m "exp3: add bare /api/echo and /api/echo_pydantic to isolate framework floor" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
