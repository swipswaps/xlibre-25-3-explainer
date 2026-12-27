#!/usr/bin/env python3
"""The helper behind the buttons on your local page. A web page cannot start programs; this can, for that page only.

  control.py start       start it if needed, then open the page (same as: xlab.sh control)
  control.py stop        end it. Your programs stay open
  control.py url         print an address for the page that works once, within 2 minutes

What it obeys, and what it refuses:
  - It listens on 127.0.0.1 only, so no other computer can reach it.
  - Every request needs a random key that is made at each start. The page gets it for a code in its address that
    works once. So neither the browser's history nor the list of processes ever holds the key.
  - The request must come from your local page. Other sites are refused, the public copy of this page too.
  - The Host header must be this address. That stops a site that points its own name at 127.0.0.1.
  - It never uses a shell, so a typed command cannot chain others with ; or $( ).
  Whoever has the key can start programs as you. It ends with the helper or with your session.

How the desk is arranged follows the documented ideas of amiwm, a window manager after the Amiga's: several screens
in a stack, each with its own windows; to front, to back, hide, zoom; a menu of tools; and a box to type a command.
No code was taken from it, because its license does not allow modified copies to be passed on.
Ref: https://github.com/sdomi/amiwm (manual: amiwm.1, license: LICENSE.md)
"""
import collections
import hashlib
import hmac
import http.server
import json
import os
import pathlib
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request

import host_probe
import windows

HERE = pathlib.Path(__file__).resolve().parent
XLAB = str(HERE / "xlab.sh")
DIR = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or pathlib.Path.home() / ".cache") / "xlab"
CARD = DIR / "control.json"  # port, key and process id; only you can read it
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
SIZE = re.compile(r"[1-9]\d{2,3}x[1-9]\d{2,3}")
TITLE = " (XLibre 25.3.0)"
# Tools that work without more words, on one program, or on one screen.
PLAIN = {"test": ["test", "next"], "again": ["test", "again"], "editors": ["test", "editors"], "compare": ["compare"],
         "leftovers": ["leftovers"], "stopall": ["stop"]}
PROGRAM = {"test": ["test"], "compare": ["compare"], "menu": ["menu"], "unmenu": ["menu", "--remove"]}
SCREEN = {"copyin": ["copy-in"], "copyout": ["copy-out"], "stop": ["stop"]}


class Refused(Exception):
    pass


def version():
    return hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("control.py", "windows.py", "host_probe.py"))).hexdigest()[:16]


def page():
    return f"http://127.0.0.1:{host_probe.read(HERE.parent / 'data/page.port') or 8080}"


def words_of(text):
    """A typed command, split into words as a shell does, but without any of a shell's powers."""
    try:
        words = shlex.split(str(text)[:2000])
    except ValueError as exc:
        raise Refused(f"this command cannot be read: {exc}") from exc
    if not words:
        raise Refused("no command")
    if not shutil.which(os.path.expanduser(words[0])):
        raise Refused(f"not installed: {words[0]}")
    return [os.path.expanduser(w) if w.startswith("~") else w for w in words]


