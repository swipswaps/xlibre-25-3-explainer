#!/usr/bin/env python3
"""Tests for the helper behind the page's buttons: whom it obeys, and what it refuses. Opens no window.

  python3 scripts/test_control.py FOLDER      FOLDER must be empty; everything is written there
"""
import collections
import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
BAD = []


def entries_of(work):
    return work / "data/applications"


def port_tests(work):
    sys.path.insert(0, str(HERE))
    import control
    file = work / "page.port"
    control.find_port(("echo", "127.0.0.1:8123"), file)
    same("the desk follows the page to another port", file.read_text(), "8123\n")
    for told in ("", "127.0.0.1:0", "no such service"):
        control.find_port(("echo", told), file)
    same("and stays there while Docker says nothing", file.read_text(), "8123\n")


def open_tests():
    """The public page needs a permission. Without an answer to that question your own copy comes, and only when neither comes something failed."""
    import control
    real = control.visit
    try:
        for name, comes, end in (("the public page", [""], ""), ("no permission, so your own copy", ["it waits", ""], "[WARN]"), ("nothing opens", ["it waits", "no window"], "[FAILURE]")):
            tried, words = [], io.StringIO()
            control.visit = lambda info, opener, public, patience, comes=comes, tried=tried: tried.append(public) or comes[len(tried) - 1]
            with contextlib.redirect_stdout(words):
                try:
                    control.show({}, "", "https://example.org/")
                except SystemExit as exc:
                    print(exc)
            said = words.getvalue().splitlines()
            same(name, (tried, said[-1].split()[0] if said else ""), (["https://example.org/", ""][:len(comes)], end))
    finally:
        control.visit = real


def stall_tests():
    """A node that is held up: looked at once while it lasts, written down with its cause, and its end as well."""
    import control
    import nodes
    far, said, asked, real = control.Far.__new__(control.Far), [], [], nodes.answer
    far.stall, far.asking, far.list, far.news = {}, set(), [], types.SimpleNamespace(tell=lambda: None)
    far.tell = lambda name, at, source, *more: said.append((name, source, more[2]))
    who = {"name": "opencode", "pid": 5, "n": 117.0}
    nodes.answer = lambda *words, seconds=0: asked.append(words[1:]) or json.dumps({"took": 6.0, "waits": {"cpu": 90}, "found": [{"what": "cpu", "share": 90, "who": [who], "hurt": []}], "screen": {}, "limited": [], "paused": []})
    try:
        for cpu in (10, 39, 60, 55, 30, 25, 15, 10):
            far.pressed("attic", {"cpu": cpu, "io": 3, "memory": 0})
            for _ in range(100):
                if not far.asking:
                    break
                time.sleep(0.02)
            if cpu == 55:
                same("the page hears it", {k: far.stall["attic"][k] for k in ("what", "text", "who")}, {"what": "cpu", "text": "in the last minute programs waited for a processor 55 % of the time", "who": "opencode uses most"})
    finally:
        nodes.answer = real
    same("one look for each time", (asked, far.stall), ([("attic", "stalls", "why")], {}))
    same("its cause and its end are in the history", [(n, s, w in t) for (n, s, t), w in zip(said, ("Used most, in % of one processor: opencode[5] 117", "nothing is held up any more"))] + [len(said)], [("attic", "stall", True)] * 2 + [2])


def opened_tests():
    """How long the picture took to open comes with a picture. A line of its own stopped pages from before that version."""
    import control
    import packets
    look = control.Look.__new__(control.Look)
    heads = [{"n": 1, "rects": [[0, 0, 1, 1, 3, "png"]]}, {"n": 2, "rects": []}, {"n": 3, "rects": [[0, 0, 1, 1, 2, "png"]]}]
    look.op, look.count, look.how, look.news, look.since = "view", collections.Counter(), [], {}, time.monotonic()
    look.steps, look.why = {"signing in": 0.2}, lambda: "end"
    parts = [json.dumps(h).encode() + b"\n" + b"abc"[:sum(r[4] for r in h["rects"])] for h in heads]
    look.line = packets.In(io.BytesIO(b"".join(packets.HEAD.pack(b"\0", n, len(p)) + p for n, p in enumerate(parts, 1))), None)
    lines = [json.loads(p.partition(b"\n")[0]) for p in look.pieces()]
    same("every line has parts of a picture, except the last", ["rects" in line for line in lines], [True, True, True, False])
    same("how long it took comes with the second one", [list(line.get("opened", {})) for line in lines], [[], ["signing in", "the first picture"], [], []])


