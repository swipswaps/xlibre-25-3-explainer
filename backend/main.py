import os
import re
import sqlite3
from datetime import datetime, timezone
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB_PATH = os.environ.get("SQLITE_DB_PATH", "/data/xlibre_explainer.db")
VEC_AVAILABLE = False

app = FastAPI(title="XLibre 25.3 Explainer API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://swipswaps.github.io",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8080",
        "http://localhost:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def pna_middleware(request, call_next):
    resp = await call_next(request)
    resp.headers["Access-Control-Allow-Private-Network"] = "true"
    return resp

def conn_db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL;")
    c.execute("PRAGMA synchronous=NORMAL;")
    c.execute("PRAGMA busy_timeout=5000;")
    return c

def init_db():
    global VEC_AVAILABLE
    c = conn_db()
    try:
        try:
            import sqlite_vec
            c.enable_load_extension(True)
            sqlite_vec.load(c)
            c.enable_load_extension(False)
            VEC_AVAILABLE = True
        except Exception:
            VEC_AVAILABLE = False
        c.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints (id INTEGER PRIMARY KEY AUTOINCREMENT, note TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        c.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS checkpoints_fts USING fts5(note, content='checkpoints', content_rowid='id')"
        )
        c.execute(
            "CREATE TRIGGER IF NOT EXISTS checkpoints_ai AFTER INSERT ON checkpoints BEGIN INSERT INTO checkpoints_fts(rowid, note) VALUES (new.id, new.note); END;"
        )
        c.commit()
    finally:
        c.close()

init_db()

class CheckpointIn(BaseModel):
    note: str

@app.get("/api/health")
def health():
    return {"status": "ok", "wal": True, "vec_available": VEC_AVAILABLE}

@app.get("/api/checkpoints")
def list_checkpoints(limit: int = Query(default=100, ge=1, le=500)):
    c = conn_db()
    try:
        rows = c.execute("SELECT id, note, created_at FROM checkpoints ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return {"items": [dict(r) for r in rows]}
    finally:
        c.close()

@app.post("/api/checkpoints")
def add_checkpoint(payload: CheckpointIn):
    text = payload.note.strip()
    ts = datetime.now(timezone.utc).isoformat()
    c = conn_db()
    try:
        cur = c.execute("INSERT INTO checkpoints (note, created_at) VALUES (?, ?)", (text, ts))
        c.commit()
        return {"id": cur.lastrowid, "note": text, "created_at": ts}
    finally:
        c.close()

@app.get("/api/search")
def search_checkpoints(q: str = Query(min_length=1)):
    tokens = [f'"{t}"' for t in re.findall(r"[A-Za-z0-9_]+", q)]
    c = conn_db()
    try:
        if tokens:
            try:
                rows = c.execute(
                    "SELECT checkpoints.id, checkpoints.note, checkpoints.created_at FROM checkpoints JOIN checkpoints_fts ON checkpoints_fts.rowid = checkpoints.id WHERE checkpoints_fts MATCH ? ORDER BY checkpoints.id DESC LIMIT 50",
                    (" AND ".join(tokens),),
                ).fetchall()
                return {"items": [dict(r) for r in rows], "mode": "fts5"}
            except sqlite3.OperationalError:
                pass
        rows = c.execute(
            "SELECT id, note, created_at FROM checkpoints WHERE note LIKE ? ORDER BY id DESC LIMIT 50",
            (f"%{q}%",),
        ).fetchall()
        return {"items": [dict(r) for r in rows], "mode": "like-fallback"}
    finally:
        c.close()
