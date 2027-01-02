#!/usr/bin/env python3
"""The helper behind the buttons on your local page. A web page cannot start programs; this can, for that page only.

  control.py start       start it if needed, then open the page (same as: xlab.sh control)
  control.py stop        end it. Your programs stay open
  control.py renew       after an update: if it runs and is older than the files, start it again. Open pages go on
  control.py nodes NAME=ADDRESS ...    add your other computers, then the same as start
  control.py menu        put an entry for this desk in your desktop's menu
  control.py site        the same as start, but shows your page inside the project's public site
  control.py site speed  the same, after measuring what limits the live picture of each node
  control.py site tasks  the same, after showing the busiest programs of each node
  control.py site cost        the same, after measuring what the task manager costs each node
  control.py site ways        the same, after testing every way to each node; prints no addresses
  control.py site radios      the same, after looking at the network cards of each node, step by step
  control.py site check       the same, after trying whether a window can go from each node to each other one
  control.py site messages    the same, after showing the newest errors and warnings of each node, word for word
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
import collections
import contextlib
import datetime
import hashlib
import hmac
import http.server
import json
import os
import pathlib
import queue
import re
import secrets
import shlex
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import typing
import urllib.parse
import urllib.request

import history
import host_probe
import menu_entry
import menus
import nodes
import packets
import paths
import pulse
import radios
import stalls
import tasks
import units
import windows

HERE = pathlib.Path(__file__).resolve().parent
XLAB = str(HERE / "xlab.sh")
DIR = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or pathlib.Path.home() / ".cache") / "xlab"
CARD = DIR / "control.json"  # port, key and process id; only you can read it
LAST = DIR / "control.last"  # the same from a helper that an update has just replaced, until the new one has read it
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
    return hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("control.py", "nodes.py", "paths.py", "pulse.py", "history.py", *(p + ".py" for p in nodes.PARTS)))).hexdigest()[:16]


class Files:
    """Do the files on the disk still belong to this running helper? Looks at their times, and reads them only when one has changed."""

    def __init__(self):
        self.mine, self.seen, self.old = version(), self.times(), False

    @staticmethod
    def times():
        return sorted((p.name, p.stat().st_mtime_ns) for p in HERE.glob("*.py"))

    def outdated(self):
        try:
            if (now := self.times()) != self.seen:
                self.old, self.seen = version() != self.mine, now
        except OSError:
            pass  # one is being replaced just now
        return self.old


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
        seen = None
        while True:
            names = {p.stem for p in DIR.glob("*.display") if NAME.fullmatch(p.stem)} | ({""} if os.environ.get("DISPLAY") else set())
            for name in names - self.busy:
                env = {} if name == "" else screen_env(name)
                if env is None:
                    continue
                # From this thread, which lives as long as the helper: the watchers end with it.
                proc = subprocess.Popen([sys.executable, str(HERE / "windows.py"), "watch"], env={**os.environ, **env},
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                self.busy.add(name)
                threading.Thread(target=self.follow, args=(name, proc), daemon=True).start()
            now = menus.stamp()
            if now != seen:
                seen = now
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


class Far:
    """Your other nodes. While a page is open, one quiet ssh connection to each tells what changes there."""

    LATER = 1800  # seconds that a test of all ways, up to seven sign-ins at once, waits while the desktop of that node is shown
    WAIT = {"off": 20, "failed": 20}  # seconds until it tries again; longer where only you can change something

    def __init__(self, news):
        self.news, self.rows, self.procs, self.next, self.asked = news, {}, {}, {}, -1000.0
        self.list, self.read, self.lists = [], None, {}
        self.shaky = {}  # node: its cards that keep dropping out
        self.slow = set()  # nodes to which every way is slow now
        self.stall, self.asking = {}, set()  # nodes on which programs wait much: since when, for what, and who does it
        self.tell, self.testing, self.tested, self.moved = (lambda *_: None), set(), {}, set()  # tell: puts a changed way among the messages
        self.store, self.mine, self.keep = None, {"cards": [], "why": ""}, lambda: False
        self.viewed = set  # nodes whose desktop is shown now
        self.pulse = pulse.Pulse(self.targets, lambda name: paths.now(self.by_name(name)), self.suspect, lambda rows: self.store and self.store.ways(rows))
        threading.Thread(target=self.look, daemon=True).start()
        threading.Thread(target=self.watch, daemon=True).start()
        threading.Thread(target=self.own, daemon=True).start()

    def by_name(self, name):
        return next((n for n in self.list if n["name"] == name), {"name": name, "address": ""})

    def targets(self):
        """Every direct way to every other node, and the address that a ping goes to."""
        return {(n["name"], w["key"]): w["key"] or n["address"] for n in list(self.list) if not n["here"] for w in paths.ways(n, self.list) if w["hops"] == 1}

    def watch(self):
        while True:
            if time.monotonic() - self.asked < 60 or self.keep():
                try:
                    self.pulse.once()
                except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                    print(f"the ways could not be measured: {exc!r}", flush=True)
                    time.sleep(pulse.EVERY)
                if self.pulse.why:
                    return
            else:
                time.sleep(1)

    def own(self):
        """The network cards of this computer: when they fail, no node can be reached."""
        looks = radios.watching()
        while True:
            if time.monotonic() - self.asked < 60 or self.keep():
                try:
                    found = next(looks)
                    self.unrest("here", found)
                    self.pressed("here", stalls.pressed())
                    self.mine = found
                    if self.store:
                        self.store.cards("here", found["cards"])
                    self.news.tell()
                except (OSError, ValueError, KeyError) as exc:
                    print(f"the network cards here could not be read: {exc!r}", flush=True)
                    looks = radios.watching()  # one that failed cannot go on
                time.sleep(58)
            time.sleep(2)

    def unrest(self, name, found):
        """A card starts or stops to drop out again and again: that is worth one line in the history, also when the node connects anew."""
        old = self.shaky.get(name, set())
        self.shaky[name] = {c["card"] for c in found["cards"] if c.get("restless")}
        for c in found["cards"]:
            if bool(c.get("restless")) != (c["card"] in old):
                text = f"{c['card']} is unstable: it dropped out {c['restless']['drops']} times in the last hour" if c.get("restless") else f"{c['card']} is steady again"
                self.tell(name, time.time(), "card", "connections", 0, text, 4 if c.get("restless") else 5)

    def slowly(self, node, rows):
        """Signing in is slow over every network, or is not any more. That comes and goes, so write down when, in which step,
        and how much both computers had to do. Afterwards nobody can find that out."""
        name = node["name"]
        words, before = paths.verdict(name, rows), name in self.slow
        if words and not before:
            self.slow.add(name)
            health = self.rows.get(name, {}).get("health") or {}
            self.tell(name, time.time(), "way", "connections", 0, words + (f" The load of {name}: {health['load']} on {health.get('cores', '?')}." if "load" in health else ""), 4)
        elif before and not words and any(r["ok"] for r in rows):
            self.slow.discard(name)
            self.tell(name, time.time(), "way", "connections", 0, f"signing in to {name} is quick again", 5)

    LONG = {"cpu": 40, "io": 45, "memory": 10}  # percent of the last minute

    @staticmethod
    def waited(what, waits):
        return f"in the last minute programs waited for {stalls.WAITS[what]} {waits.get(what, 0)} % of the time"

    def pressed(self, name, waits):
        """Programs on this node waited for much of the last minute. Afterwards nobody can find out who did it, so look while it lasts,
        once, and write it into the history. Its end gets a line as well."""
        worst = max(self.LONG, key=lambda k: waits.get(k, 0) / self.LONG[k])
        old, now = self.stall.get(name), time.time()
        if old and all(waits.get(k, 0) < v / 2 for k, v in self.LONG.items()):
            del self.stall[name]
            self.tell(name, now, "stall", "stalls", 0, f"nothing is held up any more, after {round((now - old['since']) / 60)} min", 5)
        elif old:
            old.update(waits=waits, text=self.waited(old["what"], waits))
        elif waits.get(worst, 0) >= self.LONG[worst] and name not in self.asking:
            self.stall[name] = {"since": now, "what": worst, "waits": waits, "text": self.waited(worst, waits), "who": ""}
            self.asking.add(name)
            threading.Thread(target=self.ask_why, args=(name,), daemon=True).start()

    def ask_why(self, name):
        try:
            found = nodes.held_up(self.list, name)
            text = " ".join(stalls.told(found, name)[1:])
            row = next((f for f in found["found"] if f["who"]), None)
            if name in self.stall:
                self.stall[name].update(who=f"{row['who'][0]['name']} uses most" if row else "")
            self.tell(name, time.time(), "stall", "stalls", 0, text[:1500], 4)
        except Exception as exc:
            print(f"what holds up {name} could not be found out: {exc!r}", flush=True)
        finally:
            self.asking.discard(name)
            self.news.tell()

    def suspect(self, name):
        """The used way to this node does not answer pings any more: find out now, not when ssh gives up."""
        node = next((n for n in self.list if n["name"] == name), None)
        if not node or name in self.testing or time.time() - paths.entry(node).get("searched", 0) < paths.REST:
            return
        self.work(node, lambda: paths.recover(node, self.list, self.found(node)))

    def found(self, node):
        return lambda rows: self.store and self.store.proofs(node["name"], rows, paths.now(node))

    def look(self):
        while True:
            try:
                stamp = nodes.FILE.stat().st_mtime_ns
            except OSError:
                stamp = 0
            if stamp != self.read:
                try:
                    self.list, self.read = [{**n, "here": nodes.is_here(n)} for n in nodes.load()], stamp
                except ValueError as exc:
                    print("your list of nodes cannot be read:", exc, flush=True)
                self.next.clear()
                self.news.tell()
            open_page = time.monotonic() - self.asked < 60
            for node in self.list:
                name = node["name"]
                if open_page and not node["here"] and name not in self.procs and time.monotonic() >= self.next.get(name, 0):
                    self.procs[name] = None
                    threading.Thread(target=self.follow, args=(node,), daemon=True).start()
                if open_page and self.rows.get(name, {}).get("state") == "ok" and time.monotonic() >= self.tested.get(name, 0) + self.LATER * (name in self.viewed()):
                    self.test(node, back=bool(paths.now(node)))
            for name, proc in list(self.procs.items()):
                if proc and (not open_page or all(n["name"] != name for n in self.list)):
                    self.moved.add(name)
                    proc.terminate()
            time.sleep(1)

    def test(self, node, back=False):
        """A way that was never tried is no reserve, so all are tested now and then. While another way is used, the usual
        address is tested each minute: it is used again after several good answers."""
        if node["name"] in self.testing:
            return
        self.tested[node["name"]] = time.monotonic() + (60 if back else 600)

        def every():
            rows, best = paths.test(node, self.list)
            self.slowly(node, rows)
            return paths.settle(node, rows, best, told=self.found(node))
        self.work(node, lambda: paths.back(node, self.list, self.found(node)) if back else every())

    def work(self, node, todo):
        name = node["name"]
        self.testing.add(name)

        def work():
            try:
                self.changed(node, todo())
            except Exception as exc:
                print(f"the ways to {name} could not be tested: {exc!r}", flush=True)
            finally:
                self.testing.discard(name)
                self.news.tell()
        threading.Thread(target=work, daemon=True).start()
        self.news.tell()

    def changed(self, node, news):
        """Another way is used from now on. The quiet connection moves to it at once; what else is open stays until its own ends."""
        if not news:
            return
        print(time.strftime("%FT%TZ", time.gmtime()), news, flush=True)
        self.tell(node["name"], time.time(), "way", "connections", 0, news, 5 if not paths.now(node) else 4)
        self.next[node["name"]] = self.tested[node["name"]] = 0
        proc = self.procs.get(node["name"])
        if proc:
            self.moved.add(node["name"])
            proc.terminate()

    def follow(self, node):
        name, note = node["name"], DIR / f"node-{node['name']}.err"
        self.rows.setdefault(name, {"state": "checking"})
        try:
            argv, text = nodes.agent(node, self.list, "watch")
            with open(note, "wb") as err:
                proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=nodes.quiet_env())
            self.procs[name] = proc
            try:
                proc.stdin.write(text)
                proc.stdin.flush()
            except OSError:
                pass  # it ended already; the reason is in the file
            for line in proc.stdout:
                try:
                    news = json.loads(line)
                except ValueError:
                    continue  # a greeting that the shell there prints
                if news.get("network"):
                    try:
                        if paths.learn(node, news["network"].pop("addresses")):
                            self.tested[name] = 0
                    except (OSError, ValueError, KeyError, TypeError) as exc:  # the node answers; that comes first
                        print(f"the ways to {name} could not be kept in {paths.FILE}: {exc!r}", flush=True)
                if (news.get("health") or {}).get("waits"):
                    self.pressed(name, news["health"]["waits"])
                if news.get("radios") and self.store:
                    self.store.cards(name, news["radios"]["cards"])
                old = self.rows.get(name, {})
                if news.get("radios"):
                    self.unrest(name, news["radios"])
                    paths.steady(node, [c["card"] for c in news["radios"]["cards"] if c.get("restless")])
                row = {**(old if old.get("state") == "ok" else {}), "state": "ok", "why": "", **news}
                if row != old:
                    self.rows[name] = row
                    self.news.tell()
            proc.wait()
            state, text = nodes.why(note.read_text(errors="replace"))
        except (nodes.Problem, OSError) as exc:
            state, text = "failed", str(exc)
        except Exception as exc:  # a fault of this program. If it ended this thread, nobody would ask this node ever again
            traceback.print_exc()
            state, text = "failed", f"a fault of this desk: {exc!r}"[:300]
        moved = name in self.moved  # it was ended here: nobody looks any more, or it comes back at once over another way
        self.moved.discard(name)
        self.rows[name] = {"state": "checking"} if moved else {"state": state, "why": text}
        wait = 0 if moved else self.WAIT.get(state, 60)
        try:
            if moved:
                pass
            elif state == "off" or paths.now(node) and state in ("new", "changed", "failed"):
                if news := paths.recover(node, self.list, self.found(node)):
                    self.changed(node, news)
                    self.moved.discard(name)  # there is nothing left to end
                    wait = 0
        except Exception as exc:
            print(f"no other way to {name} could be looked for: {exc!r}", flush=True)
        self.next[name] = time.monotonic() + wait
        self.procs.pop(name, None)
        self.news.tell()

    def shown(self):
        self.asked = time.monotonic()
        return [{**{k: n[k] for k in ("name", "address", "via") if n.get(k)}, **({"stall": self.stall["here" if n["here"] else n["name"]]} if ("here" if n["here"] else n["name"]) in self.stall else {}), **({"state": "here"} if n["here"] else {**self.rows.get(n["name"], {"state": "checking"}), "ways": paths.view(n, self.list), "testing": n["name"] in self.testing})} for n in list(self.list)]

    def again(self, name):
        self.next.pop(name, None)

    def node(self, name):
        node = nodes.find(name, self.list)
        if node["here"]:
            raise Refused(f"{name} is this computer")
        return node

    def items(self, name):
        node, stamp = self.node(name), self.rows.get(name, {}).get("menus")
        if self.lists.get(name, (None,))[0] != stamp or not stamp:
            self.lists[name] = (stamp, json.loads(nodes.ask(node, self.list, "menus")))
        return self.lists[name][1]


def screen_env(name):
    display = host_probe.read(DIR / f"{name}.display") if NAME.fullmatch(name) else ""
    return {"DISPLAY": ":" + display, "XAUTHORITY": str(DIR / f"{name}.xauth")} if display and host_probe.in_use(display) else None


class Look:
    """The desktop or the sound of a node, for as long as one page has it open."""

    LAST: typing.ClassVar = {}  # node: bytes a second that the way carried for the last picture
    SLOW: typing.ClassVar = {}  # node: until when it is taken for too slow for the largest film

    tell, drawn, blunt, took = None, (0, 0), 0, ()

    def __init__(self, node, every, op, way=None, tell=None, words=(), alone=False):
        """WORDS: what the page can play. ALONE: no single packets, only ssh, to compare."""
        self.name, self.since, self.count = node["name"], time.monotonic(), collections.Counter()
        self.how, self.tell = [], tell  # what the node said about the picture, once in a second
        self.still = [0, 0]  # how often the page stood still for more than 0.2 s while something moved there, and for how many ms at most
        self.whose = [0, 0, 0, 0]  # and why: nothing changed on the screen there either, that computer made no picture, the pictures came late, or the browser had no time
        self.note, self.typing, self.op = DIR / f"{op}-{node['name']}.err", threading.Lock(), op
        # Each has a connection of its own, so a large picture does not hold up the sound.
        argv, text = nodes.agent(node, every, op, *words, *["slow"] * (op == "view" and time.monotonic() < self.SLOW.get(self.name, 0)), share=False, way=way)
        with open(self.note, "wb") as err:
            self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=nodes.quiet_env())
        self.write(text)
        ready = self.head()[0]  # what comes next must not arrive together with the program itself
        self.sound = ready.get("as", "")  # "opus", "raw", or "" for a page from before 30 Dec 2026: pieces without their length
        self.views = ready.get("views", 0)  # for "node try": others who look at that desktop now
        self.control, began = ready.get("control"), min(float(ready.get("began") or 0), time.monotonic() - self.since)
        self.steps = {"signing in": time.monotonic() - self.since - began, "starting there": began}
        self.drawn, self.saved, self.now = [0, 0], time.monotonic(), DIR / f"now-{op}-{node['name']}.json"  # pictures that the page has drawn, and those of them that it made sharper; for "node picture": how it goes until now
        self.news, self.line, self.holes = {}, None, [0, 0]  # to be sent with the next picture; the messages in order; how often the sound was missing here, and for how many ms at most
        if op != "listen" or self.sound:
            self.line = packets.In(self.proc.stdout, lambda told: self.write(json.dumps(told).encode() + b"\n"))
            offer = ready.get("packets") or {"none": "that node runs an older version"}
            self.single = "ssh alone" if alone else offer.get("none") or self.line.meet(offer, paths.reach(node, way), self.LAST.get(self.name) or paths.took(node, way))  # why only ssh is used, or nothing

    def write(self, data):
        with self.typing:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except OSError:
                pass  # it ended; reading says why

    def head(self):
        for line in self.proc.stdout:
            if line.startswith(b"{"):  # not a greeting that the shell there prints
                return json.loads(line), line
        raise Refused(self.why())

    def why(self):
        self.proc.wait()
        said = self.note.read_text(errors="replace").strip()
        return nodes.why(said)[1] if said and self.proc.returncode == 255 else said[-300:] or "the connection to that node ended"

    def pieces(self):
        """Whole pictures or pieces of sound, one after another."""
        try:
            while self.op == "listen":  # each piece with its length ahead of it; for a page from before 30 Dec 2026 without
                piece = self.line.take() if self.line else self.proc.stdout.read(3840)
                if not piece or not self.line and len(piece) < 3840:
                    return
                self.count["pieces"] += 1
                self.count["bytes"] += len(piece)
                self.save()
                yield piece
            while True:
                blob = self.line.take()
                if blob is None:
                    raise Refused(self.why())
                line, data = blob[:blob.index(b"\n") + 1], blob[blob.index(b"\n") + 1:]
                head = json.loads(line)
                if "clip" in head:  # what was copied there. It goes to the page that shows the desktop, and nowhere else
                    yield line
                    continue
                first = not self.count["pictures"] and head["rects"]
                self.count["pictures"] += bool(head["rects"])
                if "how" in head:
                    self.how = [*self.how[-3599:], head["how"]]
                    self.save()
                    if head["how"].get("film") and head["how"].get("flow"):
                        self.LAST[self.name] = head["how"]["flow"] * 125000
                for r in head["rects"]:
                    self.count[r[5]] += 1
                    self.count["bytes"] += r[4]
                if self.news:  # with a picture, not as a line of its own: a page from before this version stops at a line that it does not know
                    line, self.news = json.dumps({**head, **self.news}).encode() + b"\n", {}
                yield line + data
                if first and self.steps:
                    self.steps["the first picture"] = time.monotonic() - self.since - sum(self.steps.values())
                    self.news = {"opened": {k: round(v, 1) for k, v in self.steps.items()}}
        except Refused as exc:
            yield json.dumps({"end": str(exc)}).encode() + b"\n"

    def save(self):
        """How it goes so far, for somebody who asks while it is still open. Until 1 Jan 2027 only views that were over could be listed."""
        if not self.tell or (took := time.monotonic() - self.since) < 10 or time.monotonic() - self.saved < 5:
            return
        self.saved = time.monotonic()
        with contextlib.suppress(OSError):
            new = self.now.with_suffix(".new")
            new.write_text(json.dumps({"at": time.time(), "text": self.heard(took) if self.op == "listen" else self.seen(took)}))
            new.replace(self.now)

    def seen(self, took):
        n = self.count
        sharp = f". This browser made {100 * self.drawn[1] // self.drawn[0]} % of the pictures sharper{f', in {self.took[0]:g} ms each' if self.took and self.took[0] and not self.blunt else ''}" if self.drawn[0] and self.drawn[1] else ""
        if self.blunt > 0 and not self.drawn[1]:
            sharp = f". Pictures are not made sharper in this browser, since each took {self.blunt} ms the last time. It tries again a day after that"
        elif self.blunt:
            sharp += f". Then that was switched off, since each took {self.blunt} ms here{self.split()}" if self.blunt > 0 else ". It cannot make them sharper: it has no WebGL 2 with a graphics card"
        return f"for {took:.0f} s, opened in {self.opened()}: {n['pictures'] / took:.1f} pictures/s, {n['bytes'] / 125000 / took:.1f} Mbit/s on average{self.smooth()}{self.held(self.how)}{sharp}"

    def end(self):
        self.proc.terminate()
        if self.tell:
            self.now.unlink(missing_ok=True)
        if self.line:
            self.line.over = True
        took, n = time.monotonic() - self.since, self.count
        if self.op == "listen" and n["pieces"]:
            said = self.heard(took)
            print(f"{self.name}: {said}", flush=True)
            if self.tell and took >= 10:
                self.tell(self.name, time.time(), "view", "live sound", 0, f"you listened to this computer for {said}", 6)
            n.clear()
        if self.op == "view" and self.how and self.how[-1].get("slow") and time.monotonic() >= self.SLOW.get(self.name, 0):
            self.SLOW[self.name] = time.monotonic() + 3600  # after an hour it finds out again
        if self.op == "view" and n["pictures"]:
            print(f"{self.name}: opened in {self.opened()}. Live picture for {took:.0f} s, {n['pictures'] / took:.1f} pictures/s, {n['bytes'] / 125000 / took:.1f} Mbit/s on average; "
                  f"parts as film {n['vp9'] + n['vp8']}{' (VP9)' if n['vp9'] else ''}, JPEG {n['jpeg']}, PNG {n['png']}{self.smooth()}{self.held(self.how)}", flush=True)
            if self.tell and took >= 10:  # so that the next time that it is slow, there is something to compare it with
                self.tell(self.name, time.time(), "view", "live picture", 0, f"you looked at this desktop {self.seen(took)}", 6)
            n.clear()

    def heard(self, took):
        n, times, worst = self.count, *self.holes
        way = "" if not self.line else f" {self.line.count['in packets']} of {n['pieces']} pieces came in single packets, {self.line.count['came twice']} only with the piece after them." if self.line.count["in packets"] else f" All of it went through ssh{f', since single packets are not possible: {self.single}' if self.single else ', since single packets did not come through'}."
        return (f"{took:.0f} s of sound, {'packed with Opus' if self.sound == 'opus' else 'not packed'}, {n['bytes'] / 20 / n['pieces'] / 125:.2f} Mbit/s while something played.{way} "
                + ("It had no holes" if not times else f"It had {times} hole{'s' * (times > 1)}, {worst} ms at most"))

    def split(self):
        """Which part of the sharpening takes how long: that says what could be done about it."""
        return f" ({self.took[1]:g} to hand it to the graphics card, {self.took[2]:g} to have it drawn, {max(0, self.took[0] - self.took[1] - self.took[2]):.0f} until it was back)" if len(self.took) == 3 else ""

    def opened(self):
        return f"{sum(self.steps.values()):.1f} s ({', '.join(f'{k} {v:.1f}' for k, v in self.steps.items())})"

    def smooth(self):
        """Many pictures on average can still stutter, so this counts the stops, as they were on the page."""
        times, worst = self.still
        moves = [h for h in self.how if h.get("changes", 0) >= 8]
        moved, lost = len(moves), sorted(h.get("lost", 0) for h in self.how if h.get("packets"))
        way = f". {min(self.line.count['in packets'], self.line.next - 1)} of {self.line.next - 1} parts came in single packets, of which {lost[len(lost) // 2]} % got lost and were sent again" if lost else f". All of it went through ssh{f', since single packets are not possible: {self.single}' if self.single else ', since single packets did not come through'}"
        why = ", ".join(f"{n} {'time' if n == 1 else 'times'} {words}" for n, words in zip(self.whose, ("nothing changed on the screen there either", "that computer made no picture", "the pictures came late", "the browser that showed them had no time")) if n)
        return way + (f". It moved for {moved} s, and {'never stood still' if not times else f'stood still {times} times' if times > 1 else 'stood still once'} meanwhile{f', {worst} ms at most' if times else ''}{f' ({why})' if why else ''}. The screen there changed {sorted(h['changes'] for h in moves)[moved // 2]} times in a second then, and {sorted(h.get('made', 0) for h in moves)[moved // 2]} pictures were made of that" if moved else "")

    @staticmethod
    def held(how):
        """What held the picture back, and in how much of the time."""
        if not how:
            return ""
        part = collections.Counter(h["limit"] for h in how)
        flow, way = sorted(h["flow"] for h in how)[len(how) // 2], sorted(h["way"] for h in how)[len(how) // 2]
        film = [h for h in how if h.get("film")]
        kinds = "" if not film else f". A film in {100 * len(film) // len(how)} % of the time" + "".join(f", {word} in {100 * n // len(how)} %" for word, n in (("as VP8", sum(h.get("kind") == "vp8" for h in film)), ("with three quarters of the size", sum(bool(h.get("mid")) for h in film)), ("with half the size", sum(bool(h.get("half")) for h in film))) if n)
        sizes = (("the whole size", [h["pack"] for h in film if h.get("pack") and not h.get("half") and not h.get("mid")]), ("three quarters", [h["pack"] for h in film if h.get("pack") and h.get("mid")]), ("half", [h["pack"] for h in film if h.get("pack") and h.get("half")]))
        kinds += "".join(f"{'. To pack one picture took there, in ms:' if not n else ','} {word} {sorted(took)[len(took) // 2]}" for n, (word, took) in enumerate([s for s in sizes if s[1]]))
        said = ", ".join(f"{word} {100 * part[k] // len(how)} %" for k, word in (("way", "the way"), ("node", "that computer"), ("browser", "the browser here")) if part[k])
        asleep = 100 * sum(h.get("monitor") == "standby" for h in how) // len(how)
        waits = {k: sorted(h.get(k, 0) for h in how)[len(how) // 2] for k in ("cpu", "io", "memory")}
        short = ", ".join(f"{word} {waits[k]} %" for k, word in (("cpu", "a processor"), ("io", "the disk"), ("memory", "memory")) if waits[k] >= 20)
        return (f"{kinds}. The way took about {flow} Mbit/s and {way} ms. Held back by: {said or 'nothing'}" + (" of the time" if said else "") + (f". Programs there waited for {short} of the time" if short else "")
                + (f". Its monitor was in standby in {asleep} % of the time" if asleep else ""))


class Feed:
    """What runs on one node and what is said there: one connection for all pages and for the history. It ends when nobody needs it."""

    AGAIN = 20  # seconds until a node that was lost is asked again

    def __init__(self, name, feeds):
        self.name, self.feeds, self.readers, self.rows, self.whole, self.proc, self.reason = name, feeds, set(), {}, None, None, ""
        self.net = {}  # its connections: links.py
        self.wake = threading.Event()
        threading.Thread(target=self.live, daemon=True).start()

    def needed(self):
        return bool(self.readers) or self.feeds.keep

    def live(self):
        while True:
            try:
                self.follow()
                reason = self.why()
            except (Refused, nodes.Problem, OSError) as exc:
                reason = str(exc)
            except Exception as exc:
                traceback.print_exc()
                reason = f"a fault of this desk: {exc!r}"[:300]
            with self.feeds.lock:
                self.rows, self.whole, self.net = {}, None, {}
                if not self.needed():
                    self.feeds.all.pop(self.name, None)
                    return
                if reason != self.reason:  # once, not at every try
                    self.feeds.history.tell(self.name, time.time(), "lost", "connection", 0, reason, level=4)
                self.reason = reason
                self.send(json.dumps({"node": self.name, "end": reason}).encode() + b"\n")
            self.wake.wait(self.AGAIN)
            self.wake.clear()
            with self.feeds.lock:
                if not self.needed():
                    self.feeds.all.pop(self.name, None)
                    return

    def why(self):
        code, said = self.proc.wait(), (DIR / f"tasks-{self.name}.err").read_text(errors="replace").strip()
        return nodes.why(said)[1] if code == 255 else said[-300:] or "the connection to that node ended"

    def follow(self):
        far, since = self.feeds.far, str(self.feeds.history.since(self.name))
        node = far.node(self.name) if self.name != "here" else None
        argv, text = nodes.agent(node, far.list, "tasks", "watch", since) if node else ([sys.executable, str(HERE / "tasks.py"), "watch", since], b"")
        DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(DIR / f"tasks-{self.name}.err", "wb") as err:
            self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=nodes.quiet_env() if node else None)
        with contextlib.suppress(OSError):
            self.proc.stdin.write(text)
            self.proc.stdin.flush()
        for line in self.proc.stdout:
            if not line.startswith(b"{"):
                continue  # a greeting that the shell there prints
            now = json.loads(line)
            with self.feeds.lock:
                if not self.needed():
                    self.proc.terminate()
                    continue
                self.reason, self.whole = "", now["all"]
                for pid in now["gone"]:
                    self.rows.pop(pid, None)
                self.rows.update({r["pid"]: r for r in now["new"]})
                for r in now["set"]:
                    self.rows[r["pid"]] = {**self.rows[r["pid"]], **r}
                rows, said = dict(self.rows), now.pop("said", [])
                self.net = now.pop("net", self.net)
                self.send(json.dumps({"node": self.name, **now, "said": sum(m["level"] <= 4 for m in said)}, separators=(",", ":")).encode() + b"\n")
            self.feeds.history.add(self.name, {**now, "said": said}, rows)

    def send(self, line):
        for reader in list(self.readers):
            reader.put(line)

    def join(self, reader):
        """A page that comes later first gets everything as it is."""
        self.readers.add(reader)
        if self.whole:
            reader.put(json.dumps({"node": self.name, "all": self.whole, "new": list(self.rows.values()), "set": [], "gone": []}).encode() + b"\n")
        else:
            self.wake.set()


class Feeds:
    def __init__(self, far):
        self.far, self.all, self.lock, self.history = far, {}, threading.RLock(), history.History()
        self.keep = self.history.setting("keep") == "yes"
        threading.Thread(target=self.look, daemon=True).start()

    def feed(self, name):
        if name not in self.all:
            self.all[name] = Feed(name, self)
        return self.all[name]

    def look(self):
        """While everything is to be recorded, there is a connection to each of your nodes, also without a page."""
        due = 0.0
        while True:
            if self.all and time.monotonic() >= due:
                due = time.monotonic() + history.EVERY - 1
                self.history.connect(time.time(), self.links()["links"])
            if self.keep:
                with self.lock:
                    for name in ["here", *(n["name"] for n in self.far.list if not n["here"])]:
                        self.feed(name)
            time.sleep(3)

    def who(self, feed, r):
        """The program at one end of a connection: its node, its name, and which one it is."""
        row = feed.rows.get(r["pid"])
        top = row and (feed.rows.get(row["group"]) or row)
        if top:
            return feed.name, top["name"], f"{top['pid']}:{top['start']}"
        service = ""
        try:  # the socket belongs to somebody else, so only its user and port are known
            service = socket.getservbyport(r["port"], "tcp") if r["port"] else ""
        except (OSError, OverflowError):
            service = f"port {r['port']}"
        if r["called"]:  # what waits at a known port is named after it: sshd
            for row in feed.rows.values():
                if row["comm"] == service + "d":
                    return feed.name, row["name"], f"{row['pid']}:{row['start']}"
        return feed.name, f"a program of {'root' if not r['uid'] else 'user ' + str(r['uid'])}" + (f" ({service})" if r["port"] else ""), ""

    def links(self):
        """Who talks to whom now. Both ends of a connection show the same addresses and ports, each the other way round."""
        with self.lock:
            feeds = [f for f in self.all.values() if f.whole]
            ends = {r["key"]: (f, r) for f in feeds for r in f.net.get("near", [])}
            found, done = {}, set()

            def add(one, two, port, up, down, rtt, again, n):
                row = found.setdefault((*one, *two, port), {"node": one[0], "name": one[1], "run": one[2], "other": two[0], "oname": two[1], "orun": two[2], "port": port, "up": 0, "down": 0, "rtt": None, "again": 0, "n": 0})
                row.update(up=row["up"] + up, down=row["down"] + down, rtt=rtt if row["rtt"] is None else row["rtt"], again=row["again"] + again, n=row["n"] + n)
            for key, (feed, r) in ends.items():
                if key in done:
                    continue
                here, port, there, other = key.split()
                match = ends.get(f"{there} {other} {here} {port}")
                if match and match[0] is not feed:
                    done.add(f"{there} {other} {here} {port}")
                    (a, x), (b, y) = ((feed, r), match) if not r["called"] else (match, (feed, r))  # from the one that called
                    add(self.who(a, x), self.who(b, y), x["port"], x["up"], x["down"], x["rtt"], x["again"] + y["again"], 1)
                elif not match:
                    add(self.who(feed, r), ("", "other devices", ""), r["port"], r["up"], r["down"], r["rtt"], r["again"], 1)
            for feed in feeds:
                for pid, uid, up, down, n in feed.net.get("far", []):
                    add(self.who(feed, {"pid": pid, "uid": uid, "port": 0, "called": False}), ("", "the Internet", ""), 0, up, down, None, 0, n)
            return {"links": sorted(found.values(), key=lambda r: -r["up"] - r["down"]), "why": {f.name: f.net["why"] for f in feeds if f.net.get("why")}}

    def record(self, on):
        self.history.setting("keep", "yes" if on else "no")
        self.keep = on


class Tasks:
    """What runs on several nodes, as one answer without an end: a browser opens only a few connections to one address."""

    def __init__(self, names, feeds):
        for name in names:
            if name != "here":
                feeds.far.node(name)  # says so when there is none
        self.lines, self.feeds, self.over = queue.Queue(maxsize=400), feeds, False
        with feeds.lock:
            for name in names:
                feeds.feed(name).join(self)

    def put(self, line):
        try:
            self.lines.put_nowait(line)
        except queue.Full:
            self.over = True  # this page is too slow. It asks again and then gets everything anew

    def pieces(self):
        while not self.over:
            try:
                yield self.lines.get(timeout=10)
            except queue.Empty:
                yield b'{"idle":1}\n'  # so that a page that has gone is noticed

    def end(self):
        with self.feeds.lock:
            for feed in self.feeds.all.values():
                feed.readers.discard(self)


class Jobs:
    """What the page started: the last 12, with the last line that each one said."""

    def __init__(self, news):
        self.news = news
        self.all, self.lock, self.count = collections.deque(maxlen=12), threading.Lock(), 0

    def start(self, label, argv, size="", stoppable=False, detached=False, whole=False, then=None):
        with self.lock:
            self.count += 1
            job = {"id": self.count, "label": label, "state": "running", "text": "", "stoppable": stoppable, "out": collections.deque(maxlen=200) if whole else None}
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
        threading.Thread(target=self.follow, args=(job, detached, then), daemon=True).start()
        return job

    def follow(self, job, detached, then=None):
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
                if job["out"] is not None:
                    job["out"].append(line.rstrip())
                job["text"] = re.sub(r"^\[(INFO|SUCCESS|FAILURE)\] ", "", line.strip())[:300]
                self.news.tell()
        code = job["process"].wait()
        if job["state"] == "running":
            ended = "stopped" if job.get("stopping") else "done" if code == 0 else "failed"
            job.update(state=ended, **({"text": f"ended with code {code}"} if detached and code else {}))
            self.news.tell()
        if then:
            then()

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
        return [{k: j[k] for k in ("id", "label", "state", "text", "stoppable")} | ({"out": "\n".join(list(j["out"]))[-6000:]} if j["out"] is not None else {}) for j in list(self.all)]


class Control:
    def __init__(self):
        self.news = News()
        self.jobs, self.eyes = Jobs(self.news), Eyes(self.news)
        self.far = Far(self.news)
        self.feeds = Feeds(self.far)
        self.far.tell, self.far.store, self.far.keep = self.feeds.history.tell, self.feeds.history, lambda: self.feeds.keep
        self.looks, self.opening, self.files = {}, threading.Lock(), Files()
        self.far.viewed = lambda: {k.name for k in list(self.looks.values()) if k.op == "view" and k.proc.poll() is None}
        self.lists, self.listed, self.reading = None, "", threading.Lock()

    def menus(self):
        """Programs and settings from your menus with their pictures, read again when you install or remove something."""
        with self.reading:
            now = menus.stamp()
            if self.listed != now:
                self.lists, self.listed = menus.read(), now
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
        """The frames of the screens on your desktop, front first."""
        return [w for w in self.eyes.rows.get("", []) if w["title"].endswith(TITLE)]

    def screens(self):
        order = [f["title"][:-len(TITLE)] for f in self.frames()]
        rows = dict(self.eyes.rows)
        return [{"name": n, "windows": rows[n]} for n in sorted(rows, key=lambda n: (order.index(n) if n in order else len(order), n)) if n]

    def state(self, since=""):
        """What is open and running. With the number of the last answer, wait up to 25 s until something is different."""
        if since:
            self.news.wait(since, 25)
        now = self.news.now()  # read first: a change during the next line is then sent again, not lost
        return {"now": now, "menus": menus.stamp(), "screens": self.screens(), "windows": [w for w in self.eyes.rows.get("", []) if not w["title"].endswith(TITLE)], "jobs": self.jobs.shown(), "nodes": self.far.shown(), "recording": self.feeds.keep, "radios": self.far.mine, "outdated": self.files.outdated()}

    def items(self, node=""):
        return self.far.items(node) if node else menus.plain(self.menus())

    def past(self, words):
        """What the history knows. WORDS are those of the address."""
        def number(name, other):
            try:
                return float(words.get(name) or other)
            except ValueError:
                raise Refused("not a time or number") from None
        names = [n for n in dict.fromkeys(words.get("nodes", "").split(",")) if n][:20]
        end = number("end", time.time())
        start, ask, store = min(number("start", end - 3600), end - 1), words.get("ask"), self.feeds.history
        if not names:
            raise Refused("no node was named")
        if ask == "timeline":
            return store.timeline(names, start, end)
        if ask == "busiest":
            return store.busiest(names, start, end)
        if ask == "moment":
            return {"nodes": store.moment(names, end), "links": store.links(names, end - history.QUIET - 5, end + 5)}
        if ask == "links":  # now, or on average in a time
            if words.get("start"):
                return {"links": store.links(names, start, end), "why": {}}
            now = self.feeds.links()
            return {**now, "links": [r for r in now["links"] if r["node"] in names and r["other"] in ("", *names)]}
        if ask == "repeats":
            return store.repeats(names, start, end, {n["address"]: "here" if n["here"] else n["name"] for n in self.far.list})
        if ask == "recent":
            return {n: store.recent(n) for n in names}
        if ask == "net":
            out = store.net([*names, "here"], start, end)
            for n in self.far.list:
                if n["name"] in out["nodes"] and (view := paths.view(n, self.far.list)):
                    out["nodes"][n["name"]]["now"] = {**view, "rows": [{**r, **self.far.pulse.shown(n["name"], r["key"])} for r in view["rows"]]}
            return {**out, "why": self.far.pulse.why}
        if ask == "messages":
            return store.messages(names, start, end, int(number("level", 4)), words.get("find", "")[:200], words.get("program", ""), words.get("run", ""), words.get("group") != "no", int(min(500, number("most", 100))))
        raise Refused("unknown request")

    def look(self, name, by, op, can=""):
        """The desktop or the sound of a node, for the page that calls itself BY. CAN: the films or the kind of sound that it can play."""
        node = self.far.node(name)
        if not re.fullmatch(r"[a-z0-9]{4,40}", by):
            raise Refused("not a request that I know")
        way, tell = paths.widest(node) if op == "view" else None, self.feeds.history.tell
        words = [w for w in can.split(",") if w in (("vp9", "vp8") if op == "view" else ("opus", "raw"))]
        try:
            look = Look(node, self.far.list, op, way, tell, words)
        except Refused as exc:
            if way is None:
                raise
            print(f"{name}: the way that carried most does not work now ({exc}), so the live picture takes the usual choice", flush=True)
            look = Look(node, self.far.list, op, None, tell, words)
        with self.opening:
            self.looks = {k: v for k, v in self.looks.items() if v.proc.poll() is None}
            if len(self.looks) > 5:  # the oldest makes room
                self.looks.pop(next(iter(self.looks))).end()
            self.looks[by] = look
        return look

    def do(self, want):
        act, size = str(want.get("do", "")), str(want.get("size", ""))
        if size and not SIZE.fullmatch(size):
            raise Refused("a size looks like 1100x700")
        if act == "record":  # go on recording all nodes when no page is open
            self.feeds.record(want.get("on") is True)
            return self.news.tell()
        if act == "forget":
            return self.feeds.history.forget()
        if act == "renew":  # another process does it, since this one ends then
            subprocess.Popen([sys.executable, str(HERE / "control.py"), "renew"], stdin=subprocess.DEVNULL, start_new_session=True)
            return None
        if act == "task":  # end, pause or slow down processes, on any node
            items = want.get("items")
            if not isinstance(items, list) or not 0 < len(items) <= 500 or not all(isinstance(i, str) and re.fullmatch(r"\d{1,9}:\d{1,20}", i) for i in items):
                raise Refused("no process was chosen")
            words, name = [str(want.get("action", "")), *items], str(want.get("node", ""))
            if words[0] not in tasks.DONE:
                raise Refused("unknown action")
            print(f"task manager: {words[0]} on {name}: {' '.join(items)[:300]}", flush=True)
            told, level = "", 6
            try:
                told = nodes.ask(self.far.node(name), self.far.list, "tasks", "act", *words, seconds=40).strip() if name != "here" else tasks.act(words[0], words[1:])
            except (SystemExit, Refused, nodes.Problem) as exc:
                told, level = str(exc), 4
                raise Refused(told) from None
            finally:
                self.feeds.history.tell(name, time.time(), "you", str(want.get("program", ""))[:80] or "you", int(items[0].split(":")[0]), f"you chose {words[0]}: {told}", level=level)
            return told
        if act in ("why", "prove", "about", "wake", "package"):
            return self.stalls(act, want)
        if act == "unit":  # a service on any node: what it is, or stop it and the like
            what, scope, unit, name = (str(want.get(k, "")) for k in ("what", "scope", "unit", "node"))
            if not units.NAME.fullmatch(unit) or scope not in ("system", "user") or what not in ("look", *units.WHAT):
                raise Refused("that is not a service that can be asked for")
            told, level = "", 6
            try:
                told = json.loads(nodes.ask(self.far.node(name), self.far.list, "unit", what, scope, unit, seconds=40)) if name != "here" else units.main(what, scope, unit)
            except (SystemExit, Refused, nodes.Problem, ValueError) as exc:
                told, level = str(exc), 4
                raise Refused(told) from None
            finally:
                if what != "look":
                    print(f"task manager: {what} {unit} on {name}: {told}"[:600], flush=True)
                    self.feeds.history.tell(name, time.time(), "you", unit, 0, f"you chose {what}: {told}", level=level)
            return told
        if act == "radio":
            name = str(want.get("node", "")) or "here"
            told, level = "", 5
            try:
                told = self.radio(name if name == "here" else self.far.node(name)["name"], want)
            except (Refused, nodes.Problem, ValueError) as exc:
                told, level = str(exc), 4
                raise Refused(told) from None
            finally:
                text = told if isinstance(told, str) else told["said"]
                print(f"network: {want.get('action')} {want.get('card')} on {name}: {text}"[:600], flush=True)
                self.feeds.history.tell(name, time.time(), "you", "connections", 0, f"you chose “{radios.WHAT.get(want.get('action'), 'something unknown')}” for {str(want.get('card'))[:20]}: {text}", level=level)
            return told
        if act == "addnode":
            return nodes.add([str(want.get("spec", ""))])
        if act == "input":  # mouse and keyboard for a desktop that this page shows
            look, events = self.looks.get(str(want.get("by"))), want.get("events")
            if not look or not isinstance(events, list) or not all(isinstance(e, list) and e and isinstance(e[0], str) for e in events):
                raise Refused("that desktop is not shown any more")
            if "film" in want:  # the page can play one, or could not
                can = want["film"] if isinstance(want["film"], list) else ["vp8"] if want["film"] else []  # a page from before 30 Dec 2026 says true
                look.write(json.dumps({"film": [k for k in ("vp9", "vp8") if k in can]}).encode() + b"\n")
            if isinstance(want.get("still"), list) and len(want["still"]) == 2:
                look.still = [min(100000, max(0, int(v or 0))) for v in want["still"]]
            if isinstance(want.get("whose"), list) and len(want["whose"]) in (3, 4):  # 3 from a page older than 1 Jan 2027
                look.whose = [min(100000, max(0, int(v or 0))) for v in want["whose"]]
            if want.get("seen"):
                look.drawn = [look.drawn[0] + 1, look.drawn[1] + (want.get("sharp") is True)]
                look.blunt = min(9999, max(-1, want["sharp"])) if type(want.get("sharp")) is int else 0  # why not
                took = want["took"] if isinstance(want.get("took"), list) else [want.get("took")]  # one number from a page of 2 Jan 2027
                look.took = [min(9999, max(0, v)) for v in took[:3]] if all(type(v) in (int, float) for v in took) else look.took
            if want.get("wake") is True:
                look.write(b'{"wake": true}\n')
            if "clip" in want:  # may the page know what is copied there?
                look.write(json.dumps({"clip": bool(want["clip"])}).encode() + b"\n")
            if isinstance(want.get("holes"), list) and len(want["holes"]) == 2:
                look.holes = [min(100000, max(0, int(v or 0))) for v in want["holes"]]
            if want.get("seen") and look.line:
                ms, work = (min(5000, max(0, int(want.get(k) or 0))) for k in ("ms", "work"))
                look.line.tell({"seen": int(want["seen"]), "ms": ms, "work": work, "waited": want.get("waited") is not False})
            if not events:
                return None
            if not look.control:
                raise Refused("mouse and keyboard need the library libXtst there: the package libXtst in Fedora, libxtst6 in Ubuntu and Debian")
            return look.write(json.dumps({"input": events}).encode() + b"\n")
        if act == "window" and want.get("own") and want.get("action") in windows.ACTIONS:  # on your own desktop
            return self.arrange({}, want["action"], str(want.get("id", "")))
        if act == "copy":
            ends = [str(want.get(k, "")) for k in ("from", "to")]
            return self.jobs.start(f"copy {ends[0]} → {ends[1]}", [XLAB, "node", "copy", *ends], stoppable=True)
        if act == "audit":
            name = self.far.node(str(want.get("node", "")))["name"]
            return self.jobs.start(f"why is {name} slow", [XLAB, "node", "audit", name], stoppable=True, whole=True)
        if want.get("node"):
            return self.there(act, str(want["node"]), want, size)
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

    def stalls(self, act, want):
        """What holds a node up, the proof for it, where a program comes from, and repairing that."""
        name, items = str(want.get("node", "")), want.get("items") or []
        name = name if name == "here" else self.far.node(name)["name"]
        if not isinstance(items, list) or len(items) > 500 or not all(isinstance(i, str) and re.fullmatch(r"\d{1,9}:\d{1,20}", i) for i in items) or act in ("prove", "about") and not items:
            raise Refused("no process was chosen")
        if act == "package":
            action, what = str(want.get("action", "")), str(want.get("package", ""))
            if action not in ("upgrade", "reinstall") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+._-]{0,99}", what):
                raise Refused("that is not the name of a package")
            self.feeds.history.tell(name, time.time(), "you", what, 0, f"you chose to {action} the package {what}, in a terminal")
            self.jobs.start(f"{action} {what} on {name if name != 'here' else 'this computer'}", [XLAB, "_terminal", XLAB, "node", "package", name, action, what])
            return "A terminal has opened. The package manager shows what it is going to do, and asks you."
        words = {"why": ("stalls", "why"), "prove": ("stalls", "prove", *items), "about": ("stalls", "about", *items[:1]), "wake": ("wake",)}[act]
        try:
            said = nodes.held_up(self.far.list, name, seconds=90) if act == "why" else nodes.answer(self.far.list, name, *words, seconds=90)
            out = said if act == "why" else said.strip() if act == "wake" else json.loads(said)
        except (nodes.Problem, ValueError, subprocess.SubprocessError) as exc:
            if act != "why":
                self.feeds.history.tell(name, time.time(), "you", str(want.get("program", ""))[:80] or act, 0, f"you chose {act}: {exc}", level=4)
            raise Refused(str(exc)) from None
        if act != "about":  # what was measured stays, with its time
            text = out if act == "wake" else out["text"] if act == "prove" else " ".join(stalls.told(out, name)[1:])
            print(f"{act} on {name}: {text}"[:1500], flush=True)
            self.feeds.history.tell(name, time.time(), "you" if act != "why" else "stall", str(want.get("program", ""))[:80] or "stalls", int(items[0].split(":")[0]) if items else 0, text[:1500], level=5)
        return out

    def radio(self, name, want):
        """Connect a card again. Where an administrator has to allow it, a terminal opens in which sudo asks you."""
        action, card = str(want.get("action", "")), str(want.get("card", ""))
        if action not in radios.WHAT or not radios.CARD.fullmatch(card):
            raise Refused("unknown action")
        try:
            return {"said": nodes.cards(self.far.list, name, "act", action, card).strip()}
        except nodes.Problem as exc:
            if "NEEDS-ADMIN" not in str(exc):
                raise
        self.jobs.start(f"{radios.WHAT[action].replace('it', card)} on {name if name != 'here' else 'this computer'}", [XLAB, "_terminal", XLAB, "node", "radio", name, action, card])
        return {"said": "An administrator has to allow this. A terminal has opened, in which sudo asks for your password."}

    def there(self, act, name, want, size):
        """The same buttons for another node. All but the windows go through the command line, so you can do it too."""
        if act == "removenode":
            return nodes.main(["remove", name])
        node = self.far.node(name)
        name = node["name"]
        if act == "retry":
            return self.far.again(name)
        if act == "ways":
            return self.far.test(node)
        if act == "window" and want.get("action") in windows.ACTIONS:
            return nodes.ask(node, self.far.list, "window", want["action"], str(want.get("id", "")), seconds=15)
        if act in ("signin", "terminal"):
            label = {"signin": f"set up sign-in to {name}", "terminal": f"terminal on {name}"}[act]
            return self.jobs.start(label, [XLAB, "_terminal", XLAB, "node", act, name], then=lambda: self.far.again(name))
        if act == "setup":
            return self.jobs.start(f"put this desk on {name}", [XLAB, "node", "setup", name], stoppable=True, whole=True)
        if act not in ("run", "setting"):
            raise Refused("this works only on this computer")
        try:
            words = shlex.split(str(want.get("command", ""))[:2000])
        except ValueError as exc:
            raise Refused(f"this command cannot be read: {exc}") from exc
        if not words:
            raise Refused("no command")
        label, where = os.path.basename(words[0]), str(want.get("where", ""))
        if act == "run" and (where == "desktop" or where.startswith("@")):
            return self.across(name, where[1:] if where.startswith("@") else "here", words)
        if act == "setting" or where == "theirs":
            return self.jobs.start(f"{label} on {name}", [XLAB, "node", "run", name, *words])
        if where == "text":
            return self.jobs.start(f"{label} on {name}", [XLAB, "node", "text", name, *words], stoppable=True, whole=True)
        if not NAME.fullmatch(where):
            raise Refused("a screen's name has lower-case letters, digits or dashes")
        return self.jobs.start(f"{label} from {name} on {where}", [XLAB, "node", "show", name, where, *words], size)

    def across(self, source, to, words):
        """Run on one node, open the window on the desktop of another. The job lasts as long as the window."""
        to = "here" if to == "here" else self.far.node(to)["name"]
        named = {"here": "this desktop"}
        return self.jobs.start(f"{os.path.basename(words[0])}, {named.get(source, source)} → {named.get(to, to)}", [XLAB, "node", "open", source, to, *words])

    def launch(self, row):
        """Start a menu entry on your desktop, the way the menu does."""
        return ["gio", "launch", row["file"]] if shutil.which("gio") else shlex.split(row["command"])

    def run(self, command, where, size):
        words = words_of(command)
        label = os.path.basename(words[0])
        if where == "desktop":
            row = next((p for p in self.menus()["programs"] if p["command"] == command), None)
            return self.jobs.start(f"{label} on your desktop", self.launch(row) if row else words, detached=True)
        if where.startswith("@"):
            return self.across("here", where[1:], words)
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


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A page that was closed is no error, and 15 lines about it would hide the real ones."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def handler(control, key, port, origins):
    codes = {}  # one-time code: when it ends

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60
        disable_nagle_algorithm = True  # small pieces go out at once

        def reply(self, code, body=None):
            data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            if self.headers.get("Origin") in origins:
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
                self.send_header("Access-Control-Max-Age", "600")  # so the browser does not ask before every movement
                self.send_header("Vary", "Origin")
            for name, value in (("Content-Type", "application/octet-stream" if isinstance(body, bytes) else "application/json"), ("Cache-Control", "no-store"), ("Content-Length", str(len(data)))):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def stream(self, look):
            """An answer without an end: it goes on until the page closes it or the node is gone."""
            self.close_connection = True
            try:
                self.send_response(200)
                for name, value in (("Access-Control-Allow-Origin", self.headers["Origin"]), ("Vary", "Origin"), ("Content-Type", {"opus": "audio/opus", "raw": "audio/L16"}.get(getattr(look, "sound", ""), "application/octet-stream")),
                                    ("Cache-Control", "no-store"), ("Connection", "close")):
                    self.send_header(name, value)
                self.end_headers()
                for piece in look.pieces():
                    self.wfile.write(piece)
            except OSError:
                pass  # the page was closed
            finally:
                look.end()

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
            elif path == "/tasks":
                names = urllib.parse.parse_qs(query).get("nodes", [""])[0].split(",")[:20]
                try:
                    self.stream(Tasks([n for n in dict.fromkeys(names) if n], control.feeds))
                except (Refused, nodes.Problem, OSError) as exc:
                    self.reply(400, {"error": str(exc)})
            elif path == "/history":
                try:
                    self.reply(200, control.past({k: v[0] for k, v in urllib.parse.parse_qs(query).items()}))
                except (Refused, sqlite3.Error) as exc:
                    self.reply(400, {"error": str(exc)})
            elif path in ("/menus", "/screen", "/sound"):
                node, by, sound, film = (urllib.parse.parse_qs(query).get(k, [""])[0] for k in ("node", "by", "as", "film"))
                try:
                    if path == "/menus":
                        self.reply(200, control.items(node))
                    else:
                        self.stream(control.look(node, by, *(["view", film] if path == "/screen" else ["listen", sound])))
                except (Refused, nodes.Problem, ValueError, OSError) as exc:
                    self.reply(400, {"error": str(exc)})
            else:
                self.reply(404, {"error": "not here"})

        def do_POST(self):
            if not self.allowed(need_key=self.path != "/key"):
                return
            size = self.headers.get("Content-Length", "")
            if self.path not in ("/do", "/key", "/code") or not size.isdigit() or int(size) > (5000000 if self.path == "/do" else 10000):  # copied text can be long
                self.close_connection = True
                self.reply(400, {"error": "not a request that I know"})
                return
            try:
                want = json.loads(self.rfile.read(int(size)))
                if not isinstance(want, dict):
                    raise Refused("not a request that I know")
                if "waiting" in want and self.path == "/code":  # has the page with this code connected?
                    self.reply(200, {"waiting": want["waiting"] in codes})
                    return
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
                said = control.do(want)
            except (Refused, nodes.Problem, ValueError, OSError, subprocess.TimeoutExpired) as exc:
                self.reply(400, {"error": str(exc)})
                return
            self.reply(200, {"ok": True, **({"said": said} if want.get("do") in ("task", "unit", "radio", "why", "prove", "about", "wake", "package") else {})})

        def log_message(self, *args):  # the page asks every few seconds; what it starts is logged in Jobs
            pass
    return Handler


def serve():
    key, port = secrets.token_urlsafe(32), 0
    try:  # after an update: the same key and port, so that pages that are open go on working
        last = json.loads(LAST.read_text())
        LAST.unlink()
        key, port = str(last["key"]), int(last["port"])
    except (OSError, ValueError, KeyError):
        pass
    try:
        server = Server(("127.0.0.1", port), None)
    except OSError:  # somebody else has it now
        key, server = secrets.token_urlsafe(32), Server(("127.0.0.1", 0), None)
    port, here = server.server_address[1], page()
    server.RequestHandlerClass = handler(Control(), key, port, {here, here.replace("127.0.0.1", "localhost")})
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(CARD, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"port": port, "key": key, "pid": os.getpid(), "version": version(), "page": here}, f)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    try:
        server.serve_forever()
    finally:
        server.server_close()  # the port first: the next helper may start as soon as the card is gone, and wants the same one
        CARD.unlink(missing_ok=True)
    # Python would wait here for every sign-in that is still being tested, and complain about those that come next. No
    # file needs that: each is written whole or not at all. Ref: https://docs.python.org/3/library/concurrent.futures.html
    sys.stdout.flush()
    os._exit(0)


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
    file = menus.data_dirs()[0] / "applications/xlab-control-desk.desktop"
    body = "\n".join(["[Desktop Entry]", "Type=Application", "Name=XLibre control desk", "Comment=Start and arrange programs on XLibre 25.3.0",
                      "Icon=preferences-system-windows", "Categories=Utility;", "Terminal=false", f"Exec={menu_entry.quote(XLAB)} control"]) + "\n"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(body)
    if file.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(file))
    print("added to your menu: XLibre control desk")


def site():
    """The public site of this project, from the address of its repository."""
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=HERE, stdout=subprocess.PIPE, text=True, check=False).stdout.strip()
    found = re.search(r"github\.com[:/]([\w-]+)/([\w.-]+?)(\.git)?/?$", url)
    if not found:
        fail(f"this copy does not come from GitHub, so it has no public site: {url or 'no origin'}")
    return f"https://{found[1].lower()}.github.io/{found[2]}/"


def find_port(ask=("docker", "compose", "port", "frontend", "80"), file=HERE.parent / "data/page.port"):
    """Ask Docker where the page is, and remember it: another port can be chosen at any time, and on the usual one there may be
    a different program. Ref: https://docs.docker.com/reference/cli/docker/compose/port/"""
    try:
        told = subprocess.run(ask, cwd=HERE.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, timeout=20, check=False).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[INFO] Docker did not say where the page is: {exc}")
        return
    found = re.search(r":([1-9]\d{1,4})\s*$", told)
    if found and host_probe.read(file) != found[1]:
        file.write_text(found[1] + "\n")


