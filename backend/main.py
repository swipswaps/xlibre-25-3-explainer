import os
import glob
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from datetime import datetime, timezone

from fastapi import FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field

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

# A website can point its own name at 127.0.0.1, and the browser then takes this backend for a part of that site. The name
# still stands in the Host header, so only the names of this computer get an answer. Added last, so it is asked first.
# Ref: https://www.starlette.io/middleware/#trustedhostmiddleware
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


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
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS checkpoints_ad
            AFTER DELETE ON checkpoints
            BEGIN
                INSERT INTO checkpoints_fts(checkpoints_fts, rowid, note)
                VALUES ('delete', old.id, old.note);
            END;
        """)
        conn.commit()
    finally:
        conn.close()


init_db()


class CheckpointIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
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



@app.get("/api/xlibre/status")
def xlibre_status():
    result = {
        "x_server_detected": False,
        "vendor": "unknown",
        "pids": [],
        "exe_paths": {},
        "cmdlines": {},
        "version_string": None,
        "socket_present": False,
        "log_present": False,
        "log_path": None,
        "detection_source": None,
    }

    try:
        if Path("/tmp/.X11-unix/X0").exists():
            result["socket_present"] = True
    except Exception:
        pass

    # 1) Authoritative host X server log (mounted read-only at /var/log)
    log_vendor = None
    log_line = None
    candidates = sorted(glob.glob("/var/log/Xorg.*.log"))
    if "/var/log/Xorg.0.log" not in candidates:
        candidates.append("/var/log/Xorg.0.log")

    for lp in candidates:
        try:
            txt = Path(lp).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "XLibre X Server" in txt or "X.Org X Server" in txt:
            result["log_present"] = True
            result["log_path"] = lp
            for line in txt.splitlines():
                if "XLibre X Server" in line:
                    m = re.search(r"XLibre X Server\s+[0-9][0-9A-Za-z.\-]*", line)
                    log_vendor = "xlibre"
                    log_line = m.group(0) if m else line.strip()
                    break
                if "X.Org X Server" in line:
                    m = re.search(r"X\.Org X Server\s+[0-9][0-9A-Za-z.\-]*", line)
                    log_vendor = "xorg"
                    log_line = m.group(0) if m else line.strip()
                    break
            break

    if log_vendor:
        result["vendor"] = log_vendor
        result["version_string"] = log_line
        result["detection_source"] = "xorg_log"

    # 2) /proc scan (pid: host required)
    proc_root = Path("/proc")
    try:
        entries = list(proc_root.iterdir())
    except Exception:
        entries = []

    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="ignore").strip()
        except Exception:
            continue
        if os.path.basename(cmdline.split(" ", 1)[0]) in ("X", "Xorg", "Xorg.bin", "XLibre", "Xlibre"):
            pid = int(entry.name)
            result["pids"].append(pid)
            result["cmdlines"][str(pid)] = cmdline[:200]
            exe = None
            try:
                exe = os.readlink(entry / "exe")
                result["exe_paths"][str(pid)] = exe
            except Exception:
                pass
            if result["vendor"] == "unknown":
                cmd_lower = cmdline.lower()
                exe_lower = (exe or "").lower()
                if "xlibre" in cmd_lower or "xlibre" in exe_lower:
                    result["vendor"] = "xlibre"
                    result["detection_source"] = "proc"
                elif "xorg" in cmd_lower or "xorg" in exe_lower or "x.org" in cmd_lower:
                    result["vendor"] = "xorg"
                    result["detection_source"] = "proc"

    if result["pids"]:
        result["x_server_detected"] = True
    elif result["log_present"] and result["socket_present"]:
        result["x_server_detected"] = True

    # 3) last-resort version probe (inside container usually unavailable)
    if result["vendor"] == "unknown":
        for candidate in ("X", "Xorg", "Xlibre"):
            try:
                out = subprocess.check_output(
                    [candidate, "-version"], stderr=subprocess.STDOUT, timeout=2
                ).decode("utf-8", errors="ignore")
                if "XLibre X Server" in out or "X.Org X Server" in out:
                    result["version_string"] = out.strip().splitlines()[0]
                    result["vendor"] = "xlibre" if "XLibre" in out else "xorg"
                    result["detection_source"] = "subprocess"
                    break
            except Exception:
                continue

    return result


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


# --- added by scripts/upgrade_labs.sh; imports are local so they cannot clash with those above
import json as _json
from pathlib import Path as _Path

from fastapi import HTTPException as _HTTPException


@app.delete("/api/checkpoints/{note_id}")
def delete_checkpoint(note_id: int):
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM checkpoints WHERE id = ?", (note_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise _HTTPException(status_code=404, detail="no such checkpoint")
        return {"deleted": note_id}
    finally:
        conn.close()


@app.get("/api/host/probe")
def host_probe():
    """Written on the host by scripts/host_probe.py; the container needs no device access."""
    try:
        return _json.loads(_Path(DB_PATH).with_name("host_probe.json").read_text())
    except (OSError, ValueError):
        return {"probed_at": None}
