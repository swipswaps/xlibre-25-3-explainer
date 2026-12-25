#!/usr/bin/env bash
# Experiment 4: is conn.close() the 254ms pre-handler cost?
#
# Baseline (commit be8b05f, exp3):
#   /api/echo            pre=0.2ms  -> framework floor ~0ms
#   /api/echo_pydantic   pre=0.3ms  -> pydantic cost +0.1ms
#   /api/checkpoints     pre=254.6ms, handler=259.0ms, commit=256.9ms
#
# The only thing checkpoints has that echo_pydantic does not, and that
# runs outside the t0..t4 handler timer, is conn.close() in finally.
# SQLite in WAL mode checkpoints on last-connection close, which fsyncs.
#
# Test:
#   /api/checkpoints        - existing per-request code, but now X-Handler-Ms
#                             includes close, and X-Close-Ms reports it.
#   /api/checkpoints_cached - module-level connection reused across requests,
#                             no per-request close.
#
# If X-Close-Ms ≈ 254ms and /api/checkpoints_cached TTFB ≈ 260ms:
#   close was the 254ms; caching halves total latency.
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
CPSC="http://127.0.0.1:8000/api/checkpoints_cached"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

[ -d "$REPO_DIR/.git" ] || { err "no repo at $REPO_DIR"; exit 0; }

log "Rewriting backend/main.py with close timing + cached-connection endpoint"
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
_CONN = None


class TimingAndPNAMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        t_start = time.perf_counter()
        receive_total = 0.0

        async def timed_receive():
            nonlocal receive_total
            t = time.perf_counter()
            msg = await receive()
            receive_total += time.perf_counter() - t
            return msg

        async def timed_send(message):
            if message["type"] == "http.response.start":
                elapsed_ms = (time.perf_counter() - t_start) * 1000
                headers = list(message.get("headers", []))
                headers.append((b"x-process-time", f"{elapsed_ms:.1f}".encode()))
                headers.append((b"x-receive-ms", f"{receive_total * 1000:.1f}".encode()))
                headers.append((b"access-control-allow-private-network", b"true"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, timed_receive, timed_send)


app = FastAPI(title="XLibre 25.3 Explainer Backend", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://swipswaps.github.io"],
    allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Conn-Ms", "X-Exec-Ms", "X-Commit-Ms", "X-Handler-Ms",
        "X-Process-Time", "X-Receive-Ms", "X-Close-Ms",
    ],
)

app.add_middleware(TimingAndPNAMiddleware)


def _open_conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def get_conn():
    return _open_conn()