def visits(text):
    """The browsers that asked for your page, from the log of its web server. A page that is open already looks for a newer
    one now and then, and says so in the referrer; that is no visit. Ref: https://nginx.org/en/docs/http/ngx_http_log_module.html"""
    out = []
    for by in re.findall(r'"GET / HTTP/[\d.]+" \d+ \d+ "(?!http://)[^"]*" "([^"]*)"', text):
        name = re.search(r"(Firefox|Edg|OPR)/(\d+)", by) or re.search(r"(Chrome)/(\d+)", by)
        if name:
            out.append(f"{ {'Edg': 'Edge', 'OPR': 'Opera'}.get(name[1], name[1])} {name[2]}")
    return out


def how_far(names, public):
    """Where the way from your browser to the helper ends, in words."""
    if not names:
        return ("Your browser has not asked for your own page. It may be waiting for your answer: choose Allow, and in Firefox also \"Don't ask again for this site\". "
                "Or its window did not open, or an ad blocker stopped it") if public else "Your browser has not asked for the page, so its window did not open"
    if public and len(names) == 1:
        return f"{names[-1]} found your own page, but did not show it inside the public site. An extension can prevent that"
    return f"{names[-1]} loaded your own page, but that did not reach the helper. An ad blocker can stop it: turn it off for this page"


