#!/usr/bin/env bash
# Option C: instrument the POST handler to separate FastAPI/uvicorn/pydantic
# overhead from the SQLite fsync cost.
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

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

[ -d "$REPO_DIR/.git" ] || { err "no repo at $REPO_DIR"; exit 0; }

log "Patching backend/main.py"
python3 - "$REPO_DIR/backend/main.py" <<'PY_PATCH'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

if "X-Handler-Ms" in text:
    print("[INFO] already patched; skipping")
    sys.exit(0)

old_imports = (
    "import os\n"
    "import re\n"
    "import sqlite3\n"
    "from datetime import datetime, timezone\n"
    "from fastapi import FastAPI, Query\n"
    "from fastapi.middleware.cors import CORSMiddleware\n"
    "from pydantic import BaseModel, Field\n"
)
new_imports = (
    "import os\n"
    "import re\n"
    "import sqlite3\n"
    "import time\n"
    "from datetime import datetime, timezone\n"
    "from fastapi import FastAPI, Query, Response\n"
    "from fastapi.middleware.cors import CORSMiddleware\n"
    "from pydantic import BaseModel, Field\n"
)
if old_imports not in text:
    print("[ERROR] imports anchor not found"); sys.exit(0)
text = text.replace(old_imports, new_imports, 1)

old_cors = '    allow_headers=["*"],\n)'
new_cors = (
    '    allow_headers=["*"],\n'
    '    expose_headers=["X-Conn-Ms", "X-Exec-Ms", "X-Commit-Ms", "X-Handler-Ms", "X-Process-Time"],\n'
    ')'
)
if old_cors not in text:
    print("[ERROR] cors anchor not found"); sys.exit(0)
text = text.replace(old_cors, new_cors, 1)

old_mw = (
    '@app.middleware("http")\n'
    'async def add_private_network_header(request, call_next):\n'
    '    response = await call_next(request)\n'
    '    response.headers["Access-Control-Allow-Private-Network"] = "true"\n'
    '    return response\n'
)
new_mw = (
    '@app.middleware("http")\n'
    'async def add_timing_and_pna_header(request, call_next):\n'
    '    start = time.perf_counter()\n'
    '    response = await call_next(request)\n'
    '    elapsed = (time.perf_counter() - start) * 1000\n'
    '    response.headers["Access-Control-Allow-Private-Network"] = "true"\n'
    '    response.headers["X-Process-Time"] = f"{elapsed:.1f}"\n'
    '    return response\n'
)
if old_mw not in text:
    print("[ERROR] middleware anchor not found"); sys.exit(0)
text = text.replace(old_mw, new_mw, 1)

old_fn = (
    '@app.post("/api/checkpoints")\n'
    'def create_checkpoint(payload: CheckpointIn):\n'
    '    note = payload.note.strip()\n'
    '    created_at = datetime.now(timezone.utc).isoformat()\n'
    '    conn = get_conn()\n'
    '    try:\n'
    '        cur = conn.execute(\n'
    '            "INSERT INTO checkpoints (note, created_at) VALUES (?, ?)",\n'
    '            (note, created_at),\n'
    '        )\n'
    '        conn.commit()\n'
    '        return {"id": cur.lastrowid, "note": note, "created_at": created_at}\n'
    '    finally:\n'
    '        conn.close()\n'
)
new_fn = (
    '@app.post("/api/checkpoints")\n'
    'def create_checkpoint(payload: CheckpointIn, response: Response):\n'
    '    t0 = time.perf_counter()\n'
    '    note = payload.note.strip()\n'
    '    created_at = datetime.now(timezone.utc).isoformat()\n'
    '    t1 = time.perf_counter()\n'
    '    conn = get_conn()\n'
    '    t2 = time.perf_counter()\n'
    '    try:\n'
    '        cur = conn.execute(\n'
    '            "INSERT INTO checkpoints (note, created_at) VALUES (?, ?)",\n'
    '            (note, created_at),\n'
    '        )\n'
    '        t3 = time.perf_counter()\n'
    '        conn.commit()\n'
    '        t4 = time.perf_counter()\n'
    '        response.headers["X-Conn-Ms"] = f"{(t2 - t1) * 1000:.1f}"\n'
    '        response.headers["X-Exec-Ms"] = f"{(t3 - t2) * 1000:.1f}"\n'
    '        response.headers["X-Commit-Ms"] = f"{(t4 - t3) * 1000:.1f}"\n'
    '        response.headers["X-Handler-Ms"] = f"{(t4 - t0) * 1000:.1f}"\n'
    '        return {"id": cur.lastrowid, "note": note, "created_at": created_at}\n'
    '    finally:\n'
    '        conn.close()\n'
)
if old_fn not in text:
    print("[ERROR] handler anchor not found"); sys.exit(0)
text = text.replace(old_fn, new_fn, 1)

path.write_text(text, encoding="utf-8")
print("[INFO] backend/main.py patched")
PY_PATCH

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

log "Measuring POST 5x with headers"
TMP="$(mktemp -d)"
j=1
while [ "$j" -le 5 ]; do
  m="prof-$(date +%s%N)-$j"
  curl -sS -o /dev/null -D "$TMP/hdr_$j.txt" -w '%{time_starttransfer} %{http_code}\n' \
    -X POST -H 'Content-Type: application/json' \
    -d "{\"note\":\"$m\"}" "$CPS" >> "$TMP/timings.txt" 2>&1 \
    || printf '0 000\n' >> "$TMP/timings.txt"
  j=$((j + 1))
done

log "Breakdown"
python3 - "$TMP" <<'PY_STATS'
import sys
tmp = sys.argv[1]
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
other = handler - conn - exec_ - commit
fastapi_overhead = proc - handler
network = ttfb - proc

print(f"samples={len(rows)} codes={cs}")
print(f"")
print(f"curl TTFB median          : {ttfb:.1f}ms")
print(f"  network (TTFB - proc)   : {network:.1f}ms")
print(f"  X-Process-Time (server) : {proc:.1f}ms")
print(f"    FastAPI/route/serialize: {fastapi_overhead:.1f}ms")
print(f"    X-Handler-Ms          : {handler:.1f}ms")
print(f"      X-Conn-Ms           : {conn:.1f}ms  (open conn + PRAGMAs)")
print(f"      X-Exec-Ms           : {exec_:.1f}ms  (INSERT + FTS5 trigger)")
print(f"      X-Commit-Ms         : {commit:.1f}ms  (WAL fsync - the floor)")
print(f"      other               : {other:.1f}ms  (strip + isoformat)")
print(f"")
if commit > 100:
    print(f"VERDICT: X-Commit-Ms is {commit:.0f}ms - WAL fsync is the dominant cost.")
    print("        Options: accept fsync, tmpfs data/, or move off btrfs.")
elif fastapi_overhead > 50:
    print(f"VERDICT: FastAPI/route/pydantic/serialize is {fastapi_overhead:.0f}ms.")
    print("        Suspects: pydantic validation, response JSON serialization, CORS middleware.")
else:
    print(f"VERDICT: breakdown is balanced. Commit={commit:.0f}ms, FastAPI overhead={fastapi_overhead:.0f}ms.")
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
    git commit -m "feat: instrument POST handler with X-Process-Time and per-stage timings" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