class Jobs:
    """What the page started: the last 12, with the last line that each one said."""

    def __init__(self):
        self.all, self.lock, self.count = collections.deque(maxlen=12), threading.Lock(), 0

    def start(self, label, argv, size="", stoppable=False, detached=False):
        with self.lock:
            self.count += 1
            job = {"id": self.count, "label": label, "state": "running", "text": "", "since": time.time(), "stoppable": stoppable}
            self.all.appendleft(job)
        env = {**os.environ, **({"XLAB_SIZE": size} if size else {})}
        print(json.dumps({"at": time.strftime("%FT%TZ", time.gmtime()), "job": job["id"], "run": argv}), flush=True)
        try:
            job["process"] = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                              text=True, errors="replace", env=env, start_new_session=True, cwd=str(pathlib.Path.home() if detached else HERE.parent))
        except OSError as exc:
            job.update(state="failed", text=str(exc))
            return job
        threading.Thread(target=self.follow, args=(job, detached), daemon=True).start()
        return job

    def follow(self, job, detached):
        """Pass every line on as it comes. A program on the desktop counts as started when it lives for 3 s."""
        if detached:
            threading.Timer(3, lambda: job["state"] == "running" and job.update(state="done", text="started on your desktop")).start()
        for line in job["process"].stdout:
            print(f"job {job['id']}: {line}", end="", flush=True)
            if line.strip() and not detached:
                job["text"] = re.sub(r"^\[(INFO|SUCCESS|FAILURE)\] ", "", line.strip())[:300]
        code = job["process"].wait()
        if job["state"] == "running":
            ended = "stopped" if job.get("stopping") else "done" if code == 0 else "failed"
            job.update(state=ended, **({"text": f"ended with code {code}"} if detached and code else {}))

    def stop(self, number):
        job = next((j for j in self.all if j["id"] == number and j["state"] == "running" and j["stoppable"]), None)
        if not job:
            raise Refused("that is not running any more")
        job["stopping"] = True
        os.killpg(job["process"].pid, signal.SIGTERM)
        job["process"].wait(timeout=15)
        if (DIR / "test.display").exists():  # what was being tested stays open otherwise
            self.start("close the test window", [XLAB, "stop", "test"])

    def shown(self):
        now = time.time()
        return [{**{k: j[k] for k in ("id", "label", "state", "text", "stoppable")}, "seconds": int(now - j["since"])} for j in list(self.all)]


