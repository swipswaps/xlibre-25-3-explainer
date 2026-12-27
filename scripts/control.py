#!/usr/bin/env python3
"""The helper behind the buttons on your local page. A web page cannot start programs; this can, for that page only.

  control.py start       start it if needed, then open the page (same as: xlab.sh control)
  control.py stop        end it. Your programs stay open
  control.py menu        put an entry for this desk in your desktop's menu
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
From the same manual come hotkeys for the items of the tool menu, and icons for what is hidden.
Ref: https://github.com/sdomi/amiwm (manual: amiwm.1, license: LICENSE.md)
"""
import base64
import collections
import configparser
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
import urllib.parse
import urllib.request

import host_probe
import menu_entry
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
         "leftovers": ["leftovers"], "stopall": ["stop"], "deskmenu": ["control", "menu"]}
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


def data_dirs():
    return [pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")] + \
        [pathlib.Path(d) for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]


def icon(entry, themes):
    """The picture of a menu entry as a data: address, or an empty text. 48 dots are enough for a button.
    Ref: https://specifications.freedesktop.org/icon-theme-spec/latest/"""
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        ini.read_string(pathlib.Path(entry).read_text(errors="replace"))
        name = ini["Desktop Entry"].get("Icon", "")
    except (OSError, KeyError, configparser.Error):
        return ""
    if not name:
        return ""
    name = re.sub(r"\.(png|svg|xpm)$", "", name) if "/" not in name else name
    places = [pathlib.Path(name)] if name.startswith("/") else [
        t / part / f"{name}.{kind}" for t in themes for size in ("48x48", "64x64", "scalable", "128x128", "256x256", "32x32", "48", "64")
        for part in ((f"{size}/apps", f"{size}/categories", f"apps/{size}") if t.name != "pixmaps" else (".",)) for kind in ("png", "svg")]
    for place in places:
        kind = {".png": "png", ".svg": "svg+xml"}.get(place.suffix)
        try:
            if kind and place.stat().st_size < 60000:
                return f"data:image/{kind};base64," + base64.b64encode(place.read_bytes()).decode()
        except OSError:
            continue
    return ""


class News:
    """A number that grows with every change, so that the page can wait for the next one instead of asking again."""

    def __init__(self):
        self.lock, self.boot, self.count = threading.Condition(), secrets.token_hex(4), 0

    def now(self):
        return f"{self.boot}.{self.count}"

    def tell(self):
        with self.lock:
            self.count += 1
            self.lock.notify_all()

    def wait(self, since, seconds):
        with self.lock:
            self.lock.wait_for(lambda: since != self.now(), seconds)


class Eyes:
    """One watcher (windows.py watch) for your desktop, named "", and one for each screen. They sleep until something changes."""

    def __init__(self, news):
        self.news, self.rows, self.busy = news, {}, set()
        threading.Thread(target=self.look, daemon=True).start()

    def look(self):
        menus = None
        while True:
            names = {p.stem for p in DIR.glob("*.display") if NAME.fullmatch(p.stem)} | ({""} if os.environ.get("DISPLAY") else set())
            for name in names - self.busy:
                env = {} if name == "" else screen_env(name)
                if env is None:
                    continue
                # From this thread, which lives as long as the helper: the watchers end with it.
                proc = subprocess.Popen([sys.executable, str(HERE / "windows.py"), "watch", *([] if name else [TITLE])], env={**os.environ, **env},
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                self.busy.add(name)
                threading.Thread(target=self.follow, args=(name, proc), daemon=True).start()
            now = menu_stamp()
            if now != menus:
                menus = now
                self.news.tell()
            time.sleep(0.5)

    def follow(self, name, proc):
        for line in proc.stdout:
            self.rows[name] = json.loads(line)
            self.news.tell()
        proc.wait()
        self.rows.pop(name, None)
        self.news.tell()
        time.sleep(1)  # the screen's files go away a moment later
        self.busy.discard(name)


def menu_stamp():
    """Changes when a program is installed or removed."""
    out = []
    for d in data_dirs():
        try:
            out.append((d / "applications").stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return hashlib.sha256(repr(out).encode()).hexdigest()[:12]


def screen_env(name):
    display = host_probe.read(DIR / f"{name}.display") if NAME.fullmatch(name) else ""
    return {"DISPLAY": ":" + display, "XAUTHORITY": str(DIR / f"{name}.xauth")} if display and host_probe.in_use(display) else None


class Jobs:
    """What the page started: the last 12, with the last line that each one said."""

    def __init__(self, news):
        self.news = news
        self.all, self.lock, self.count = collections.deque(maxlen=12), threading.Lock(), 0

    def start(self, label, argv, size="", stoppable=False, detached=False):
        with self.lock:
            self.count += 1
            job = {"id": self.count, "label": label, "state": "running", "text": "", "stoppable": stoppable}
            self.all.appendleft(job)
        env = {**os.environ, **({"XLAB_SIZE": size} if size else {})}
        print(json.dumps({"at": time.strftime("%FT%TZ", time.gmtime()), "job": job["id"], "run": argv}), flush=True)
        try:
            job["process"] = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                              text=True, errors="replace", env=env, start_new_session=True, cwd=str(pathlib.Path.home() if detached else HERE.parent))
        except OSError as exc:
            job.update(state="failed", text=str(exc))
            self.news.tell()
            return job
        self.news.tell()
        threading.Thread(target=self.follow, args=(job, detached), daemon=True).start()
        return job

    def follow(self, job, detached):
        """Pass every line on as it comes. A program on the desktop counts as started when it lives for 3 s."""
        def alive():
            if job["state"] == "running":
                job.update(state="done", text="started on your desktop")
                self.news.tell()
        if detached:
            threading.Timer(3, alive).start()
        for line in job["process"].stdout:
            print(f"job {job['id']}: {line}", end="", flush=True)
            if line.strip() and not detached:
                job["text"] = re.sub(r"^\[(INFO|SUCCESS|FAILURE)\] ", "", line.strip())[:300]
                self.news.tell()
        code = job["process"].wait()
        if job["state"] == "running":
            ended = "stopped" if job.get("stopping") else "done" if code == 0 else "failed"
            job.update(state=ended, **({"text": f"ended with code {code}"} if detached and code else {}))
            self.news.tell()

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
        return [{k: j[k] for k in ("id", "label", "state", "text", "stoppable")} for j in list(self.all)]


class Control:
    def __init__(self):
        self.news = News()
        self.jobs, self.eyes = Jobs(self.news), Eyes(self.news)
        self.lists, self.listed, self.reading = None, "", threading.Lock()

    def menus(self):
        """Programs and settings from your menus with their pictures, read again when you install or remove something."""
        with self.reading:
            now = menu_stamp()
            if self.listed != now:
                settings = []
                lists = {"programs": host_probe.programs(files=True, settings=settings), "settings": settings}
                folders = [d / "icons" for d in data_dirs()]
                themes = [f / "hicolor" for f in folders] + [d / "pixmaps" for d in data_dirs()]
                themes += [t for f in folders if f.is_dir() for t in sorted(f.iterdir()) if t.name not in ("hicolor", "default") and t.is_dir()]
                for row in lists["programs"] + settings:
                    row["icon"] = icon(row["file"], themes)
                self.lists, self.listed = lists, now
            return self.lists

    def arrange(self, env, *words):
        done = subprocess.run([sys.executable, str(HERE / "windows.py"), *words], env={**os.environ, **env}, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=10)
        if done.returncode:
            raise Refused(done.stdout.strip()[-300:] or "the window could not be reached")
        return done.stdout

    def on(self, name):
        env = screen_env(name)
        if not env:
            raise Refused(f"screen {name} is not open")
        return env

    def frames(self):
        """The frames of the screens on your desktop, front first. Other windows of yours are not reported."""
        return self.eyes.rows.get("", [])

    def screens(self):
        order = [f["title"][:-len(TITLE)] for f in self.frames()]
        rows = dict(self.eyes.rows)
        return [{"name": n, "windows": rows[n]} for n in sorted(rows, key=lambda n: (order.index(n) if n in order else len(order), n)) if n]

    def state(self, since=""):
        """What is open and running. With the number of the last answer, wait up to 25 s until something is different."""
        if since:
            self.news.wait(since, 25)
        now = self.news.now()  # read first: a change during the next line is then sent again, not lost
        return {"now": now, "menus": menu_stamp(), "screens": self.screens(), "jobs": self.jobs.shown()}

    def items(self):
        return {kind: [{k: r[k] for k in ("name", "command", "icon")} for r in rows] for kind, rows in self.menus().items()}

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
        if act == "open":
            file = os.path.expanduser(str(want.get("file", "")))
            if not os.path.isabs(file) or not os.path.exists(file):
                raise Refused(f"no such file: {file}")
            return self.jobs.start(f"open {os.path.basename(file)}", [XLAB, "open", file], size)
        if act == "go":  # to a window: its screen comes to the front as well
            self.arrange(self.on(str(want.get("screen", ""))), "front", str(want.get("id", "")))
            return self.screen("front", str(want.get("screen", "")))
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
        timeout = 60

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
            if not self.allowed():
                return
            path, _, query = self.path.partition("?")
            if path == "/state":
                self.reply(200, control.state(urllib.parse.parse_qs(query).get("since", [""])[0]))
            elif path == "/menus":
                self.reply(200, control.items())
            else:
                self.reply(404, {"error": "not here"})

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


def fail(text):
    """Started from the menu there is no terminal to read this in."""
    if not sys.stderr.isatty() and shutil.which("notify-send"):
        subprocess.run(["notify-send", "XLibre control desk", text], stdin=subprocess.DEVNULL, check=False)
    raise SystemExit(text)


def menu():
    """The entry can be taken out again with: xlab.sh menu --remove control desk"""
    file = data_dirs()[0] / "applications/xlab-control-desk.desktop"
    body = "\n".join(["[Desktop Entry]", "Type=Application", "Name=XLibre control desk", "Comment=Start and arrange programs on XLibre 25.3.0",
                      "Icon=preferences-system-windows", "Categories=Utility;", "Terminal=false", f"Exec={menu_entry.quote(XLAB)} control"]) + "\n"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(body)
    if file.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(file))
    print("added to your menu: XLibre control desk")


def start():
    try:
        with urllib.request.urlopen(page(), timeout=5) as res:
            res.read(1)
    except OSError as exc:
        fail(f"your local page does not answer at {page()}: {exc}. Start it with: docker compose up -d")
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
            fail("the helper did not start: " + host_probe.read(DIR / "control.log")[-500:])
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
    elif todo == "menu":
        menu()
    elif todo == "url" and card():
        print(address(card()))
    else:
        raise SystemExit("the helper is not running: scripts/xlab.sh control" if todo == "url" else __doc__)
# END control.py
