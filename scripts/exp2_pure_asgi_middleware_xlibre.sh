#!/usr/bin/env bash
# Experiment 2: replace @app.middleware("http") (BaseHTTPMiddleware)
# with a pure ASGI middleware class.
#
# Baseline (commit c2b3960, after exp 1 async def):
#   curl TTFB            223.8ms
#   X-Process-Time       220.1ms
#   pre-handler          128.4ms   (X-Process-Time - X-Handler-Ms)
#   X-Handler-Ms          91.7ms
#     X-Commit-Ms         90.5ms
#
# Hypothesis: BaseHTTPMiddleware (anyio task-group per request + response
# buffering) is the pre-handler cost.
#
# New diagnostic: X-Receive-Ms = cumulative time the middleware spent
# inside `await receive()` (waiting for request body chunks). This
# distinguishes "waiting on body arrival" from "app-side processing".
#
# If pre-handler drops below ~50ms -> BaseHTTPMiddleware was the cost.
# If pre-handler stays and X-Receive-Ms is small -> cost is in CORS,
#   route match, or pydantic body parsing. Next: exp 3 (bypass pydantic).
# If pre-handler stays and X-Receive-Ms is large (~120ms) -> body arrival
#   is delayed (unusual over loopback; investigate client/uvicorn).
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
BASELINE_PRE="128.4"

log()  { printf '[INFO]  %s\n' "$*"; }
warn() { printf '[WARN]  %s\n' "$*" >&2; }
err()  { printf '[ERROR] %s\n' "$*" >&2; }

[ -d "$REPO_DIR/.git" ] || { err "no repo at $REPO_DIR"; exit 0; }

log "Rewriting backend/main.py with pure ASGI middleware + receive timing"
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


class TimingAndPNAMiddleware:
    """Pure ASGI middleware: replaces BaseHTTPMiddleware to avoid its
    per-request anyio task-group and response buffering overhead.
    Also records cumulative time spent in `await receive()` (body arrival)
    into X-Receive-Ms for diagnosis."""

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
        "X-Process-Time", "X-Receive-Ms",
    ],
)

# Added AFTER CORS so it wraps CORS (outermost user middleware),
# matching the previous BaseHTTPMiddleware ordering.
app.add_middleware(TimingAndPNAMiddleware)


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
async def create_checkpoint(payload: CheckpointIn, response: Response):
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

log "Warm-up POST"
curl -sS -o /dev/null -m 10 -X POST -H 'Content-Type: application/json' \
  -d '{"note":"warmup-exp2"}' "$CPS" || warn "warmup failed"

log "Measuring POST 5x"
TMP="$(mktemp -d)"
j=1
while [ "$j" -le 5 ]; do
  m="exp2-$(date +%s%N)-$j"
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
            "receive": float(headers.get("x-receive-ms", 0) or 0),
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
receive = med("receive"); conn = med("conn"); exec_ = med("exec"); commit = med("commit")
pre_handler = proc - handler
delta = pre_handler - baseline_pre

print(f"samples={len(rows)} codes={cs}")
print("")
print(f"curl TTFB median          : {ttfb:.1f}ms")
print(f"  X-Process-Time (server) : {proc:.1f}ms")
print(f"    X-Receive-Ms          : {receive:.1f}ms  (waiting for body chunks)")
print(f"    pre-handler           : {pre_handler:.1f}ms  (baseline {baseline_pre:.1f}ms, delta {delta:+.1f}ms)")
print(f"    X-Handler-Ms          : {handler:.1f}ms")
print(f"      X-Conn-Ms           : {conn:.1f}ms")
print(f"      X-Exec-Ms           : {exec_:.1f}ms")
print(f"      X-Commit-Ms         : {commit:.1f}ms")
print("")
if proc == 0:
    print("VERDICT: headers missing - middleware did not run.")
    sys.exit(0)

if delta < -50:
    print(f"VERDICT: pre-handler dropped {abs(delta):.0f}ms. BaseHTTPMiddleware was the cost.")
    print("        Keep pure ASGI middleware. Done.")
elif receive > 50:
    print(f"VERDICT: X-Receive-Ms is {receive:.0f}ms - waiting for request body.")
    print("        Unusual over loopback. Investigate client buffering or uvicorn.")
elif delta < -20:
    print(f"VERDICT: partial win, pre-handler down {abs(delta):.0f}ms.")
    print("        BaseHTTPMiddleware contributed part of the cost.")
    print("        Next: exp 3 - bypass pydantic body parsing.")
else:
    print(f"VERDICT: no meaningful change ({delta:+.0f}ms). BaseHTTPMiddleware was not the cost.")
    print(f"        X-Receive-Ms={receive:.1f}ms is small, so body arrival is not the cost.")
    print("        Remaining pre-handler time is in CORS, route match, or pydantic.")
    print("        Next: exp 3 - bypass pydantic body parsing (parse request.json() manually).")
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
    git commit -m "exp2: pure ASGI middleware replaces BaseHTTPMiddleware; add X-Receive-Ms diagnostic" || warn "commit failed"
  fi
  git push -u origin main || warn "push failed"
)