class Control:
    def __init__(self):
        self.jobs, self.lists, self.listed = Jobs(), None, 0.0

    def menus(self):
        """Programs and settings from your menus, read again after a minute because you may install something."""
        if not self.lists or time.time() - self.listed > 60:
            settings = []
            self.lists = {"programs": host_probe.programs(files=True, settings=settings), "settings": settings}
            self.listed = time.time()
        return self.lists

    def arrange(self, env, *words):
        done = subprocess.run([sys.executable, str(HERE / "windows.py"), *words], env={**os.environ, **env}, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=10)
        if done.returncode:
            raise Refused(done.stdout.strip()[-300:] or "the window could not be reached")
        return done.stdout

    def on(self, name):
        display = host_probe.read(DIR / f"{name}.display") if NAME.fullmatch(name) else ""
        if not display or not host_probe.in_use(display):
            raise Refused(f"screen {name} is not open")
        return {"DISPLAY": ":" + display, "XAUTHORITY": str(DIR / f"{name}.xauth")}

    def frames(self):
        """The frames of the screens on your desktop, front first. Other windows of yours are not reported."""
        if not os.environ.get("DISPLAY"):
            return []
        try:
            rows = json.loads(self.arrange({}, "list"))
        except (Refused, subprocess.TimeoutExpired):
            return []
        return [r for r in rows if r["title"].endswith(TITLE)]

    def screens(self):
        order = [f["title"][:-len(TITLE)] for f in self.frames()]
        names = [p.stem for p in sorted(DIR.glob("*.display")) if NAME.fullmatch(p.stem)]
        out = []
        for name in sorted(names, key=lambda n: order.index(n) if n in order else len(order)):
            try:
                out.append({"name": name, "windows": json.loads(self.arrange(self.on(name), "list"))})
            except (Refused, subprocess.TimeoutExpired):
                continue  # closing right now
        return out

    def state(self):
        def plain(rows):
            return [{"name": r["name"], "command": r["command"]} for r in rows]
        lists = self.menus()
        return {"screens": self.screens(), "programs": plain(lists["programs"]), "settings": plain(lists["settings"]), "jobs": self.jobs.shown()}

    def do(self, want):
        act, size = str(want.get("do", "")), str(want.get("size", ""))
        if size and not SIZE.fullmatch(size):
            raise Refused("a size looks like 1100x700")
        if act == "run":
            return self.run(str(want.get("command", "")), str(want.get("where", "")), size)
        if act == "setting":
            row = next((s for s in self.menus()["settings"] if s["command"] == want.get("command")), None)
            if not row:
                raise Refused("not one of your settings")
            return self.jobs.start(row["name"], self.launch(row), detached=True)
        if act == "tool":
            return self.tool(str(want.get("tool", "")), want, size)
        if act == "stopjob":
            return self.jobs.stop(want.get("id"))
        if act == "window" and want.get("action") in windows.ACTIONS:
            return self.arrange(self.on(str(want.get("screen", ""))), want["action"], str(want.get("id", "")))
        if act == "screen" and want.get("action") in ("front", "back", "next"):
            return self.screen(want["action"], str(want.get("screen", "")))
        raise Refused("unknown request")

    def launch(self, row):
        """Start a menu entry on your desktop, the way the menu does."""
        return ["gio", "launch", row["file"]] if shutil.which("gio") else shlex.split(row["command"])

    def run(self, command, where, size):
        words = words_of(command)
        label = os.path.basename(words[0])
        if where == "desktop":
            row = next((p for p in self.menus()["programs"] if p["command"] == command), None)
            return self.jobs.start(f"{label} on your desktop", self.launch(row) if row else words, detached=True)
        if where == "terminal":
            return self.jobs.start(f"{label} in a terminal", [XLAB, "sixel", *words])
        if not NAME.fullmatch(where):
            raise Refused("a screen's name has lower-case letters, digits or dashes")
        return self.jobs.start(f"{label} on {where}", [XLAB, "run", where, *words], size)

    def tool(self, tool, want, size):
        command, screen = str(want.get("command", "")), str(want.get("screen", ""))
        if command and tool in PROGRAM:
            words_of(command)
            # "menu" takes the entry's own command; the others take one word for each program.
            return self.jobs.start(f"{tool} {command}", [XLAB, *PROGRAM[tool], command], size, tool in ("test", "compare"))
        if screen and tool in SCREEN:
            self.on(screen)
            return self.jobs.start(f"{tool} {screen}", [XLAB, *SCREEN[tool], screen])
        if tool in PLAIN:
            return self.jobs.start(tool, [XLAB, *PLAIN[tool]], size, tool in ("test", "again", "editors", "compare"))
        raise Refused("unknown tool, or nothing chosen for it")

    def screen(self, action, name):
        frames = self.frames()
        if action == "next":  # the front screen goes behind all others
            if len(frames) < 2:
                raise Refused("only one screen is open")
            return self.arrange({}, "back", frames[0]["id"]), self.arrange({}, "front", frames[1]["id"])
        frame = next((f for f in frames if f["title"] == name + TITLE), None)
        if not frame:
            raise Refused(f"screen {name} is not on your desktop")
        return self.arrange({}, action, frame["id"])