def sound_tests():
    """Sound with the length ahead of each piece, and without for a page that does not know that. And the node has to hear what arrived: without that it stops
    after a second. The version of 30 Dec 2026 had only been tested with the sound switched off, and no sound got through."""
    import control
    import packets
    told = []
    for name, sound, sent, want in (("packed", "opus", [b"\0\3abc", b"\0\1d"], [b"\0\3abc", b"\0\1d"]), ("as before", "", bytes(3840) + b"x", [bytes(3840)])):
        look = control.Look.__new__(control.Look)
        ssh = b"".join(packets.HEAD.pack(b"\0", n, len(p)) + p for n, p in enumerate(sent, 1)) + b"cut" if sound else sent
        look.op, look.sound, look.count, look.proc, look.holes = "listen", sound, collections.Counter(), types.SimpleNamespace(stdout=io.BytesIO(ssh)), [0, 0]
        look.line, look.name, look.single = packets.In(look.proc.stdout, told.append) if sound else None, "attic", ""
        same(f"sound, {name}", list(look.pieces()), want)
        desk = types.SimpleNamespace(looks={"me": look})
        same("no error", control.Control.do(desk, {"do": "input", "by": "me", "seen": 2, "holes": [3, 90], "events": []}), None)
        same("the page tells how it sounds", look.holes, [3, 90])
    same("the node hears what arrived, through ssh when no packets come", [t["seen"] for t in told], [2])
    same("and the log says it", look.heard(10.0).endswith("It had 3 holes, 90 ms at most"), True)


def going_tests(work):
    """How a view goes, while it is still open: "node picture" listed only those that were over, and a log that was made meanwhile said nothing about it."""
    import audit
    import control
    look = control.Look.__new__(control.Look)
    look.op, look.name, look.count, look.since, look.saved, look.steps = "view", "attic", collections.Counter(pictures=300, bytes=1_250_000), time.monotonic() - 20, 0.0, {"signing in": 0.2}
    look.how, look.still, look.whose, look.single = [{"limit": "way", "flow": 4.0, "way": 20, "changes": 20, "made": 18}] * 20, [2, 300], [0, 0, 1, 1], "ssh alone"
    look.line, look.tell, look.now = types.SimpleNamespace(count=collections.Counter(), next=2), lambda *a: None, work / "now-view-attic.json"
    desk = types.SimpleNamespace(looks={"me": look})
    look.line.tell = lambda told: None
    look.control = ""
    for sharp in (True, True, False, True):
        control.Control.do(desk, {"do": "input", "by": "me", "seen": 2, "sharp": sharp, "took": 6.5, "events": []})
    sizes = [{"limit": "", "flow": 4.0, "way": 20, "film": True, "kind": "vp8", "pack": ms, **more} for ms, more in ((33, {}), (21, {"mid": True}), (23, {"mid": True}), (22, {"mid": True}), (12, {"half": True}))]
    same("what each size of the film took", [w in control.Look.held(sizes) for w in ("with three quarters of the size in 60 %", "with half the size in 20 %", ". To pack one picture took there, in ms: the whole size 33, three quarters 22, half 12.")], [True] * 3)
    same("nothing yet", audit.going("attic", work), [])
    look.save()
    (what, text), = audit.going("attic", work)
    same("a view that is still open", (what, [w in text for w in ("for 20 s", "15.0 pictures/s", "1 time the browser that showed them had no time", "made 75 % of the pictures sharper, in 6.5 ms each")]), ("Now", [True] * 4))
    for why, words in ((31, "switched off, since each took 31 ms here (20 to hand it to the graphics card, 3 to have it drawn, 8 until it was back)"), (-1, "no WebGL 2"), (False, "")):
        control.Control.do(desk, {"do": "input", "by": "me", "seen": 2, "sharp": why, "took": [31, 20, 3], "events": []})
        same("why a film is not made sharper", words in look.seen(20.0) and ("switched" in look.seen(20.0) or "WebGL" in look.seen(20.0)) == bool(words), True)
    kept, look.drawn, look.blunt = look.drawn, [9, 0], 60
    same("too slow the last time", "since each took 60 ms the last time" in look.seen(20.0) and "switched" not in look.seen(20.0), True)
    look.drawn, look.blunt = kept, 0
    look.proc = types.SimpleNamespace(terminate=lambda: None)
    with contextlib.redirect_stdout(io.StringIO()) as said:
        look.end()
    same("the log of the helper has it", "15.0 pictures/s" in said.getvalue(), True)
    same("and when it is over, it is only in the history", audit.going("attic", work), [])


