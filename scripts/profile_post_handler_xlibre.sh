#!/usr/bin/env bash
# Option C: rewrite backend/main.py wholesale with timing instrumentation.
# Rewriting avoids anchor mismatches when the file has changed across edits.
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

log "Rewriting backend/main.py with timing instrumentation"
cat > "$REPO_DIR/backend/main.py" <<'PY_EOF'
import os
import re
import sqlite3
import time
from datetime import datetime, timezone

from fastapi import FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB_PATH = os.environ.get("SQLITE_DB_PATH", "/data/xlibre_explainer.db")
VEC_AVAILABLE = False

app = FastAPI(title="XLibre 25.3 Explainer Backend", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://swipswaps.github.io"],
    allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Conn-Ms", "X-Exec-Ms", "X-Commit-Ms", "X-Handler-Ms", "X-Process-Time"],
)


@app.middleware("http")
async def add_timing_and_pna_header(request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = (time.perf_counter() - start) * 1000
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    response.headers["X-Process-Time"] = f"{elapsed:.1f}"
    return response


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db():
    global VEC_AVAILABLE
    conn = get_conn()
    try:
        try:
            import sqlite_vec
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
            VEC_AVAILABLE = True
        except Exception:
            VEC_AVAILABLE = False

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checkpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS checkpoints_fts
            USING fts5(note, content='checkpoints', content_rowid='id')
            """
        )
        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS checkpoints_ai
            AFTER INSERT ON checkpoints
            BEGIN
                INSERT INTO checkpoints_fts(rowid, note)
                VALUES (new.id, new.note);
            END;
            """
        )
        conn.commit()
    finally:
        conn.close()


init_db()


class CheckpointIn(BaseModel):
    note: str = Field(min_length=1, max_length=4000)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "db_path": DB_PATH,
        "wal_enabled": True,
        "vec_available": VEC_AVAILABLE,
    }


@app.get("/api/checkpoints")
def list_checkpoints(limit: int = Query(default=100, ge=1, le=500)):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, note, created_at FROM checkpoints ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {"items": [dict(row) for row in rows]}
    finally:
        conn.close()


@app.post("/api/checkpoints")
def create_checkpoint(payload: CheckpointIn, response: Response):
    t0 = time.perf_counter()
    note = payload.note.strip()
    created_at = datetime.now(timezone.utc).isoformat()
    t1 = time.perf_counter()
    conn = get_conn()
    t2 = time.perf_counter()
    try:
        cur = conn.execute(
            "INSERT INTO checkpoints (note, created_at) VALUES (?, ?)",
            (note, created_at),
        )
        t3 = time.perf_counter()
        conn.commit()
        t4 = time.perf_counter()
        response.headers["X-Conn-Ms"] = f"{(t2 - t1) * 1000:.1f}"
        response.headers["X-Exec-Ms"] = f"{(t3 - t2) * 1000:.1f}"
        response.headers["X-Commit-Ms"] = f"{(t4 - t3) * 1000:.1f}"
        response.headers["X-Handler-Ms"] = f"{(t4 - t0) * 1000:.1f}"
        return {"id": cur.lastrowid, "note": note, "created_at": created_at}
    finally:
        conn.close()


@app.get("/api/search")
def search_checkpoints(q: str = Query(min_length=1)):
    tokens = [f'"{token}"' for token in re.findall(r"[A-Za-z0-9_]+", q)]
    conn = get_conn()
    try:
        if tokens:
            try:
                rows = conn.execute(
                    """
                    SELECT checkpoints.id, checkpoints.note, checkpoints.created_at
                    FROM checkpoints
                    JOIN checkpoints_fts ON checkpoints_fts.rowid = checkpoints.id
                    WHERE checkpoints_fts MATCH ?
                    ORDER BY checkpoints.id DESC
                    LIMIT 50
                    """,
                    (" AND ".join(tokens),),
                ).fetchall()
                return {"items": [dict(row) for row in rows], "mode": "fts5"}
            except sqlite3.OperationalError:
                pass

        rows = conn.execute(
            """
            SELECT id, note, created_at
            FROM checkpoints
            WHERE note LIKE ?
            ORDER BY id DESC
            LIMIT 50
            """,
            (f"%{q}%",),
        ).fetchall()
        return {"items": [dict(row) for row in rows], "mode": "like-fallback"}
    finally:
        conn.close()
PY_EOF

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

log "Warm-up POST (first request after rebuild is cold)"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' \
  -d '{"note":"warmup-profile"}' "$CPS" || warn "warmup failed"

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
if proc == 0:
    print("VERDICT: headers missing - backend/main.py may not have been rewritten.")
elif commit > 100:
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
    git commit -m "feat: rewrite backend/main.py with X-Process-Time and per-stage timings" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
