#!/usr/bin/env python3
"""Tests for the helper behind the page's buttons: whom it obeys, and what it refuses. Opens no window.

  python3 scripts/test_control.py FOLDER      FOLDER must be empty; everything is written there
"""
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
BAD = []


def entries_of(work):
    return work / "data/applications"


def main(folder):
    work = pathlib.Path(folder).resolve()
    entries = entries_of(work)
    entries.mkdir(parents=True)
    (entries / "zz.desktop").write_text("[Desktop Entry]\nType=Application\nName=My setting\nExec=true --x\nCategories=Settings;\n")
    env = {**{k: v for k, v in os.environ.items() if k != "DISPLAY"}, "XDG_RUNTIME_DIR": str(work), "XDG_DATA_HOME": str(work / "data"),
           "XDG_DATA_DIRS": str(work / "none"), "HOME": str(work)}
    card, last = work / "xlab/control.json", work / "xlab/control.last"

    def run(test):
        with subprocess.Popen([sys.executable, str(HERE / "control.py"), "serve"], env=env, stdout=subprocess.DEVNULL) as proc:
            for _ in range(100):
                if card.exists() and card.read_text().endswith("}"):
                    break
                time.sleep(0.1)
            me = json.loads(card.read_text())
            try:
                test(me)
            finally:
                proc.terminate()
        same("it tidies up when it ends", card.exists(), False)
        return me["port"], me["key"]
    first = run(lambda me: check(me, card, work))
    last.write_text(json.dumps({"port": first[0], "key": first[1]}))
    same("open pages go on after an update", run(lambda me: same("the old key is read once", last.exists(), False)) == first, True)
    same("but not after you ended it", run(lambda me: None)[1] != first[1], True)
    print("fine" if not BAD else "; ".join(BAD))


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
    same("your page may look", call("/state")[0], 200)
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
    with subprocess.Popen(["sleep", "60"]) as child, urllib.request.urlopen(ask, timeout=20) as res:
        rows = {r["pid"]: r for r in json.loads(res.readline())["new"]}
        same("the task manager sees it", rows[child.pid]["name"], "sleep")
        item = f"{child.pid}:{rows[child.pid]['start']}"
        same("the public page cannot end it", call("/do", {"do": "task", "node": "here", "action": "end", "items": [item]}, Origin="https://swipswaps.github.io")[0], 403)
        same("no words where numbers belong", do(do="task", node="here", action="end", items=["1;x"])[0], 400)
        same("it ends", (do(do="task", node="here", action="end", items=[item])[1].get("said"), child.wait(5)), ("sleep: ended", -15))
    same("the list of processes needs the key", call("/tasks?nodes=here", Authorization="")[0], 403)

    same("your settings are listed", [s["name"] for s in call("/menus")[1]["settings"]], ["My setting"])
    same("the lists need the key", call("/menus", Authorization="")[0], 403)
    before = call("/state")[1]["now"]
    begun = time.monotonic()
    threading.Timer(1, lambda: (entries_of(work) / "new.desktop").write_text("")).start()
    after = call("/state?since=" + before)[1]["now"]
    same("the page is told of a change at once", (before != after, 0.8 < time.monotonic() - begun < 5), (True, True))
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