def files_tests(work):
    """An update under a running helper: it notices, and only what it is made of counts."""
    import control
    real, folder = control.HERE, work / "files"
    folder.mkdir()
    for file in real.glob("*.py"):
        (folder / file.name).write_text(file.read_text())
    control.HERE = folder
    try:
        files = control.Files()
        seen = [files.outdated()]
        (folder / "test_nodes.py").write_text("# a test is no part of it")
        seen.append(files.outdated())
        old = (folder / "screen.py").read_text()
        (folder / "screen.py").write_text(old + "# new\n")
        seen += [files.outdated(), files.outdated()]
        (folder / "screen.py").write_text(old)  # the update was taken back
        seen.append(files.outdated())
    finally:
        control.HERE = real
    same("the helper knows that it is outdated", seen, [False, False, True, True, False])


def renewed(run, last):
    """After an update without its last step: the helper is started again with the same key and port, once, and never when none runs."""
    def test(me):
        ask = lambda: subprocess.run([sys.executable, str(HERE / "control.py"), "renew"], env=run.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, check=False).stdout.decode().strip()  # noqa: E731
        card = pathlib.Path(run.env["XDG_RUNTIME_DIR"]) / "xlab/control.json"
        same("nothing to renew", ask(), "the helper runs this version already")
        card.write_text(json.dumps({**me, "version": "an old one"}))
        said, now = ask(), json.loads(card.read_text())
        same("renewed", (said.startswith("[SUCCESS]"), now["port"], now["key"], now["pid"] != me["pid"], last.exists()), (True, me["port"], me["key"], True, False))
        os.kill(now["pid"], 15)
        for _ in range(50):
            if not card.exists():
                break
            time.sleep(0.1)
        same("none runs, so none is started", (ask(), card.exists()), ("the helper is not running, so there is nothing to renew", False))
    return test


