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
