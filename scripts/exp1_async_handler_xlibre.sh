#!/usr/bin/env bash
# Experiment 1: change create_checkpoint from def to async def.
# Hypothesis: the 114ms pre-handler cost is BaseHTTPMiddleware +
# run_in_threadpool dispatch for the sync handler. If X-Process-Time
# minus X-Handler-Ms drops after this change, threadpool dispatch was
# the cause.
#
# Baseline (commit 4bf3753):
#   curl TTFB 186.0ms
#   X-Process-Time 183.3ms
#   pre-handler (proc - handler) 114.0ms
#   X-Handler-Ms 69.3ms (of which X-Commit-Ms 67.5ms)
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
BASELINE_PRE="114.0"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

[ -d "$REPO_DIR/.git" ] || { err "no repo at $REPO_DIR"; exit 0; }

log "Patching create_checkpoint: def -> async def"
python3 - "$REPO_DIR/backend/main.py" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

old = '@app.post("/api/checkpoints")\ndef create_checkpoint('
new = '@app.post("/api/checkpoints")\nasync def create_checkpoint('

if "async def create_checkpoint(" in text:
    print("[INFO] already async; skipping")
    sys.exit(0)
if old not in text:
    print("[ERROR] def create_checkpoint anchor not found")
    sys.exit(0)

text = text.replace(old, new, 1)
path.write_text(text, encoding="utf-8")
print("[INFO] create_checkpoint is now async def")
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

log "Warm-up POST"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' \
  -d '{"note":"warmup-exp1"}' "$CPS" || warn "warmup failed"

log "Measuring POST 5x"
TMP="$(mktemp -d)"
j=1
while [ "$j" -le 5 ]; do
  m="exp1-$(date +%s%N)-$j"
  curl -sS -o /dev/null -D "$TMP/hdr_$j.txt" -w '%{time_starttransfer} %{http_code}\n' \
    -X POST -H 'Content-Type: application/json' \
    -d "{\"note\":\"$m\"}" "$CPS" >> "$TMP/timings.txt" 2>&1 \
    || printf '0 000\n' >> "$TMP/timings.txt"
  j=$((j + 1))
done

log "Breakdown"
python3 - "$TMP" "$BASELINE_PRE" <<'PY_STATS'
import sys
tmp = sys.argv[1]
baseline_pre = float(sys.argv[2])

rows = []
with open(f"{tmp}/timings.txt", encoding="utf-8") as fh:
    for i, line in enumerate(fh, 1):
        p = line.strip().split()
        if len(p) < 2: continue
        try:
            ttfb = float(p[0]) * 1000
            code = p[1]
        except ValueError:
            continue
        headers = {}
        try:
            with open(f"{tmp}/hdr_{i}.txt", encoding="utf-8") as hf:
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
            "conn": float(headers.get("x-conn-ms", 0) or 0),
            "exec": float(headers.get("x-exec-ms", 0) or 0),
            "commit": float(headers.get("x-commit-ms", 0) or 0),
        })

if not rows:
    print("no samples"); sys.exit(0)

def med(key):
    vals = sorted(r[key] for r in rows)
    n = len(vals)
    return vals[n//2] if n % 2 else (vals[n//2 - 1] + vals[n//2]) / 2

codes = {}
for r in rows:
    codes[r["code"]] = codes.get(r["code"], 0) + 1
cs = ",".join(f"{k}x{v}" for k, v in sorted(codes.items()))

ttfb = med("ttfb"); proc = med("proc"); handler = med("handler")
conn = med("conn"); exec_ = med("exec"); commit = med("commit")
pre_handler = proc - handler
delta = pre_handler - baseline_pre

print(f"samples={len(rows)} codes={cs}")
print("")
print(f"curl TTFB median          : {ttfb:.1f}ms")
print(f"  X-Process-Time (server) : {proc:.1f}ms")
print(f"    pre-handler (proc-hand): {pre_handler:.1f}ms  (baseline {baseline_pre:.1f}ms, delta {delta:+.1f}ms)")
print(f"    X-Handler-Ms          : {handler:.1f}ms")
print(f"      X-Conn-Ms           : {conn:.1f}ms")
print(f"      X-Exec-Ms           : {exec_:.1f}ms")
print(f"      X-Commit-Ms         : {commit:.1f}ms")
print("")
if delta < -50:
    print(f"VERDICT: pre-handler dropped by {abs(delta):.0f}ms.")
    print("        threadpool dispatch for the sync handler was the cost.")
    print("        Keep async def. Next: try dropping BaseHTTPMiddleware.")
elif delta > 50:
    print(f"VERDICT: pre-handler INCREASED by {delta:.0f}ms. Unusual.")
    print("        Re-run to confirm; async def should not add cost.")
else:
    print(f"VERDICT: pre-handler unchanged ({delta:+.0f}ms).")
    print("        Threadpool dispatch was not the cost.")
    print("        Next: drop BaseHTTPMiddleware (experiment 2),")
    print("        then bypass pydantic body parsing (experiment 3).")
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
    git commit -m "exp1: async def create_checkpoint to test threadpool dispatch cost" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