def connect(info, url, opener, since, public, patience=115):
    """Wait until the page has traded in its code, which works for 2 minutes. Nothing when it did, else where it stopped."""
    far, look, began = "", 15, time.monotonic()
    while (gone := time.monotonic() - began) < patience:
        time.sleep(0.5)
        try:
            if not tell(info, "/code", {"waiting": url.rsplit(".", 1)[1]})["waiting"]:
                print(f"[SUCCESS] that page is connected after {gone:.0f} s, so its buttons work")
                return ""
        except OSError as exc:
            raise SystemExit(f"[FAILURE] the helper does not answer: {exc}. {host_probe.read(DIR / 'control.log')[-500:]}") from None
        if gone < look:
            continue
        look = gone + 10
        try:
            log = subprocess.run(["docker", "compose", "logs", "--no-log-prefix", "--no-color", "--since", since, "frontend"], cwd=HERE.parent, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20, check=False)
            names, now = visits(log.stdout), "" if log.returncode == 0 else f"Docker did not say what your browser asked for: {log.stdout.strip()[-200:]}"
        except (OSError, subprocess.TimeoutExpired) as exc:
            names, now = [], f"Docker did not say what your browser asked for: {exc}"
        now = now or how_far(names, public)
        if opener.poll():
            now = f"xdg-open could not open it (code {opener.returncode}): " + re.sub(r"#[^\s'\"]+", "", host_probe.read(DIR / "open.log")).strip()[-300:]  # without the code
        if now != far:
            print(f"[INFO] not connected after {gone:.0f} s. {now}.", flush=True)
            far = now
        if opener.returncode and not names:
            break
    return far or "It did not say why"


