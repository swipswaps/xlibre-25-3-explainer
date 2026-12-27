#!/usr/bin/env python3
"""Tests for scripts/nodes.py. A stand-in for ssh runs the command here, through a shell, as sshd does there.

  python3 scripts/test_nodes.py FOLDER      FOLDER must be empty; everything is written there
"""
import contextlib
import io
import json
import os
import pathlib
import shlex
import subprocess
import sys
import zlib

BAD = []
SSH = """#!/bin/bash
printf '%s\\n' "$*" >> "$HOME/asked"
if [ -s "$HOME/fails" ]; then cat "$HOME/fails" >&2; exit 255; fi
exec bash -c "${@: -1}"
"""


def same(name, got, want):
    if got != want:
        BAD.append(f"{name}: got {got!r}, want {want!r}")


def main(folder):
    work = pathlib.Path(folder).resolve()
    (work / "bin").mkdir()
    (work / "bin/ssh").write_text(SSH)
    (work / "bin/ssh").chmod(0o755)
    (work / "data/applications").mkdir(parents=True)
    (work / "data/applications/zz.desktop").write_text("[Desktop Entry]\nType=Application\nName=My program\nExec=true --x\n")
    os.environ.update(HOME=str(work), XDG_CONFIG_HOME=str(work / "config"), XDG_RUNTIME_DIR=str(work), XDG_DATA_HOME=str(work / "data"),
                      XDG_DATA_DIRS=str(work / "none"), PATH=f"{work}/bin:{os.environ['PATH']}")
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import nodes

    def refused(function, *args):
        try:
            function(*args)
        except nodes.Problem as exc:
            return str(exc)
        return ""

    same("a node", nodes.parse("ws24=me@10.0.0.24:22,via=gate"), {"name": "ws24", "user": "me", "address": "10.0.0.24", "port": "22", "via": "gate"})
    for bad in ("x", "x=", "-x=1.2.3.4", "x=-oProxyCommand=id", "x=-l@1.2.3.4", "x=1.2.3.4;id", "x=1.2.3.4 y", "x=1.2.3.4:99999", "x=$(id)", "x=a@b@c"):
        same(f"refuses {bad}", bool(refused(nodes.parse, bad)), True)
    every = nodes.add(["gate=192.0.2.1", "ws24=me@192.0.2.24,via=gate", "me=127.0.0.1"])
    same("the list is private", oct(nodes.FILE.stat().st_mode & 0o777), "0o600")
    same("the same name replaces", len(nodes.add(["WS24=me@192.0.2.24,via=gate"])), 3)
    every = nodes.load()
    same("via must exist", bool(refused(nodes.add, ["a=192.0.2.9,via=nobody"])), True)
    same("this computer is noticed", [nodes.is_here(n) for n in every], [False, True, False])
    far = nodes.find("ws24", every)
    line = nodes.ssh(far, every)
    same("jumps, never asks, never accepts a key", (line[-3:], "BatchMode=yes" in line, "StrictHostKeyChecking=yes" in line), (["-J", "192.0.2.1", "me@192.0.2.24"], True, True))

    lists = json.loads(nodes.ask(far, every, "menus"))
    same("its programs", [p["command"] for p in lists["programs"]], ["true --x"])
    same("not installed there", "not installed there: nope-x" in refused(nodes.ask, far, every, "plan", "nope-x"), True)
    how = nodes.plan("ws24", every, ["true", "a b"])
    same("how to start it there", (how["words"], how["note"]), (["true", "a b"], ""))
    import node_agent
    with open("/proc/self/comm") as f:
        node_agent.ALONE["true"] = (f.read().strip(),)
    same("a copy is open already", node_agent.plan(["true"])["words"][1], f"--user-data-dir={work}/.local/share/xlab/far-true")
    key = work / "key"
    key.write_bytes(b"".join(len(p).to_bytes(2, "big") * (i > 0) + p for i, p in enumerate([b"\xff\xff", b"", b"5", b"MIT-MAGIC-COOKIE-1", b"\x01\xab"])))
    same("the key of a display", [node_agent.key_of(key, n) for n in ("5", "6")], ["01ab", ""])
    same("both ends here", "both are this computer" in refused(nodes.open_window, "me", "here", every, ["true"]), True)
    same("here is taken", "always means this computer" in refused(nodes.parse, "here=192.0.2.9"), True)
    words = ["printf", "%s|", "a b", "$(touch bad)", ";", "touch bad", "'"]
    out = subprocess.run(["bash", "-c", nodes.there(words)], stdout=subprocess.PIPE, cwd=work, text=True, check=True).stdout
    same("words stay words", (out, (work / "bad").exists()), ("a b|$(touch bad)|;|touch bad|'|", False))
    here = nodes.show_here(far, every, "try", ["kate", "a b;id"])
    same("a window from there", (here[1:3], "-Y" in here, "ControlPath=none" in here, shlex.split(here[-1])[:2]), (["run", "try"], True, True, ["sh", "-c"]))

    for text, state in {"@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.": "changed", "No ED25519 host key is known for x and you have requested strict checking.\nHost key verification failed.": "new",
                        "me@x: Permission denied (publickey,password).": "key", "ssh: connect to host x port 22: No route to host": "off", "bash: line 1: python3: command not found": "python", "": "failed"}.items():
        same(f"understands {state}", nodes.why(text)[0], state)
    (work / "from").mkdir()
    (work / "from/a b;x").write_text("hi")
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        nodes.copy("here:from/a b;x", "ws24:data")
    same("a file is copied", ((work / "data/a b;x").read_text(), "was copied from here to ws24" in said.getvalue()), ("hi", True))
    (work / "from/a b;x").write_text("new")
    same("and never replaced", ("is there already" in refused(nodes.copy, "ws24:~/from/a b;x", "here:data"), (work / "data/a b;x").read_text()), (True, "hi"))
    same("no such file", "nope" in refused(nodes.copy, "ws24:nope", "here:data"), True)
    for bad in ("here:/", "here:..", "x", "here:"):
        same(f"does not copy {bad}", bool(refused(nodes.copy, bad, "ws24:data")), True)

    import screen
    old = bytes(200 * 100 * 4)
    new = bytearray(old)
    new[(70 * 200 + 130) * 4] = 255
    parts = screen.changed(old, bytes(new), 200, 100)
    same("only the part that changed", (parts, screen.changed(old, old, 200, 100)), ([[128, 64, 64, 36]], []))
    raw = zlib.decompress(screen.png(screen.cut(bytes(new), 200, parts[0]), 64, 36)[41:-16])
    same("its colours", (len(raw), raw[6 * 193 + 1 + 2 * 3:][:3]), (36 * 193, b"\0\0\xff"))
    same("only the rows asked for", screen.changed(old, bytes(new), 200, 100, 0, 60), [])

    same("changes become rows of squares", screen.bands([(10, 10, 5, 5), (130, 20, 20, 60), (0, 300, 9, 9), (-5, 90, 3, 3)], (200, 270)), [[0, 0, 192, 64], [128, 64, 64, 64]])

    class Fake:  # a desktop of 640 x 256 dots without an X server
        size, dots = (640, 256), bytes(640 * 256 * 4)
        watch, measure, grab = (lambda s: False), (lambda s: s.size), (lambda s: s.dots)
    fake = Fake()
    stream = screen.Stream(fake)
    stream.jpeg = type("Stub", (), {"make": lambda *_: b"rough"})()
    first = stream.pack(stream.look())
    same("the first picture is everything", ([r[0] for r in first], first[0][2]), ([[0, 0, 640, 256]], "jpeg"))
    for _ in range(5):
        stream.head(first)
    same("the brake", (stream.room(), stream.drawn(1), stream.room()), (False, None, True))
    stream.rough = dict.fromkeys(stream.rough, 0.0)
    last = [stream.pack(stream.still(), exact=True) for _ in range(3)]
    same("what stands still becomes exact", ([[r[0] for r in rows] for rows in last], {r[2] for rows in last for r in rows}, stream.rough),
         ([[[0, 0, 640, 64], [0, 64, 640, 64]], [[0, 128, 640, 64], [0, 192, 640, 64]], []], {"png"}, {}))
    fake.dots = b"\1" + fake.dots[1:]
    same("small parts are exact at once", [(r[0], r[2]) for r in stream.pack(stream.look())], [([0, 0, 64, 64], "png")])
    try:
        shot = screen.Jpeg().make(bytearray(fake.dots), 640, [64, 0, 128, 64], 80)
        same("a JPEG picture", (shot[:3], shot[-2:]), (b"\xff\xd8\xff", b"\xff\xd9"))
    except OSError:
        pass  # this computer has another libjpeg, so PNG is used
    dots = bytearray(b"\xc8\x64\x32\0" * (640 * 256))
    try:
        film = screen.Film(640, 256)
        pieces = [film.make(dots, 640, [[64, 64, 256, 128]]) for _ in range(3)]
        same("a film: one whole picture, then only what is new", ([p[0] & 1 for p in pieces], pieces[0][3:6]), ([0, 1, 1], b"\x9d\x01\x2a"))
        for film.quick in (film.quick, None):  # with libyuv, if it is here, and without
            film.take(dots, 640, [64, 64, 256, 128])
            colours = [film.dots[n] for n in (64 * 640 + 64, 640 * 256 + 32 * 320 + 32, 640 * 256 * 5 // 4 + 32 * 320 + 32, 0)]
            same("its colours are right", [abs(a - b) < 2 for a, b in zip(colours, (99, 179, 99, 0))], [True] * 4)
        film.end()
        stream.play(True)
        stream.quality = 80
        same("a quick connection keeps single pictures", stream.pack([[0, 0, 640, 256]])[0][2], "jpeg")
        stream.quality, stream.flow = 50, stream.heavy * 10
        fake.dots = b"\2" * len(fake.dots)
        rows = stream.pack(stream.look())
        same("large moving parts are a film", [(r[0], r[2], bool(r[1])) for r in rows], [([0, 0, 640, 256], "vp8", True)])
        stream.play(False)
        fake.dots = b"\3" * len(fake.dots)
        same("and single pictures without one", [r[2] for r in stream.pack(stream.look())], ["jpeg"])
        stream.best, stream.delay = 0.2, 0.25
        same("a long way alone is no brake", (stream.late() < 0.06, stream.room()), (True, True))
    except OSError:
        pass  # this computer has no libvpx, so there are single pictures only
    (work / "fails").write_text("Host key verification failed.\nREMOTE HOST IDENTIFICATION HAS CHANGED\n")
    same("says it plainly", "nothing was sent" in refused(nodes.ask, far, every, "menus"), True)
    same("a node that others need stays", "reached through gate" in refused(nodes.main, ["remove", "gate"]), True)
    print("fine" if not BAD else "; ".join(BAD))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
# END test_nodes.py