def get_cached_conn():
    global _CONN
    if _CONN is None:
        _CONN = _open_conn()
    return _CONN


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
        conn.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS checkpoints_fts
            USING fts5(note, content='checkpoints', content_rowid='id')
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS checkpoints_ai
            AFTER INSERT ON checkpoints
            BEGIN
                INSERT INTO checkpoints_fts(rowid, note)
                VALUES (new.id, new.note);
            END;
        """)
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
async def create_checkpoint(payload: CheckpointIn, response: Response):
    t0 = time.perf_counter()
    note = payload.note.strip()
    created_at = datetime.now(timezone.utc).isoformat()
    t1 = time.perf_counter()
    conn = get_conn()
    t2 = time.perf_counter()
    t3 = t4 = t2
    result = None
    tc0 = tc1 = t2
    try:
        cur = conn.execute(
            "INSERT INTO checkpoints (note, created_at) VALUES (?, ?)",
            (note, created_at),
        )
        t3 = time.perf_counter()
        conn.commit()
        t4 = time.perf_counter()
        result = {"id": cur.lastrowid, "note": note, "created_at": created_at}
    finally:
        tc0 = time.perf_counter()
        conn.close()
        tc1 = time.perf_counter()
    t5 = time.perf_counter()
    response.headers["X-Conn-Ms"] = f"{(t2 - t1) * 1000:.1f}"
    response.headers["X-Exec-Ms"] = f"{(t3 - t2) * 1000:.1f}"
    response.headers["X-Commit-Ms"] = f"{(t4 - t3) * 1000:.1f}"
    response.headers["X-Close-Ms"] = f"{(tc1 - tc0) * 1000:.1f}"
    response.headers["X-Handler-Ms"] = f"{(t5 - t0) * 1000:.1f}"
    return result


@app.post("/api/checkpoints_cached")
async def create_checkpoint_cached(payload: CheckpointIn, response: Response):
    t0 = time.perf_counter()
    note = payload.note.strip()
    created_at = datetime.now(timezone.utc).isoformat()
    t1 = time.perf_counter()
    conn = get_cached_conn()
    t2 = time.perf_counter()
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


@app.get("/api/search")
def search_checkpoints(q: str = Query(min_length=1)):
    tokens = [f'"{token}"' for token in re.findall(r"[A-Za-z0-9_]+", q)]
    conn = get_conn()
    try:
        if tokens:
            try:
                rows = conn.execute("""
                    SELECT checkpoints.id, checkpoints.note, checkpoints.created_at
                    FROM checkpoints
                    JOIN checkpoints_fts ON checkpoints_fts.rowid = checkpoints.id
                    WHERE checkpoints_fts MATCH ?
                    ORDER BY checkpoints.id DESC
                    LIMIT 50
                """, (" AND ".join(tokens),)).fetchall()
                return {"items": [dict(row) for row in rows], "mode": "fts5"}
            except sqlite3.OperationalError:
                pass
        rows = conn.execute("""
            SELECT id, note, created_at FROM checkpoints
            WHERE note LIKE ? ORDER BY id DESC LIMIT 50
        """, (f"%{q}%",)).fetchall()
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

log "Warm-up both endpoints"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' \
  -d '{"note":"warmup-exp4-per"}' "$CPS" || warn "warmup per-request failed"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' \
  -d '{"note":"warmup-exp4-cached"}' "$CPSC" || warn "warmup cached failed"

TMP="$(mktemp -d)"
measure() {
  local name="$1"; local url="$2"
  local j=1
  : > "$TMP/${name}_timings.txt"
  while [ "$j" -le 5 ]; do
    local m="exp4-${name}-$(date +%s%N)-$j"
    curl -sS -o /dev/null -D "$TMP/${name}_hdr_$j.txt" -w '%{time_starttransfer} %{http_code}\n' \
      -X POST -H 'Content-Type: application/json' \
      -d "{\"note\":\"$m\"}" "$url" >> "$TMP/${name}_timings.txt" 2>&1 \
      || printf '0 000\n' >> "$TMP/${name}_timings.txt"
    j=$((j + 1))
  done
}

log "Measuring /api/checkpoints (per-request conn) 5x"
measure per "$CPS"
log "Measuring /api/checkpoints_cached (cached conn) 5x"
measure cached "$CPSC"

log "Breakdown"
python3 - "$TMP" <<'PY_STATS'
import sys, os

tmp = sys.argv[1]

def load(name):
    rows = []
    tp = os.path.join(tmp, f"{name}_timings.txt")
    if not os.path.exists(tp): return rows
    with open(tp, encoding="utf-8") as fh:
        for i, line in enumerate(fh, 1):
            p = line.strip().split()
            if len(p) < 2: continue
            try:
                ttfb = float(p[0]) * 1000
                code = p[1]
            except ValueError:
                continue
            h = {}
            hp = os.path.join(tmp, f"{name}_hdr_{i}.txt")
            try:
                with open(hp, encoding="utf-8") as hf:
                    for hl in hf:
                        if ":" in hl:
                            k, v = hl.split(":", 1)
                            h[k.strip().lower()] = v.strip()
            except Exception:
                pass
            rows.append({
                "ttfb": ttfb, "code": code,
                "proc": float(h.get("x-process-time", 0) or 0),
                "handler": float(h.get("x-handler-ms", 0) or 0),
                "conn": float(h.get("x-conn-ms", 0) or 0),
                "exec": float(h.get("x-exec-ms", 0) or 0),
                "commit": float(h.get("x-commit-ms", 0) or 0),
                "close": float(h.get("x-close-ms", 0) or 0),
            })
    return rows

def med(rows, key):
    if not rows: return 0.0
    v = sorted(r[key] for r in rows); n = len(v)
    return v[n//2] if n % 2 else (v[n//2-1] + v[n//2]) / 2

def codes(rows):
    c = {}
    for r in rows: c[r["code"]] = c.get(r["code"], 0) + 1
    return ",".join(f"{k}x{v}" for k, v in sorted(c.items()))

per = load("per")
cached = load("cached")

if not per or not cached:
    print("no samples in one or more endpoints"); sys.exit(0)

p_ttfb = med(per, "ttfb"); p_proc = med(per, "proc"); p_handler = med(per, "handler")
p_commit = med(per, "commit"); p_close = med(per, "close"); p_conn = med(per, "conn"); p_exec = med(per, "exec")
c_ttfb = med(cached, "ttfb"); c_proc = med(cached, "proc"); c_handler = med(cached, "handler")
c_commit = med(cached, "commit"); c_conn = med(cached, "conn"); c_exec = med(cached, "exec")

print(f"/api/checkpoints (per-request conn)  codes={codes(per)}")
print(f"  TTFB={p_ttfb:.1f}ms  proc={p_proc:.1f}ms  handler={p_handler:.1f}ms")
print(f"    X-Conn-Ms={p_conn:.1f}  X-Exec-Ms={p_exec:.1f}  X-Commit-Ms={p_commit:.1f}  X-Close-Ms={p_close:.1f}")
print(f"    pre-handler (proc-handler) = {p_proc - p_handler:.1f}ms")
print(f"/api/checkpoints_cached (cached conn) codes={codes(cached)}")
print(f"  TTFB={c_ttfb:.1f}ms  proc={c_proc:.1f}ms  handler={c_handler:.1f}ms")
print(f"    X-Conn-Ms={c_conn:.1f}  X-Exec-Ms={c_exec:.1f}  X-Commit-Ms={c_commit:.1f}  (no close)")
print(f"    pre-handler (proc-handler) = {c_proc - c_handler:.1f}ms")
print("")
speedup = p_ttfb - c_ttfb
print(f"TTFB delta (per - cached): {speedup:+.1f}ms")
print(f"commit delta (per - cached): {p_commit - c_commit:+.1f}ms")
print("")

if p_close > 100:
    print(f"VERDICT: conn.close() = {p_close:.0f}ms -> WAL last-connection checkpoint.")
    print("        This is the 254ms pre-handler cost from exp 3.")
    print(f"        Cached connection skips per-request close; TTFB drops {speedup:.0f}ms.")
    if c_commit > 100:
        print(f"        Cached commit is still {c_commit:.0f}ms -> commit fsync remains.")
        print("        Next: exp 5 - test synchronous=OFF on cached conn to bound fsync.")
    else:
        print(f"        Cached commit is only {c_commit:.0f}ms -> WAL NORMAL did not fsync per commit.")
        print("        The whole 500ms was per-request close + commit-fsync combo.")
        print("        Recommend: keep cached connection in production.")
elif p_close < 20 and (p_proc - p_handler) > 100:
    print(f"VERDICT: conn.close() is fast ({p_close:.0f}ms), but pre-handler is still {p_proc - p_handler:.0f}ms.")
    print("        The 254ms is NOT close. Investigate serialization or route-specific work.")
elif p_close < 20 and (p_proc - p_handler) < 30:
    print(f"VERDICT: conn.close() is fast ({p_close:.0f}ms) and pre-handler is {p_proc - p_handler:.0f}ms.")
    print("        This suggests exp 3's 254ms pre was measurement noise or transient.")
else:
    print(f"VERDICT: p_close={p_close:.0f}ms, pre={p_proc - p_handler:.0f}ms, cached pre={c_proc - c_handler:.0f}ms.")
    print("        Review numbers above.")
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
    git commit -m "exp4: measure conn.close() cost; add cached-connection endpoint" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