def leave():
    """End the running helper so that the next one gets its key and port, and open pages go on."""
    info = card()
    stop()
    if info and info["page"] == page():
        with os.fdopen(os.open(LAST, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(info, f)


def begin():
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(DIR / "control.log", "w") as log:
        subprocess.Popen([sys.executable, str(HERE / "control.py"), "serve"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    for _ in range(50):
        if info := card():
            return info
        time.sleep(0.1)
    return fail("the helper did not start: " + host_probe.read(DIR / "control.log")[-500:])


def renew():
    """After an update: a helper that runs still has the old program in memory. No page is opened, and none is closed."""
    info = card()
    if not info:
        return "the helper is not running, so there is nothing to renew"
    if (info["version"], info["page"]) == (version(), page()):
        return "the helper runs this version already"
    leave()
    begin()
    return "[SUCCESS] the helper runs the version on the disk now. Open pages go on by themselves"


def start(public=""):
    find_port()
    try:
        with urllib.request.urlopen(page(), timeout=5) as res:
            res.read(1)
    except OSError as exc:
        fail(f"your local page does not answer at {page()}: {exc}. Start it with: docker compose up -d")
    info = card()
    if info and (info["version"], info["page"]) != (version(), page()):
        leave()
        info = None
    info = info or begin()
    opener = shutil.which("xdg-open")
    if opener and os.environ.get("DISPLAY"):
        show(info, opener, public)
    else:
        print("no desktop here. The page's address: scripts/xlab.sh control url")


def show(info, opener, public):
    """Open the page, and say that its buttons work only when they do."""
    far = visit(info, opener, public, 45 if public else 115)
    if far and public:
        # Again and again, last on 31 Dec 2026, the browser got no answer to its question, and this waited 2 minutes for nothing. Your own copy needs no permission.
        # And if that one does not come either, it was not the question: then no window opens at all.
        print("[INFO] so your own copy of the page is opened instead. It is the same page, and needs no permission", flush=True)
        if not visit(info, opener, "", 60):
            print(f"[WARN] the public page is not connected yet. {far}. To try again: scripts/xlab.sh control site")
            return
        far = "Neither did your own copy, which needs no permission. So it is not the permission: your browser did not open or load a page. " + far
    if far:
        raise SystemExit(f"[FAILURE] the page did not connect. {far}. To try again: scripts/xlab.sh control" + (" site" if public else ""))


def visit(info, opener, public, patience):
    """Open the page in your browser, and wait until it is connected. Nothing when it is, else how far it came."""
    url, since = address(info, public), datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(DIR / "open.log", "w") as log:  # Ref: https://portland.freedesktop.org/doc/xdg-open.html
        opened = subprocess.Popen([opener, url], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    print(f"opening {public or info['page'] + '/'} in your browser" + (". If it asks, choose Allow" if public else ""), flush=True)
    return connect(info, url, opened, since, public, patience)


def tell(info, path, body):
    ask = urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", data=json.dumps(body).encode(), headers={"Origin": info["page"], "Authorization": "Bearer " + info["key"]})
    with urllib.request.urlopen(ask, timeout=10) as res:
        return json.loads(res.read())


def address(info, public=""):
    """The page's address with a new one-time code. What follows # is never sent to a server. The public site passes the
    code on to your page; it cannot use it itself, because the helper refuses every request from its address."""
    code = f"control={info['port']}.{tell(info, '/code', {})['code']}"
    return f"{public}?now={int(time.time())}#own={info['page'].rsplit(':', 1)[1]}&{code}" if public else f"{info['page']}/#{code}"


if __name__ == "__main__":
    sys.tracebacklimit = 12  # the last steps say it; an endless circle once printed 4000 lines
    todo = sys.argv[1] if len(sys.argv) == 2 else "start" if len(sys.argv) == 1 else ""
    if sys.argv[1:2] == ["nodes"] and len(sys.argv) > 2:
        try:
            nodes.show(nodes.add(sys.argv[2:]))
        except nodes.Problem as problem:
            raise SystemExit(f"[FAILURE] {problem}") from None
        start()
    elif todo == "serve":
        serve()
    elif todo == "start":
        start()
    elif todo == "site" or sys.argv[1:] in (["site", "speed"], ["site", "tasks"], ["site", "messages"], ["site", "cost"], ["site", "ways"], ["site", "radios"], ["site", "check"]):
        fault = None
        if todo != "site":
            try:
                nodes.main([sys.argv[2]])
            except Exception as exc:  # the page is opened all the same: it is another thing that you asked for
                fault = exc
                traceback.print_exc()
        start(site())
        if fault:
            raise SystemExit(f"[FAILURE] the page is open, but “{sys.argv[2]}” before it failed: {fault!r}"[:400])
    elif todo == "renew":
        print(renew())
    elif todo == "stop":
        print("the helper has ended; your programs stay open" if stop() else "the helper was not running")
    elif todo == "menu":
        menu()
    elif todo == "url" and card():
        print(address(card()))
    else:
        raise SystemExit("the helper is not running: scripts/xlab.sh control" if todo == "url" else __doc__)
# END control.py