def main(folder):
    work = pathlib.Path(folder).resolve()
    entries = entries_of(work)
    entries.mkdir(parents=True)
    port_tests(work)
    browser_tests()
    open_tests()
    stall_tests()
    opened_tests()
    sound_tests()
    going_tests(work)
    files_tests(work)
    (entries / "zz.desktop").write_text("[Desktop Entry]\nType=Application\nName=My setting\nExec=true --x\nCategories=Settings;\n")
    # Nothing of yours: with XDG_CONFIG_HOME left in here, this test signed in to your real nodes, and wrote among your settings.
    env = {**{k: v for k, v in os.environ.items() if k != "DISPLAY" and not k.startswith("XDG_")}, "XDG_RUNTIME_DIR": str(work), "XDG_DATA_HOME": str(work / "data"), "XLAB_HISTORY": str(work / "history.db"),
           "XDG_CONFIG_HOME": str(work / "config"), "XDG_DATA_DIRS": str(work / "none"), "HOME": str(work), "PATH": f"{work}/bin:{os.environ['PATH']}"}
    card, last = work / "xlab/control.json", work / "xlab/control.last"

    def run(test):
        with open(work / "said", "w+") as said, subprocess.Popen([sys.executable, str(HERE / "control.py"), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=said) as proc:
            for _ in range(100):
                if card.exists() and card.read_text().endswith("}"):
                    break
                time.sleep(0.1)
            me = json.loads(card.read_text())
            try:
                test(me)
            finally:
                proc.terminate()
                begun = time.monotonic()
                proc.wait()
            same("it ends at once", time.monotonic() - begun < 2, True)
            same("and without a complaint", (work / "said").read_text(), "")
        same("it tidies up when it ends", card.exists(), False)
        return me["port"], me["key"]
    first = run(lambda me: check(me, card, work))
    last.write_text(json.dumps({"port": first[0], "key": first[1]}))
    same("open pages go on after an update", run(lambda me: same("the old key is read once", last.exists(), False)) == first, True)
    same("but not after you ended it", run(lambda me: None)[1] != first[1], True)
    slow_node(work)
    first = run(busy)
    last.write_text(json.dumps({"port": first[0], "key": first[1]}))
    same("also when it was signing in somewhere", run(lambda me: None) == first, True)
    run.env = env
    run(renewed(run, last))
    print("fine" if not BAD else "; ".join(BAD))
    sys.exit(1 if BAD else 0)


def browser_tests():
    import control
    line = '172.20.0.1 - - [29/Dec/2026:20:20:01 +0000] "GET / HTTP/1.1" 200 1006 "%s" "Mozilla/5.0 (X11; Linux x86_64%s" "-"\n'
    firefox, chrome, edge = "; rv:151.0) Gecko/20100101 Firefox/151.0", ") AppleWebKit/537.36 (KHTML, like Gecko) Chrome/161.0.0.0 Safari/537.36", ") Chrome/161.0.0.0 Safari/537.36 Edg/161.0.0.0"
    log = line % ("-", firefox) + line % ("https://example.github.io/", chrome) + line % ("http://127.0.0.1:8081/", firefox) + line % ("-", edge) + line.replace("GET / ", "GET /assets/a.js ") % ("-", firefox)
    same("who asked for your page; a page that is open already does not count", control.visits(log + '1 - - [x] "GET / HTTP/1.1" 200 5 "-" "curl/8.5.0" "-"'), ["Firefox 151", "Chrome 161", "Edge 161"])
    for names, public, word in (([], True, "choose Allow"), (["Firefox 151"], True, "did not show it"), (["Firefox 151"] * 2, True, "did not reach the helper"), ([], False, "window did not open"), (["Chrome 161"], False, "did not reach the helper")):
        same("it says how far your browser came: " + word, word in control.how_far(names, public), True)


def slow_node(work):
    """A node that answers, but every other sign-in to it takes 5 s."""
    (work / "bin").mkdir()
    (work / "bin/ssh").write_text('#!/bin/sh\ncase "$*" in *" true") exec sleep 5 ;; esac\necho "{}"; exec cat >&2\n')
    (work / "bin/ssh").chmod(0o755)
    (work / "config/xlab").mkdir(parents=True)
    (work / "config/xlab/nodes.json").write_text('[{"name": "far", "address": "192.0.2.9"}]')


def busy(me):
    """Wait until it tests the ways to that node."""
    ask = urllib.request.Request(f"http://127.0.0.1:{me['port']}/state", headers={"Origin": me["page"], "Authorization": "Bearer " + me["key"]})
    for _ in range(100):
        with urllib.request.urlopen(ask, timeout=20) as res:
            if any(n.get("testing") for n in json.loads(res.read())["nodes"]):
                return
        time.sleep(0.1)
    same("it tests the ways to a node", False, True)


def same(name, got, want):
    if got != want:
        BAD.append(f"{name}: got {got!r}, want {want!r}")


def check(me, card, work):
    def call(path, body=None, **change):
        head = {"Origin": me["page"], "Authorization": "Bearer " + me["key"], **change}
        req = urllib.request.Request(f"http://127.0.0.1:{me['port']}{path}", headers={k: v for k, v in head.items() if v},
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def do(**want):
        return call("/do", want)

    same("only you can read the key", oct(card.stat().st_mode & 0o777), "0o600")
    same("your page may look, and this test knows none of your nodes", (call("/state")[0], call("/state")[1]["nodes"]), (200, []))
    for name, change in {"a wrong key": {"Authorization": "Bearer x"}, "no key": {"Authorization": ""}, "the public page": {"Origin": "https://swipswaps.github.io"},
                         "no page at all": {"Origin": ""}, "a name that points here": {"Host": f"evil.example:{me['port']}"}}.items():
        same(name, (call("/state", **change)[0], call("/do", {"do": "run", "command": "touch " + str(work / "bad"), "where": "desktop"}, **change)[0]), (403, 403))
    same("a new code needs the key", call("/code", {}, Authorization="")[0], 403)
    code = call("/code", {})[1]["code"]
    same("no page has used it yet", call("/code", {"waiting": code})[1], {"waiting": True})
    same("a code gives the key", call("/key", {"code": code}, Authorization="")[1].get("key") == me["key"], True)
    same("now one has", call("/code", {"waiting": code})[1], {"waiting": False})
    same("but only once", call("/key", {"code": code}, Authorization="")[0], 400)
    same("and not to another site", call("/key", {"code": call("/code", {})[1]["code"]}, Authorization="", Origin="https://evil.example")[0], 403)

    ask = urllib.request.Request(f"http://127.0.0.1:{me['port']}/tasks?nodes=here", headers={"Origin": me["page"], "Authorization": "Bearer " + me["key"]})
    with subprocess.Popen(["sleep", "60"], start_new_session=True) as child, urllib.request.urlopen(ask, timeout=20) as res:
        rows = {r["pid"]: r for r in json.loads(res.readline())["new"]}
        same("the task manager sees it", rows[child.pid]["name"], "sleep")
        item = f"{child.pid}:{rows[child.pid]['start']}"
        same("the public page cannot end it", call("/do", {"do": "task", "node": "here", "action": "end", "items": [item]}, Origin="https://swipswaps.github.io")[0], 403)
        same("no words where numbers belong", do(do="task", node="here", action="end", items=["1;x"])[0], 400)
        same("it ends", (do(do="task", node="here", action="end", program="sleep", items=[item])[1].get("said"), child.wait(5)), ("sleep: ended", -15))
    def past(ask, **more):
        return call(f"/history?ask={ask}&nodes=here&" + urllib.parse.urlencode(more))
    line = past("timeline")[1]["nodes"]["here"]
    same("what was seen is in the history", (len(line["health"]), 0 <= line["health"][0][1] <= 100), (1, True))
    same("and what you did", [(r["program"], r["text"]) for r in past("messages", level=6, find="you chose")[1]["rows"]], [("sleep", "you chose end: sleep: ended")])
    same("what ran at that moment", past("moment")[1]["nodes"][0]["node"], "here")
    talk = past("links")[1]
    same("who talks to whom", ([k for k in talk], [r for r in talk["links"] if r["node"] != "here"]), (["links", "why"], []))
    same("only questions that it knows", [past("nothing")[0], past("messages", level="x")[0], call("/history?ask=timeline")[0]], [400] * 3)
    same("the history needs the key", (call("/history?ask=timeline&nodes=here", Authorization="")[0], call("/history?ask=timeline&nodes=here", Origin="https://swipswaps.github.io")[0]), (403, 403))
    same("only you can read its file", oct((work / "history.db").stat().st_mode & 0o777), "0o600")
    same("recording can go on without a page", (do(do="record", on=True)[0], call("/state")[1]["recording"], do(do="record", on=False)[0], call("/state")[1]["recording"]), (200, True, 200, False))
    same("and be forgotten", (do(do="forget")[0], past("messages", level=7, find="you chose")[1]["rows"]), (200, []))
    same("the list of processes needs the key", call("/tasks?nodes=here", Authorization="")[0], 403)

    same("your settings are listed", [s["name"] for s in call("/menus")[1]["settings"]], ["My setting"])
    same("the lists need the key", call("/menus", Authorization="")[0], 403)
    before = now = call("/state")[1]
    begun = time.monotonic()
    threading.Timer(1, lambda: (entries_of(work) / "new.desktop").write_text("")).start()
    while now["menus"] == before["menus"] and time.monotonic() - begun < 5:  # something else may have changed as well
        now = call("/state?since=" + now["now"])[1]
    same("the page is told of a change at once", (now["menus"] != before["menus"], 0.8 < time.monotonic() - begun < 5), (True, True))
    same("only your settings start as settings", do(do="setting", command="touch x")[0], 400)
    same("a command runs", do(do="run", where="desktop", command=f"touch '{work}/one' '{work}/two;touch {work}/bad'")[0], 200)
    for _ in range(50):
        if (work / "one").exists():
            break
        time.sleep(0.1)
    same("without a shell", ((work / "one").exists(), (work / "bad").exists()), (True, False))
    for name, want in {"an unknown program": {"do": "run", "command": "no-such-program-x", "where": "try"}, "a bad screen name": {"do": "run", "command": "true", "where": "../x"},
                       "an option as a name": {"do": "run", "command": "true", "where": "--now"}, "a bad size": {"do": "run", "command": "true", "where": "try", "size": "1x1;id"},
                       "an open quote": {"do": "run", "command": "true '", "where": "try"}, "a closed screen": {"do": "tool", "tool": "stop", "screen": "gone"},
                       "a file that is not there": {"do": "open", "file": str(work / "none")}, "a file without its folder": {"do": "open", "file": "one"},
                       "an unknown tool": {"do": "tool", "tool": "build"}, "an unknown action": {"do": "window", "screen": "try", "action": "list"}, "nonsense": {}}.items():
        same("refuses " + name, do(**want)[0], 400)
    same("a list is not a request", call("/do", [1])[0], 400)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
# END test_control.py