def handler(control, key, port, origins):
    codes = {}  # one-time code: when it ends

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 20

        def reply(self, code, body=None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            if self.headers.get("Origin") in origins:
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
                self.send_header("Vary", "Origin")
            for name, value in (("Content-Type", "application/json"), ("Cache-Control", "no-store"), ("Content-Length", str(len(data)))):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def allowed(self, need_key=True):
            given = (self.headers.get("Authorization") or "").encode()
            why = ("wrong address" if self.headers.get("Host") != f"127.0.0.1:{port}" else
                   "only your local page may do this" if self.headers.get("Origin") not in origins else
                   "wrong key" if need_key and not hmac.compare_digest(given, b"Bearer " + key.encode()) else "")
            if why:
                self.close_connection = True  # what the body holds has not been read
                self.reply(403, {"error": why})
            return not why

        def do_OPTIONS(self):
            self.reply(204 if self.headers.get("Origin") in origins else 403)

        def do_GET(self):
            if self.allowed():
                self.reply(200, control.state()) if self.path == "/state" else self.reply(404, {"error": "not here"})

        def do_POST(self):
            if not self.allowed(need_key=self.path != "/key"):
                return
            size = self.headers.get("Content-Length", "")
            if self.path not in ("/do", "/key", "/code") or not size.isdigit() or int(size) > 10000:
                self.close_connection = True
                self.reply(400, {"error": "not a request that I know"})
                return
            try:
                want = json.loads(self.rfile.read(int(size)))
                if not isinstance(want, dict):
                    raise Refused("not a request that I know")
                if self.path == "/code":
                    code = secrets.token_urlsafe(24)
                    codes[code] = time.monotonic() + 120
                    self.reply(200, {"code": code})
                    return
                if self.path == "/key":
                    if codes.pop(str(want.get("code")), 0) < time.monotonic():
                        raise Refused("This address was used before, or is older than 2 minutes")
                    self.reply(200, {"key": key})
                    return
                control.do(want)
            except (Refused, ValueError, OSError, subprocess.TimeoutExpired) as exc:
                self.reply(400, {"error": str(exc)})
                return
            self.reply(200, {"ok": True})

        def log_message(self, *args):  # the page asks every few seconds; what it starts is logged in Jobs
            pass
    return Handler


def serve():
    key = secrets.token_urlsafe(32)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), None)
    server.daemon_threads = True
    port, here = server.server_address[1], page()
    server.RequestHandlerClass = handler(Control(), key, port, {here, here.replace("127.0.0.1", "localhost")})
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(CARD, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"port": port, "key": key, "pid": os.getpid(), "version": version(), "page": here}, f)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    try:
        server.serve_forever()
    finally:
        CARD.unlink(missing_ok=True)


def card():
    """The running helper, or nothing. The process must really be this program: numbers are used again."""
    try:
        info = json.loads(CARD.read_text())
        line = pathlib.Path(f"/proc/{info['pid']}/cmdline").read_bytes().split(b"\0")
    except (OSError, ValueError, KeyError):
        return None
    return info if any(w.endswith(b"control.py") for w in line) and b"serve" in line else None


def stop():
    info = card()
    if not info:
        return False
    os.kill(info["pid"], signal.SIGTERM)
    for _ in range(50):
        if not card():
            return True
        time.sleep(0.1)
    raise SystemExit("the helper did not end")


def start():
    try:
        with urllib.request.urlopen(page(), timeout=5) as res:
            res.read(1)
    except OSError as exc:
        raise SystemExit(f"your local page does not answer at {page()}: {exc}. Start it with: docker compose up -d") from exc
    info = card()
    if info and (info["version"], info["page"]) != (version(), page()):
        stop()
        info = None
    if not info:
        DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(DIR / "control.log", "w") as log:
            subprocess.Popen([sys.executable, str(HERE / "control.py"), "serve"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        for _ in range(50):
            info = card()
            if info:
                break
            time.sleep(0.1)
        else:
            raise SystemExit("the helper did not start: " + host_probe.read(DIR / "control.log")[-500:])
    opener = shutil.which("xdg-open")
    if opener and os.environ.get("DISPLAY"):
        subprocess.Popen([opener, address(info)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        print(f"opened {info['page']}/ in your browser. Its buttons work now. If no page opened: scripts/xlab.sh control url")
    else:
        print("no desktop here. The page's address: scripts/xlab.sh control url")


def address(info):
    """The page's address with a new one-time code."""
    ask = urllib.request.Request(f"http://127.0.0.1:{info['port']}/code", data=b"{}", headers={"Origin": info["page"], "Authorization": "Bearer " + info["key"]})
    with urllib.request.urlopen(ask, timeout=10) as res:
        return f"{info['page']}/#control={info['port']}.{json.loads(res.read())['code']}"


if __name__ == "__main__":
    todo = sys.argv[1] if len(sys.argv) == 2 else "start" if len(sys.argv) == 1 else ""
    if todo == "serve":
        serve()
    elif todo == "start":
        start()
    elif todo == "stop":
        print("the helper has ended; your programs stay open" if stop() else "the helper was not running")
    elif todo == "url" and card():
        print(address(card()))
    else:
        raise SystemExit("the helper is not running: scripts/xlab.sh control" if todo == "url" else __doc__)
# END control.py
