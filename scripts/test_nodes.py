#!/usr/bin/env python3
"""Tests for scripts/nodes.py. A stand-in for ssh runs the command here, through a shell, as sshd does there.

  python3 scripts/test_nodes.py FOLDER      FOLDER must be empty; everything is written there
"""
import ast
import contextlib
import ctypes
import io
import json
import math
import os
import pathlib
import pty
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import zlib

BAD = []
SSH = """#!/bin/bash
case " $* " in *" -G "*) exit 0 ;; esac
printf '%s\\n' "$*" >> "$HOME/asked"
if [ -s "$HOME/fails" ]; then cat "$HOME/fails" >&2; exit 255; fi
exec bash -c "${@: -1}"
"""


def same(name, got, want):
    if got != want:
        BAD.append(f"{name}: got {got!r}, want {want!r}")


def picture_tests():
    """The live picture on a way that changes: the real decisions, on a made-up way and with a clock of its own, so it takes no time.
    Until 30 Dec 2026 the first two ended with a poor picture that did not recover."""
    import screen
    clock, real = [100.0], screen.time

    def seen(way, seconds, works=0.0):
        """Send 30 whole pictures of 60 kB a second, or a film. WAY(second) says how long it is and how many Mbit/s it takes."""
        still = types.SimpleNamespace(watch=lambda: True, size=(1280, 720))
        stream, begun, free, idle, due, coming = screen.Stream(still), clock[0], 0.0, 0.0, 0.0, []
        stream.size, stream.wanted, stream.heavy, stream.cost, count, late.steps = (1280, 720), True, 60000, 0.012, 0, 0
        while clock[0] < begun + seconds:
            now = clock[0]
            for ready, number, ms in [c for c in coming if c[0] <= now]:
                late.steps += now > begun + 10 and now - stream.times.get(number, (now,))[0] > 0.2
                stream.drawn(number, ms)
            coming = [c for c in coming if c[0] > now]
            size = [0] if stream.doubt() else []
            if not size and now >= due and stream.room():
                film = stream.better()
                stream.heavy, due = 60000 * (0.3 + 0.7 * stream.quality / 80), now + 1 / 30
                size, count = [int(min(stream.rate, stream.most()) * stream.ease() * 125 / 30) if film else int(stream.heavy)], count + (now > begun + seconds - 5)
            for some in size:
                long, mbit = way(now - begun)
                number = stream.head([((0, 0, 1, 1), b"x" * some, "jpeg")] if some else [])["n"]
                free = max(now, free) + (some + 150) * 8 / mbit / 1e6
                idle = max(idle, free + long) + works  # the browser draws one after another
                coming.append((idle + long, number, works * 1000))
            clock[0] += 0.004
        return stream, count / 5
    late = types.SimpleNamespace(steps=0)  # pictures that were on their way for more than 0.2 s, after the first 10 s
    screen.time = types.SimpleNamespace(monotonic=lambda: clock[0])
    try:
        stream, each = seen(lambda s: (0.005, 2), 60)
        same("a narrow way is used well, and nothing stands in a queue there", (each > 27, 1400 < stream.rate < 2100, late.steps < 8), (True, True, True))
        stream = screen.Stream(types.SimpleNamespace(watch=lambda: True, size=(1280, 720)))
        stream.size, stream.full, stream.flow = (1280, 720), 250000.0, 250000.0  # 2 Mbit/s; it was full a moment ago
        stream.rate, stream.best, stream.backed, stream.came, stream.since = 1500, 0.01, clock[0], clock[0], clock[0]
        for _ in range(30):  # a second of pictures that all come in time
            number = stream.head([((0, 0, 1, 1), b"x" * 6000, "vp9")])["n"]
            clock[0] += 1 / 30
            stream.drawn(number)
        same("at most 8 % more in a second", 1.05 < stream.rate / 1500 < 1.09, True)
        stream, each = seen(lambda s: (0.005 + max(0.0, 0.25 - s % 2.5), 3), 60)
        same("a hold-up now and then does not make it narrower", (each > 25, stream.rate > 1700), (True, True))
        for name, way, works in (("a way that becomes longer", lambda s: (0.01 if s < 10 else 0.18, 20), 0), ("a way that was slow for 6 s", lambda s: (0.01, 1.5 if 10 < s < 16 else 20), 0),
                                 ("a slow browser", lambda s: (0.005, 20), 0.03)):
            stream, each = seen(way, 32, works)
            same(f"{name} does not keep the picture poor", (each > 22, stream.rate > 0.95 * stream.top() if stream.playing else stream.quality >= 75, stream.flow * 8 / 1e6 > 4), (True, True, True))
        stream, each = seen(lambda s: (0.005, 20 if s < 10 else 3), 32)
        stream.told, stream.able = 0.0, 8000.0
        same("a way that stays slow gets less, and it comes in time", (each > 22, stream.playing, 1000 < min(stream.rate, stream.most()) < 3400, stream.late() < 0.25, stream.how()["how"]["limit"]), (True, True, True, True, "way"))
    finally:
        screen.time = real


def audit_tests():
    """Why is it slow? Made-up countings with one thing wrong in each, and what the audit has to say then."""
    import audit
    first = {"at": 100.0, "ticks": [0] * 8, "cpu": 0.0, "memory": 0.0, "io": 0.0, "swap": 0, "disks": {"sda": 0}, "hot": 0, "cards": {"wlan0": {"bytes": 0, "wifi": {"sent": 0, "again": 0, "active": 0, "busy": 0}}}}
    wifi = {"point": "ab", "signal": -58.0, "to": 300.0, "from": 270.0, "sent": 9500, "again": 500, "active": 8000, "busy": 2000, "sleeps": False}
    second = {**first, "at": 108.0, "ticks": [1600, 0, 0, 1500, 100, 0, 0, 0], "cpu": 0.8, "io": 0.4, "disks": {"sda": 800}, "cards": {"wlan0": {"bytes": 8_000_000, "wifi": wifi}}}
    whole = {"cores": 4, "load": 1.0, "memory": 40, "swapped": 0, "desk": 3.0, "programs": [["vlc", 90, 200]], "largest": [["vlc", 200]], "lines": []}

    def seen(**more):
        return {**audit.between(first, {**second, **more}), **whole}
    good = seen()
    same("what the kernel counted", (good["cpu"], good["waits"], good["disk"], good["cards"]["wlan0"]), (50, {"cpu": 10, "memory": 0, "io": 5}, 10, {"mbit": 8.0, "wifi": {"point": "ab", "signal": -58.0, "to": 300.0, "from": 270.0, "sleeps": False, "again": 5, "air": 25}}))
    same("nothing wrong", audit.short("attic", good), [])
    fine = {"kind": "the usual address", "used": True, "mbit": 60.0, "direct": True, "empty": {"lost": 0, "ms": 4.0, "most": 9.0}, "full": {"lost": 0, "ms": 30.0, "most": 50.0}}
    here = {**good, "cards": {}}
    same("a good way", audit.reasons("attic", here, good, [fine]), [])
    for name, row, ways, word in (
            ("too much to compute", {**good, "waits": {"cpu": 61}, "cpu": 97}, [fine], "too much to compute"), ("no memory", {**good, "waits": {"memory": 30}}, [fine], "short of memory"),
            ("a flooded journal", {**good, "lines": [["chatty", 400]]}, [fine], "chatty writes 400 lines a second"), ("this desk", {**good, "desk": 80.0}, [fine], "this desk itself"), ("too hot", {**good, "hot": 9}, [fine], "too hot"),
            ("weak Wi-Fi", {**good, "cards": {"wlan0": {"mbit": 1, "wifi": {**wifi, "signal": -79.0}}}}, [fine], "only weakly (-79 dBm)"),
            ("a narrow way", good, [{**fine, "mbit": 4.0}], "carries only 4.0"), ("a wider way", good, [{**fine, "mbit": 4.0}, {"kind": "Wi-Fi", "used": False, "mbit": 30.0, "next": True}], "the live picture takes that one"),
            ("a wider way that drops out", good, [{**fine, "mbit": 4.0}, {"kind": "Wi-Fi", "used": False, "mbit": 30.0, "next": False}], "does not take that one"), ("packets get lost", good, [{**fine, "empty": {"lost": 17, "ms": 4.0, "most": 9.0}}], "17 of 100"),
            ("a card that sleeps", {**good, "cards": {"wlan0": {"mbit": 1, "wifi": {**wifi, "again": 5, "air": 20, "sleeps": True}}}}, [{**fine, "empty": {"lost": 0, "ms": 5.0, "most": 190.0}}], "saves power"), ("sent again", good, [{**fine, "tcp": {"sent": 1000.0, "again": 60.0}}], "6 %"),
            ("slow Wi-Fi here, while full", good, [{**fine, "here": {"wlan1": {"from": 54.0, "to": 12.0}}}], "wlan1 of this computer only agreed on 54"), ("slow Wi-Fi there, while full", good, [{**fine, "tcp": {"cards": {"wlan0": {"to": 48.0, "signal": -70.0}}}}], "wlan0 of attic only agreed on 48 Mbit/s with its access point (-70 dBm)"),
            ("a card that does nothing may be at a low speed", {**good, "cards": {"wlan0": {"mbit": 0, "wifi": {**wifi, "to": 12.0, "signal": -75.0}}}}, [{**fine, "here": {"wlan1": {"from": 400.0, "to": 12.0}}}], "only weakly"), ("through another node", good, [{**fine, "relay": "gate"}], "through gate now")):
        said = audit.reasons("attic", here, row, ways)
        same(name, (len(said), word in said[0] if said else said), (1, True))
    slow = {"wlan1": {"from": 54.0, "to": 48.0}}
    old = {**good, "cards": {"wlan1": {"mbit": 1, "wifi": {"old": "In the router, switch WMM on"}}}}
    same("why its speed is an old one", "switch WMM on" in audit.reasons("attic", old, good, [{**fine, "here": slow}])[0], True)
    link, able = "\tsignal: -51 dBm\n\trx bitrate: 54.0 MBit/s\n\ttx bitrate: 48.0 MBit/s\n", "\t\tHT20/HT40\n\tVHT Capabilities (0x1):\n"
    same("the reason for old speeds", [w in audit.old_speeds(*words) for *words, w in ((link, "WMM/WME:\tyes", able, "", "could do Wi-Fi 5"), (link, "WMM/WME:\tno", able, "", "without WMM"), (link, "", able, "wlan1: WEP/TKIP use, limiting to legacy", "WEP or TKIP"), (link, "", "Band 1:\n", "", "before Wi-Fi 4"))]
         + [audit.old_speeds(link.replace("54.0 MBit/s", "144.4 MBit/s MCS 15"), "", able, ""), audit.old_speeds("", "", "", "")], [True] * 4 + ["", ""])
    way = lambda mbit, cards=slow: {**fine, "mbit": mbit, "here": {**cards, "wlan9": {"from": 866.0}}, "door": next(iter(cards))}  # noqa: E731
    said = audit.common({"attic": [way(2.8), way(3.7)], "shed": [way(1.8), {"kind": "x", "used": False}]})
    same("what all slow ways share", ("All 3 ways to 2 nodes carry only 1.8 to 3.7" in said, "wlan1" in said), (True, True))
    same("no such thing", [audit.common(r) for r in ({}, {"attic": [way(2.8)]}, {"attic": [way(2.8)], "shed": [way(40.0)]}, {"attic": [way(2.8)], "shed": [way(2.0, {"wlan2": {"from": 54.0}})]}, {"attic": [way(2.8)], "shed": [way(2.0, {"wlan1": {"from": 300.0}})]})], [""] * 5)
    same("an hour ago", [w in " ".join(audit.reasons("attic", here, good, [fine], None, {"lost": 1, "worst": [0, 30], "through": {"gate": 40}})) for w in ("through gate for 40 min", "30 % in the hour")], [True, True])
    same("through the air twice", "twice" in audit.reasons("attic", good, good, [fine])[0], True)
    same("what ping says", (audit.pinged("64 bytes from x: icmp_seq=1 ttl=64 time=3.10 ms\n64 bytes from x: icmp_seq=2 ttl=64 time=9.00 ms\n64 bytes from x: icmp_seq=3 ttl=64 time=4.00 ms\n4 packets transmitted, 3 received, 25% packet loss, time 3003ms\n"), audit.pinged("")), ({"lost": 25, "ms": 4.0, "most": 9.0}, {}))
    same("no address and no name of a network is told", any(w in audit.told("attic", good) for w in ("ab", "10.")), False)


def circle_tests(nodes, work):
    """Two nodes that are both to be reached through the other one: never saved, never followed when it is saved already, and healed."""
    import control
    import paths
    pair = [{"name": "one", "address": "192.0.2.31"}, {"name": "two", "address": "192.0.2.32"}]
    kept, real, now = nodes.FILE.read_text(), paths.alias, int(time.time())
    paths.alias = lambda name, port: name
    try:
        nodes.save(pair)
        choice = {}
        for n in pair:
            paths.learn(n, [{"address": "198.51.100." + n["address"][-2:], "card": "w", "kind": "Wi-Fi"}])
        for n in pair:  # both searches list their ways while the other node is still reached directly
            choice[n["name"]] = next(w for w in paths.ways(n, pair) if w["hops"] == 2)["key"]
        said = [paths.settle(n, [{"key": "", "ok": False, "why": "off", "at": now}, {"key": choice[n["name"]], "ok": True, "ms": 9, "at": now}], choice[n["name"]]) for n in pair]
        same("only one of two nodes goes through the other", ([bool(s) for s in said], [paths.now(n) for n in pair]), ([True, False], ["192.0.2.31 via two", ""]))
        saved = json.loads(paths.FILE.read_text())
        for n in pair:
            saved[n["name"]]["now"] = choice[n["name"]]
        paths.FILE.write_text(json.dumps(saved))
        paths.seen["stamp"] = None
        same("a circle that was saved is not followed", ([paths.now(n) for n in pair], paths.view(pair[0], pair)["now"], len(nodes.ssh(pair[0], pair)) > 5), (["", ""], "", True))
        with paths.changing(pair[0]):
            pass
        same("and is gone after the next change", [json.loads(paths.FILE.read_text())[n["name"]]["now"] for n in pair], ["", ""])
        line = nodes.ssh(pair[0], pair, way=choice["one"], past=("two",))
        same("not back through the one that is on its way", [w for w in line if w.startswith("ProxyCommand=")], [])
        round_ = [{**pair[0], "via": "two"}, {**pair[1], "via": "one"}]
        try:
            said = str(nodes.ssh(round_[0], round_))
        except nodes.Problem as problem:
            said = str(problem)
        same("a list with a circle says so", said, "one would be reached through itself: one via two via one")
        # Only the way through the other node worked. Was this computer cut off for a moment? Then the direct way is well again.
        tested, proved = paths.test, paths.prove
        try:
            for well, want in ((True, ""), (False, choice["one"])):
                paths.test = lambda *_, **__: ([{"key": "", "ok": False, "why": "off", "at": now}, {"key": choice["one"], "ok": True, "ms": 9, "at": now}], choice["one"])
                paths.prove = lambda *_, well=well: {"ok": well, "ms": 5, "why": "off"}
                paths.recover(pair[0], pair, patient=False)
                same(f"asked once more: {well}", paths.now(pair[0]), want)
        finally:
            paths.test, paths.prove = tested, proved
        # A fault of this program ends one attempt, not the thread that asks this node again and again.
        desk = types.SimpleNamespace(rows={}, procs={"two": None}, moved=set(), next={}, list=pair, WAIT={}, news=types.SimpleNamespace(tell=lambda: None), found=lambda _: None)
        real_agent, nodes.agent = nodes.agent, lambda *_, **__: 1 / 0
        try:
            with contextlib.redirect_stderr(io.StringIO()) as err:
                control.Far.follow(desk, pair[1])
        finally:
            nodes.agent = real_agent
        same("a fault is said, and the node is asked again", (desk.rows["two"]["state"], "ZeroDivisionError" in desk.rows["two"]["why"], "two" in desk.procs, "two" in desk.next, "Traceback" in err.getvalue()), ("failed", True, False, True, True))
    finally:
        paths.alias = real
        nodes.FILE.write_text(kept)
        paths.FILE.unlink(missing_ok=True)


def past_tests(work):
    """What the history says about the last 24 hours."""
    import audit
    import history
    store, now = history.History(work / "past.db"), time.time()
    for minute in range(120):
        store.ways([("attic", "", 20, 18 if minute < 60 else 20, 14.0, 1)], at=now - 7200 + 60 * minute)
    for ago, text, level in ((7000, "attic is now reached by 192.0.2.24 via gate (the usual address, through gate), because x", 4), (5500, "attic is now reached by its usual address, because it answered 3 times in a row", 5), (90000, "attic is now reached by 192.0.2.24 via gate, because x", 4)):
        store.tell("attic", now - ago, "way", "connections", 0, text, level)
    p = audit.past("attic", file=work / "past.db")
    same("the last 24 hours", (p["minutes"], p["lost"], p["ms"], p["changes"], p["through"]), (120, 5, 14.0, 2, {"gate": 25}))
    same("in words, without an address", ("5 % got lost" in audit.in_words(p), "through gate for 25 min" in audit.in_words(p), "192." in audit.in_words(p)), (True, True, False))
    store.tell("attic", now - 60, "view", "live picture", 0, "you looked at this desktop for 30 s, 28.0 pictures/s", 6)
    for ago, card, step in ((2 * 86400, "wlan0", 5), (60, "wlan0", 1), (60, "wlan1", 5)):
        store.cards("here", [{"card": card, "step": step, "state": "", "signal": -40}], at=now - ago)
    store.connect(now - 60, [{"node": "here", "name": "ssh", "run": "", "other": "attic", "oname": "sshd", "orun": "", "port": 22, "up": 10, "down": 250000, "rtt": 5, "again": 0, "n": 1}])
    told = audit.pictures("attic", "attic", file=work / "past.db")
    same("the live picture lately, and what was different before", [any(re.search(w, line) for line in told) for w in (r"for 30 s, 28.0 pictures", r"carried, in Mbit/s: \d+ \w+ 2\.0$", r"ms, \d+ % lost", r"wlan0 of this computer was connected: .* 100 % \(-40 dBm\), .* 0 %\. Not since", r"wlan1 of .* 100 % \(-40 dBm\)$")], [True] * 5)
    same("nothing recorded, or no history", ("nothing was measured" in audit.in_words(audit.past("cellar", file=work / "past.db")), "cannot be read" in audit.in_words(audit.past("attic", file=work / "none.db"))), (True, True))


def gpu_tests(work):
    """The graphics card from a made-up /proc: two moments, one second apart."""
    import gpu_use
    now = [0]

    def client(pid, name, number, engines, driver="i915", more=""):
        for folder in ("fd", "fdinfo"):
            (work / f"proc/{pid}/{folder}").mkdir(parents=True, exist_ok=True)
        if not (work / f"proc/{pid}/fd/{name}").is_symlink():
            (work / f"proc/{pid}/fd/{name}").symlink_to("/dev/dri/renderD128")
        lines = "".join(f"drm-engine-{k}:\t{v} ns\n" for k, v in engines.items())
        (work / f"proc/{pid}/fdinfo/{name}").write_text(f"pos:\t0\ndrm-driver:\t{driver}\ndrm-client-id:\t{number}\ndrm-pdev:\t0000:00:02.0\n{lines}{more}")

    def moment(render, video):
        client(10, 5, 1, {"render": render, "video": 0, "video-enhance": 0}, more="drm-resident-system0:\t2048 KiB\ndrm-resident-stolen-system0:\t0\ndrm-shared-system0:\t0\ndrm-shared-stolen-system0:\t0\n")
        client(10, 6, 1, {"render": render, "video": 0, "video-enhance": 0})  # the same client again, but the text was cut short
        client(11, 5, 2, {"render": 0, "video": video}, more="drm-resident-system0:\t1 MiB\ndrm-shared-system0:\t1 MiB\n")
        client(12, 5, 3, {})  # generation 7 names no engines
        client(13, 5, 4, {"gfx": render}, "amdgpu", "drm-memory-vram:\t512 KiB\ndrm-memory-gtt:\t512 KiB\n")
        client(14, 5, 5, {}, "xe", f"drm-cycles-rcs:\t{render // 1000000}\ndrm-total-cycles-rcs:\t{now[0] // 500000}\n")
        for pid in (20, 21, 22):
            client(pid, 5, 6 if pid < 22 else 7, {"render": render})
        client(23, 5, 7, {"render": render})
    use, starts = gpu_use.Use(str(work / "proc"), clock=lambda: now[0]), {p: 1 for p in (10, 11, 12, 13, 14, 20, 21, 22, 23, 99)}
    group = {**{p: p for p in starts}, 21: 20}
    moment(1000, 0)
    first = use.sample(starts, group)
    now[0] = 1000000000
    moment(250001000, 500000000)
    rows = use.sample(starts, group)
    # The order in which a file system names files differs from computer to computer, and must not matter.
    turned = gpu_use.Use(str(work / "proc"), clock=lambda: now[0])
    listed = os.listdir
    os.listdir = lambda path: sorted(listed(path), reverse=True)
    try:
        same("whatever the order of the files", {p: r["bytes"] for p, r in turned.sample(starts, group).items()}, {p: r["bytes"] for p, r in rows.items()})
    finally:
        os.listdir = listed
    load = {p: r["load"] and {k: round(v) for k, v in r["load"].items() if v} for p, r in rows.items()}
    same("load needs two moments", {r["load"] and 1 for r in first.values()}, {None})
    same("load of each engine", (load[10], load[11], load[13], load[14]), ({"3d": 25}, {"video": 50}, {"3d": 25}, {"3d": 12}))
    same("no count is unknown, not 0", load[12], None)
    same("one client, one program, counted once", (load[20], 21 in rows), ({"3d": 25}, False))
    same("one client, two programs: nobody knows whose", (load[22], load[23]), (None, None))
    same("bytes, and whether they are its own", [(rows[p]["bytes"], rows[p]["exact"]) for p in (10, 11, 13)], [(2 << 20, True), (1 << 20, False), (1 << 20, False)])
    same("not yours to see", use.hidden(), {99})
    now[0] += 1000000000
    same("a number that is used again starts anew", use.sample({**starts, 10: 2}, group)[10]["load"] is not None, True)


    steady = [(s, 100 + s) for s in range(0, 121, 2)]
    same("growing all the time", gpu_use.growth(steady), (82, 82))
    same("not one jump, not too soon, not shrinking", [gpu_use.growth(r) for r in ([(s, 100 if s < 50 else 300) for s in range(0, 121, 2)], steady[:20], [(s, 300 - s) for s, _ in steady])], [None] * 3)


def history_tests(work):
    """Messages as journalctl gives them, and a history of made-up moments."""
    import history
    import messages

    def line(n, text, level="4", **more):
        return json.dumps({"__CURSOR": f"c{n}", "__REALTIME_TIMESTAMP": str((1000 + n) * 1000000), "PRIORITY": level, "SYSLOG_IDENTIFIER": "disk", "_PID": "7", "MESSAGE": text, **more}).encode()
    odd = 'said "\u00fc" <b>\n  second line'
    said = messages.Said.read(messages.Said.__new__(messages.Said), [line(1, odd), line(2, [104, 105, 255]), b"{cut", b"-- No entries --", b"Hint: You are", b"   not seeing all"])
    same("word for word", [m["text"] for m in said], [odd, "hi\ufffd", "Hint: You are\nnot seeing all"])
    same("a long one says that it is cut", messages.cut("x" * 17000)[-28:], "[cut here: 1000 more letters]"[-28:])
    backward = messages.together([messages.from_journal(line(n, "again", _PID=str(n))) for n in (5, 4, 3)])[0]
    same("the newest first makes no difference", (backward["at"], backward["last"], backward["pid"], messages.often({"at": 0, "last": 90, "times": 10})), (1003.0, 1005.0, 5, ", about every 10 s"))
    same("long texts are asked for whole", "--all" in messages.journal(), True)
    # A number of lines beside a date makes journalctl read the whole journal: see messages.journal. "-n all" is no number. With --reverse it begins at the newest, and all
    # warnings of all programs are never few.
    wrong = [f"{file.name}: {row.strip()[:80]}" for file in sorted(pathlib.Path(__file__).parent.glob("*.*")) if file.suffix in (".py", ".sh") and not file.name.startswith("test_") for row in file.read_text().splitlines()
             if re.search(r"journal(ctl|\()", row) and re.search(r"--since|-S\b", row) and re.search(r"[\" ]-n[\", ]+\d", row.split(" | ")[0]) and "--reverse" not in row]
    same("no number of lines beside a date", wrong, [])
    # A search in the journal waits for everybody else, and what the kernel still has in its own memory needs no disk at all.
    asked = []

    def says(code):
        return lambda *argv: asked.append(argv[0]) or ((code, "") if argv[0] == "dmesg" and code else (0, "[1.0] sda: error, dev sda\n[2.0] all is well"))
    same("the kernel's own memory first", (messages.kernel(says(0), "error, dev "), asked), ("[1.0] sda: error, dev sda", ["dmesg"]))
    asked.clear()
    same("else the journal, and gently", (messages.kernel(says(1), "error, dev "), asked[1] in ("ionice", "nice", "journalctl")), ("[1.0] sda: error, dev sda", True))
    same("the disk only when nobody else needs it", [w in messages.gently("journalctl") for w in ("ionice", "nice")], [bool(shutil.which(w)) for w in ("ionice", "nice")])
    same("alike", messages.alike("unit a.service: restart 512, pid 0x7f, id deadbeef01") == messages.alike("unit a.service: restart 9, pid 0x1, id 0123456789"), True)
    twice = messages.together([messages.from_journal(line(n, "again")) for n in (3, 5)])
    same("the same words are one row", (len(twice), twice[0]["times"], twice[0]["at"], twice[0]["last"]), (1, 2, 1003.0, 1005.0))
    log = work / "some.log"
    log.write_text("old\n")
    file = messages.File(log)
    with open(log, "a") as f:
        f.write("(xfwm4:41): Gtk-WARNING **: no theme\nit failed\nhalf")
    same("a program's file", [(m["who"], m["pid"], m["level"], m["text"]) for m in file.news()], [("xfwm4", 41, 3 if messages.BAD.search("no theme") else 4, "(xfwm4:41): Gtk-WARNING **: no theme"), ("some", 0, 3, "it failed")])
    log.write_text("new\n")
    same("a file that begins again", [m["text"] for m in file.news()], ["new"])

    hidden = messages.from_journal(line(6, "Error: stepping, database is locked (5)", "6"))
    same("an error that was sent as information", (hidden["level"], hidden["guess"]), (3, 6))
    same("but not each text with that word", [messages.from_journal(line(6, t, "6"))["level"] for t in ("0 errors", "error: none", "Errors: 0", "terrible", "no error here", "app: fatal: gone")], [6, 6, 6, 6, 6, 3])
    same("a level that was given stays", [messages.from_journal(line(6, "Error: x", n))["level"] for n in "247"], [2, 4, 7])

    store = history.History(work / "history.db")
    whole = {"cpu": 50, "cores": 4, "load": 1, "used": 2000, "total": 8000, "swap": 0, "gpu": {"busy": None, "awake": None}}

    def rows(cpu, mem=100):
        return {7: {"pid": 7, "start": 70, "group": 7, "name": "disk", "command": "disk -v", "user": "me", "cpu": cpu, "mem": mem, "gpu": -1}, 8: {"pid": 8, "start": 71, "group": 7, "name": "part", "command": "", "user": "me", "cpu": 10, "mem": 0, "gpu": 0}}
    later = {**rows(20), 9: {"pid": 9, "start": 90, "group": 9, "name": "late", "command": "late --x", "user": "me", "cpu": 0, "mem": 1, "gpu": 0}}
    restart = [messages.from_journal(line(n, f"restart {n}", "3")) for n in (10, 11, 12)]
    for at, now, more in ((1000, rows(20), {"said": twice}), (1002, rows(40), {"said": twice}), (1010, rows(20), {}), (1012, later, {"said": restart}), (1024, later, {}), (1030, rows(20), {})):
        store.add("attic", {"all": whole, **more}, now, now=at)
    got = store.messages(["attic"], 0, 2000)["rows"]
    same("alike in one row, the newest shown, nothing twice", [(r["text"], r["times"], r["program"], r["last"]) for r in got], [("restart 12", 3, "disk", 1012.0), ("again", 2, "disk", 1005.0)])
    same("or each by itself", len(store.messages(["attic"], 0, 2000, group=False)["rows"]), 4)
    same("found by words, never as SQL", [len(store.messages(["attic"], 0, 2000, find=f)["rows"]) for f in ("RESTART disk", "' OR 1=1 --", "%")], [1, 0, 0])
    same("starts and ends", [r["text"] for r in store.messages(["attic"], 0, 2000, level=6, find="late")["rows"]], ["late ended", "late started: late --x"])
    then = store.moment(["attic"], 1003)[0]
    same("a moment, with its unknown card", (then["at"], then["gpu"], [(p["name"], p["cpu"], p["mem"], p["gpu"], p["parts"]) for p in then["programs"]]), (1000, None, [("disk", 30.0, 100, None, 2)]))
    same("nothing where nothing was recorded", store.moment(["attic"], 1500), [])
    line2 = store.timeline(["attic"], 1000, 1100)
    same("parts of the time", ([h[0] for h in line2["nodes"]["attic"]["health"]], line2["nodes"]["attic"]["said"][:2]), ([0, 1, 2, 3], [[0, 0, 2, 0], [1, 3, 0, 1]]))
    same("the busiest", [(r["name"], r["peak"]) for r in store.busiest(["attic"], 1000, 1100)], [("disk", 40.0)])
    same("once all is read again, for texts that came without words", (store.since("attic"), store.messages(["attic"], 0, 2000)["rows"]), (0, []))
    store.say("attic", [*twice, *restart], rows(1))
    same("then from where to go on", store.since("attic"), 1012)
    same("the most work and memory, the first of equals", [(p["what"], p["at"], p["value"]) for p in store.peaks(["attic"], 1000, 1100)], [("cpu", 1000, 50.0), ("mem", 1000, 2000)])
    same("compared with the time before", [r["before"] for r in store.busiest(["attic"], 1020, 1031) if r["name"] == "disk"], [40.0])
    talk = {"node": "attic", "name": "a", "run": "1:1", "other": "shed", "oname": "b", "orun": "2:2", "port": 80, "up": 100, "down": 10, "rtt": 1.5, "again": 0, "n": 1}
    store.connect(1000, [talk])
    store.connect(1010, [{**talk, "up": 300}, {**talk, "other": "", "oname": "the Internet", "orun": "", "port": 0}])
    same("connections on average", [(r["name"], r["other"], r["up"]) for r in store.links(["attic", "shed"], 990, 1020)], [("a", "shed", 200), ("a", "", 50)])
    same("only between the nodes that were asked for", [r["other"] for r in store.links(["attic"], 990, 1020)], [""])
    same("errors belong to the one that said them", [(r["run"], r["bad"], r["odd"]) for r in store.recent("attic", 1100)], [("7:70", 3, 2)])
    store.add("attic", {"all": {**whole, "begun": 2000, "hertz": 100}, "said": [{**messages.from_journal(line(900, "of an earlier process")), "last": 1900.0}]}, rows(1), now=2010)
    same("not to a later one with its number", store.messages(["attic"], 1800, 2100)["rows"][0]["program"], "")
    with store.db:
        store.db.execute("DELETE FROM health WHERE at > 2000")
        store.db.execute("DELETE FROM message WHERE last > 1800")
        store.tidy(1020 + history.KEEP)
    loops = history.History(work / "loops.db")
    came = [messages.from_journal(line(n, f"New session {n} from 192.0.2.7 port {n}", "6", SYSLOG_IDENTIFIER="sshd", UNIT="sshd.service")) for n in range(100, 200, 10)]
    came += [messages.from_journal(line(n, "it broke", "3", UNIT="a.service")) for n in range(102, 152, 10)] + [messages.from_journal(line(n, f"a.service: restart {n}", "6", SYSLOG_IDENTIFIER="systemd", UNIT="a.service")) for n in range(101, 161, 10)]
    came += [messages.from_journal(line(n, "seldom", "2", UNIT="b.service")) for n in (104, 114)]
    with loops.db:
        loops.say("attic", came, {})
    loops.connect(1100, [{**talk, "node": "shed", "name": "watch", "other": "attic", "oname": "sshd", "port": 22}])
    again = loops.repeats(["attic"], 1000, 1200, {"192.0.2.7": "shed", "192.0.2.77": "barn", "192.0.2.1": "attic"})["rows"]
    same("again and again: errors first, one row for a service", [(r["unit"], r["who"], r["n"], r["kinds"], r["level"], sum(r["parts"])) for r in again], [("a.service", "disk, systemd", 11, 2, 3, 11), ("sshd.service", "sshd", 10, 1, 6, 10)])
    same("the node behind an address", ([r["from"] for r in again], [c["name"] for c in again[1]["callers"]]), ([[], ["shed"]], ["watch"]))
    loops.connect(1105, [{**talk, "up": 0, "down": 0}])
    same("a quiet connection is not written each time", loops.ask("SELECT count(*) AS n FROM link")[0]["n"], 1)
    for at in range(3600, 14400, 600):  # three full hours
        loops.nodes.clear()
        loops.add("attic", {"all": whole}, rows(at / 600, at // 100), now=at)
    spans = [(3000, 14400), (4000, 13000), (7200, 10799), (7000, 7300), (3600, 14399)]
    slow = [loops.busiest(["attic"], *s) for s in spans]
    with loops.db:
        loops.sums(14500)
        loops.db.execute("UPDATE sample SET cpu = 0 WHERE at BETWEEN 7200 AND 10799")  # so that it shows which of the two is asked
    same("the sums of full hours say the same", [loops.busiest(["attic"], *s) for s in spans[:3] + spans[4:]], slow[:3] + slow[4:])
    same("old ones go", (len(store.ask("SELECT at FROM health")), len(store.messages(["attic"], 0, 2000, level=7, group=False)["rows"])), (2, 1))


def link_tests():
    """Two ends of one connection, as ss tells them on two nodes; and how they are brought together."""
    import threading

    import control
    import links
    text = ("0 0 10.0.0.1:50000 10.0.0.2:22 timer:(keepalive,1min,0) uid:1000 ino:11 sk:1 <-> ts rto:212 rtt:1.5/0.7 bytes_sent:{0} bytes_acked:9 bytes_received:50 retrans:0/2\n"
            "0 0 [::ffff:10.0.0.1]:8000 [::ffff:10.0.0.2]:41000 ino:12 sk:2 <-> bytes_sent:5\n0 0 127.0.0.1:1 127.0.0.1:2 ino:13 sk:3\nnonsense\n0 0 10.0.0.1:50001 93.184.216.34:443 uid:1000 ino:14 sk:4 <-> bytes_sent:{0} bytes_received:7\n")
    here = links.Links()
    here.sorted(links.parse(text.format(1000)), {11: 7, 14: 8}, {8000}, 100.0)
    one = here.sorted(links.parse(text.format(3000)), {11: 7, 14: 8}, {8000}, 102.0)
    same("rates, and what is kept", ([(r["key"], r["pid"], r["called"], r["port"], r["up"], r["rtt"]) for r in one["near"]], one["far"]),
         ([("10.0.0.1 50000 10.0.0.2 22", 7, False, 22, 1000, 1.5), ("10.0.0.1 8000 10.0.0.2 41000", 0, True, 8000, 0, None)], [[8, 0, 1000, 0, 1]]))
    there = links.Links().sorted(links.parse("0 0 10.0.0.2:22 10.0.0.1:50000 ino:21 <-> x\n0 0 10.0.0.2:41000 10.0.0.1:8000 uid:1000 ino:22 <-> x\n0 0 10.0.0.2:22 10.0.0.9:1 ino:23 <-> x\n"), {22: 9}, {22}, 1.0)

    def feed(name, net, *rows):
        out = control.Feed.__new__(control.Feed)
        out.name, out.net, out.whole, out.rows = name, net, {"cpu": 1}, {p: {"pid": p, "start": p * 10, "group": p, "name": n, "comm": n} for p, n in rows}
        return out
    feeds = control.Feeds.__new__(control.Feeds)
    feeds.lock, feeds.all = threading.RLock(), {"a": feed("a", one, (7, "ssh"), (8, "web")), "b": feed("b", there, (3, "sshd"), (9, "curl"))}
    known = control.socket.getservbyport
    control.socket.getservbyport = lambda port, _: {22: "ssh", 8000: "irdmi"}[port]  # the list of names differs between computers
    try:
        found = {(r["node"], r["name"], r["run"], r["other"], r["oname"], r["orun"], r["port"]) for r in feeds.links()["links"]}
    finally:
        control.socket.getservbyport = known
    same("both ends of a connection", found, {("a", "ssh", "7:70", "b", "sshd", "3:30", 22), ("b", "curl", "9:90", "a", "a program of root (irdmi)", "", 8000),
                                              ("a", "web", "8:80", "", "the Internet", "", 0), ("b", "sshd", "3:30", "", "other devices", "", 22)})


def asleep(*pids):
    """Wait until these programs do nothing. Right after its start one still computes, and on a busy computer that takes a moment."""
    import tasks
    until = time.monotonic() + 10
    while any(tasks.stat_of(p)[0][0] != "S" for p in pids) and time.monotonic() < until:
        time.sleep(0.02)


def task_tests(nodes, far, every):
    import tasks
    same("a name with spaces in one word", tasks.title("npm exec playwr", ["npm exec playwright test"]), "npm exec playwright test")
    same("odd names in stat", tasks.title("python3", ["python3", "/x/a b.py", "-v"]), "a b.py (python3)")
    old = {1: {"start": 1, "comm": "a", "pid": 1, "cpu": 0}, 2: {"start": 1, "comm": "b", "pid": 2, "cpu": 0}, 3: {"start": 1, "comm": "c", "pid": 3, "cpu": 0}}
    new = {1: {**old[1], "cpu": 5}, 2: old[2], 4: {**old[1], "pid": 4}}
    same("only what changed is sent", tasks.news(old, new), {"new": [new[4]], "set": [{"pid": 1, "cpu": 5}], "gone": [3]})
    with subprocess.Popen(["sleep", "50"], start_new_session=True) as child, subprocess.Popen(["sleep", "50"], start_new_session=True) as other:
        asleep(child.pid, other.pid)
        table = tasks.Table()
        row = table.read()[child.pid]
        same("a process", (row["name"], row["mine"], row["needed"], row["state"]), ("sleep", True, False, "S"))
        for moment in range(0, 200, 2):  # a program of two processes; one takes more and more
            rows = {5: {"group": 5, "start": 1, "mem": 50, "grew": 0}, 6: {"group": 5, "start": 2, "mem": moment, "grew": 0}}
            table.grown(rows, moment)
        same("a program that grows", (rows[5]["grew"][0] > 100, rows[6]["grew"]), (True, 0))
        for _ in range(tasks.LOOK * 2):
            quiet = table.read()[child.pid]
        same("a sleeping process that is looked at less often stays complete", {k: quiet[k] for k in ("name", "mem", "gpu")}, {k: row[k] for k in ("name", "mem", "gpu")})
        me = table.read()[os.getpid()]
        same("this program itself is needed", me["needed"], True)

        def try_act(*words):
            try:
                return nodes.ask(far, every, "tasks", "act", *words).strip()
            except nodes.Problem as exc:
                return "no: " + str(exc)
        same("another process with that number is left alone", ("has ended already" in try_act("force", f"{child.pid}:1"), child.poll()), (True, None))
        same("process 1 is left alone", "no: " in try_act("end", "1"), True)
        same("an unknown action", "no: " in try_act("stop", str(child.pid)), True)
        start = str(tasks.begun_at(child.pid))
        try_act("pause", f"{child.pid}:{start}")
        same("paused", tasks.stat_of(child.pid)[0][0], "T")
        try_act("slower", f"{child.pid}:{start}")
        same("slower", os.getpriority(os.PRIO_PROCESS, child.pid), 10)
        same("a paused one can be ended", (try_act("end", f"{child.pid}:{start}"), child.wait(5)), ("sleep: ended", -15))
        same("by force", (try_act("force", f"{other.pid}:{tasks.begun_at(other.pid)}"), other.wait(5)), ("sleep: ended by force", -9))


def stall_tests(nodes, work):
    """What holds a node up: who is named, what counts as a proof, and that nobody stays paused."""
    import screen
    import stalls
    import tasks

    def row(pid, name, cpu=0.0, mem=5, group=None, **more):
        return {"pid": pid, "start": 1, "name": name, "user": "me", "mine": True, "needed": False, "group": group or pid, "cpu": cpu, "mem": mem, "state": "S", **more}
    rows = {5: row(5, "opencode", 90.0), 6: row(6, "node", 30.0, group=5), 7: row(7, "Xorg", 9.0, needed=True), 8: row(8, "backup", 1.0, user="root", mine=False), 9: row(9, "firefox", 20.0, 900), 10: row(10, "this task manager", 50.0)}
    zero, none = {"late": 0, "faults": 0, "read": 0, "wrote": 0}, {"late": 0, "faults": 0, "read": None, "wrote": None}
    first = {(p, 1): none if p == 8 else zero for p in rows}
    second = {**first, (9, 1): {"late": 3e9, "faults": 400, "read": 12e6, "wrote": 6e6}}
    drives = stalls.disks_between({"sda": (0, 0, 0, 0)}, {"sda": (660, 11880, 54120, 5940)}, 6, {"sda": 3}, str(work / "none"))
    found = stalls.judge(6, {"cpu": 89, "io": 66, "memory": 3}, rows, first, second, {8: ["folio_wait_bit", "jbd2_log_wait_commit", "folio_wait_bit"], 9: [""]}, 4, [("/system.slice/backup.service", 0.9, 0.0)], {8: ("system", "backup.service")}, drives, [("btrfs-transaction", 3)])
    cpu, disk = found
    same("who uses the processor, and all that belongs to a program together", [(w["name"], w["n"], w["items"]) for w in cpu["who"]][:2], [("opencode", 120.0, ["5:1", "6:1"]), ("firefox", 20.0, ["9:1"])])
    same("who waited for a processor", [(w["name"], w["n"]) for w in cpu["hurt"]], [("firefox", 50.0)])
    same("who used the disk, and who stood still for it", ([(w["name"], w["n"]) for w in disk["who"]], [(w["name"], w["n"], w["calls"], w["mine"]) for w in disk["hurt"]]), ([("firefox", 3.0)], [("backup", 75.0, "a piece of a file from the disk", False), ("firefox", 25.0, "", True)]))
    words = stalls.in_words(disk)
    same("in words", [w in words for w in ("backup.service 0.9 read", "sda was busy 99 % of the time with 110 requests a second of 9 kB, 1 MB/s; each took 82 ms", "3 requests failed", "btrfs-transaction 75 %")], [True] * 4)
    same("what the kernel says about a disk", stalls.failed("I/O error, dev sda, sector 5 op 0x0:(READ)\ncritical medium error, dev sda, sector 5\nI/O error, dev sdb, sector 1\n"), {"sda": 2, "sdb": 1})
    same("nothing wrong", stalls.told({"took": 6.0, "waits": {"cpu": 2}, "found": [], "screen": {}, "limited": [], "paused": []}, "attic"), ["attic, 6.0 s. Something waited for: a processor 2 %", "Nothing held it up in these seconds."])
    same("standby and a lock", [w in " ".join(stalls.told({"took": 6.0, "waits": {}, "found": [], "screen": {"standby": True, "front": "tty1"}, "limited": [], "paused": []}, "attic")) for w in ("standby", "tty1")], [True, True])
    for name, before, without, after, proven, word in (("a cause", 90, 20, 88, True, "Proven"), ("it stayed away", 90, 20, 22, False, "changed by itself"), ("not it", 90, 86, 91, False, "look at the next one"), ("nothing to prove", 3, 2, 4, False, "nothing to prove"), ("a little less is no proof", 90, 78, 91, False, "Not proven")):
        said = stalls.verdict("x", {"cpu": before}, {"cpu": without}, {"cpu": after})
        same(name, (said["proven"], word in said["text"]), (proven, True))
    both = stalls.verdict("x", {"cpu": 80, "io": 40}, {"cpu": 79, "io": 2}, {"cpu": 82, "io": 38})
    same("a cause of one of two", (both["kinds"], "a processor" in both["text"], "the disk" in both["text"]), (["io"], False, True))
    same("its paused programs, each once", stalls.paused({5: row(5, "a", state="T"), 6: row(6, "a", state="T"), 7: row(7, "b"), 8: row(8, "c", state="T", mine=False)}), [{"name": "a", "pid": 5, "start": 1, "items": ["5:1", "6:1"]}])
    state = lambda pid: tasks.stat_of(pid)[0][0]  # noqa: E731
    # A program that reads the keys of a terminal is never stopped with a signal: its shell would take the terminal back, and "Prove it" on
    # such a program left it stopped, as was found on 30 Dec 2026.
    pid, keys = pty.fork()
    if not pid:
        os.execvp("sleep", ["sleep", "50"])
    asked, real = [], (tasks.bus, tasks.frozen, tasks.place_of)
    try:
        until = time.monotonic() + 10
        while not tasks.in_terminal([pid]) and time.monotonic() < until:
            time.sleep(0.02)
        with subprocess.Popen(["sleep", "50"], stdin=subprocess.DEVNULL, start_new_session=True) as other:
            same("which one reads the keys of a terminal", (tasks.in_terminal([pid]), tasks.in_terminal([other.pid])), (True, False))
            other.kill()
        me, held = f"{pid}:{tasks.begun_at(pid)}", []
        unit = f"xlab-limit-{pid}-{tasks.begun_at(pid)}.scope"

        def bus(*words):
            asked.append(words[-2:] if words[0] == "systemctl" else words[6:8])
            held[:] = [1] if "freeze" in words else []
            return 0, ""
        tasks.bus, tasks.frozen, tasks.place_of = bus, lambda p: unit if held else "", lambda p: "/app.slice/" + (unit if asked else "session.scope")
        same("it is held without a signal", (tasks.act("pause", [me]), state(pid), asked), ("sleep: paused", "S", [("StartTransientUnit", "ssa(sv)a(sa(sv))"), ("freeze", unit)]))
        same("and goes on", (tasks.act("continue", [me]), asked[2:], held), ("sleep: running again", [("thaw", unit)], []))
        asked.clear()
        proof = stalls.prove([me], measure=lambda: {"cpu": 5 if held else 90})
        same("the proof does the same", (proof["proven"], [a[0] for a in asked], state(pid)), (True, ["StartTransientUnit", "freeze", "thaw", "freeze", "thaw"], "S"))
        tasks.bus, tasks.place_of = lambda *words: (1, "no such bus"), lambda p: "/session.scope"
        said = []
        for thing in (lambda: tasks.act("pause", [me]), lambda: stalls.prove([me], measure=lambda: {})):
            try:
                said.append(thing())
            except SystemExit as exc:
                said.append(str(exc))
        same("where that is not possible, nothing is done to it", (["take that terminal away" in s and "no such bus" in s for s in said], state(pid)), ([True, True], "S"))
    finally:
        tasks.bus, tasks.frozen, tasks.place_of = real
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        os.close(keys)
    same("this desk's own programs are named", [tasks.title("python3", ["python3", "-c", nodes.PROGRAM, "99", op]) for op in ("view", "listen", "speed")] + [tasks.title("python3", ["python3", "-c", "print()", "99", "view"])], ["this desk: live picture", "this desk: sound", "this desk: speed", "python3"])
    # What a program uses the disk for, from the names of its threads; and which files.
    read = lambda n: {"threads": {str(os.getpid()): (n, 0), "999999999": (n // 2, n // 2)}}  # noqa: E731
    mine = pathlib.Path("/proc/self/comm").read_text().strip()
    pathlib.Path("/proc/self/comm").write_text("Cache2 I/O")
    # Who started it, if that was another computer. A script that is called ssh stands for the real one.
    with tempfile.TemporaryDirectory(dir=work) as place:
        fake = pathlib.Path(place, "ssh")
        fake.write_text("#!/bin/sh\nsleep 20; true\n")
        fake.chmod(0o755)
        one, two = (subprocess.Popen([str(fake), "me@attic", f"printf x; journalctl -k {place}"], env={**os.environ, "SSH_CONNECTION": "192.0.2.7 50000 192.0.2.9 22"}, start_new_session=True) for _ in range(2))
        try:
            until, rows = time.monotonic() + 10, {}
            while time.monotonic() < until and not {one.pid, two.pid} <= {p for p, r in rows.items() if r["comm"] == "ssh"}:
                rows = tasks.Table().read()
            known = stalls.origin(rows[one.pid], rows)
            same("it came in through ssh, twice at once", (known["from"], known["runs"], known["since"] < 30), ("192.0.2.7", 2, True))
            who = stalls.calls(f"journalctl -k {place}", 5)
            same("and there it is this program", (who["name"], who["after"] < 5), ("this task manager", True))
            same("nobody", stalls.calls("a program that nobody has run anywhere", 1), {})
        finally:
            for proc in (one, two):
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait()
    asked = {"what": "io", "who": [{"name": "journalctl", "pid": 5, "n": 3.7, "for": [], "by": "bash", "as": "journalctl -k", "from": "192.0.2.7", "runs": 2, "since": 14}]}
    same("the name of a node, not its address", [stalls.begun(stalls.named({"found": [asked]}, names)["found"][0]["who"][0]) for names in ({"192.0.2.7": "shed"},)],
         ["journalctl [5] was started by bash, which came from shed through ssh, as: journalctl -k. 2 of it run at the same time. It has run for 14 s"])
    same("one that is not known stays without its address", stalls.named({"found": [{"who": [{"from": "192.0.2.8"}]}]}, {})["found"][0]["who"][0]["from"], "another computer")
    # A service of the system works because others ask it. "ss" says who is connected; a name is there only for your own programs.
    lines = ("u_str ESTAB 0 0 /run/cups/cups.sock 71 * 72\nu_str ESTAB 0 0 * 72 * 71 users:((\"python3\",pid=5,fd=3))\nu_str ESTAB 0 0 /run/cups/cups.sock 73 * 74\n"
             "u_str ESTAB 0 0 * 75 * 76 users:((\"firefox\",pid=9,fd=8))\nu_str ESTAB 0 0 /run/dbus/x 76 * 75\n")
    same("who asks a service", stalls.askers("cupsd", {5: {"name": "asker.py (python3)"}}, 3, 0, lambda: lines), [("a program of the system", 3), ("asker.py (python3)", 3)])
    lines = "u_str ESTAB 0 0 /run/dbus/x 76 * 75\ntcp ESTAB 0 0 127.0.0.1:40000 127.0.0.1:631 users:((\"atril\",pid=9,fd=8))\ntcp ESTAB 0 0 127.0.0.1:631 127.0.0.1:40000\n"
    same("or over the network; nobody; and nobody knows", (stalls.askers("cupsd", {}, 2, 0, lambda: lines), stalls.askers("upowerd", {}, 2, 0, lambda: lines), stalls.askers("cupsd", {}, 2, 0, lambda: "")), ([("atril", 2)], [], None))
    lonely = {"what": "cpu", "share": 60, "who": [{"name": "cupsd", "pid": 7, "n": 28.0, "asked": []}], "hurt": []}
    same("then it keeps itself busy", ["Nobody was connected to cupsd" in stalls.in_words({**lonely, "who": [{**lonely["who"][0], "asked": a}]}) for a in ([], None)], [True, False])
    busy = {"what": "cpu", "share": 60, "who": [{"name": "cupsd", "pid": 7, "n": 28.0, "asked": [("a program", 9)], "about": stalls.IDLE["cupsd"]}], "hurt": []}
    same("and what helps", [w in stalls.in_words(busy) for w in ("Connected to cupsd", "a program (9 of 12 looks)", "systemctl restart cups")], [True] * 3)
    # What a graphics card can unpack, as the kernel of an AMD card and the driver say it, and what follows from that.
    import films
    said = bytearray(8 * 24)
    for kind, wide in ((3, 4096), (4, 4096), (7, 0)):
        struct.pack_into("=2I", said, 24 * kind, bool(wide), wide)
    same("what the card can", films.caps(bytes(said)), {"H.264": 4096, "HEVC": 4096})
    same("what its driver can", (films.driver("", "print('libva info: 1'); print('[[7, 19, 17, 99], \"Mesa\"]'); print('libva info: 2')"), films.driver("", "import sys; sys.exit('libva says: no')")), ((["H.264", "HEVC", "VP9"], "Mesa", ""), ([], "", "libva says: no")))
    card = {"id": "1002:98e4", "in": "amdgpu", "chip": {"H.264": 4096, "HEVC": 4096}, "driver": [], "name": "Mesa", "why": ""}
    for name, more, there, words, not_words in (("driver without H.264", {}, [], ["leaves out H.264 and HEVC", "rpmfusion-free-release", "mesa-va-drivers-freeworld libavcodec-freeworld", "cannot unpack AV1 and VP9", "node film attic h264"], ["Card and driver are fine"]),
                                                ("RPM Fusion is there", {}, ["rpmfusion-free-release"], ["sudo dnf install mesa-va-drivers-freeworld"], ["rpmfusion-free-release"]),
                                                ("all is there", {"driver": ["H.264", "HEVC", "VP9", "AV1"], "chip": None, "in": "i915"}, None, ["about:support"], ["h264", "sudo"]),
                                                ("it was too busy to answer", {"why": films.LATE}, list(films.WANTED), ["is not known", "node why attic"], ["restart", "sudo", "h264"])):
        text = "\n".join(films.told({"cards": [{**card, **more}], "packages": there}, "attic"))
        same(name, ([w for w in words if w not in text], [w for w in not_words if w in text]), ([], []))
    same("a driver that does not answer in time", films.driver("", "import time; time.sleep(9)", 0.5), ([], "", films.LATE))
    fine = {"cards": [{**card, "driver": ["H.264", "HEVC"]}], "packages": list(films.WANTED)}
    for name, fox, words in (("the card does it", {"cpu": 48, "card": 28, "asks": True, "next": True}, ["told to ask for H.264 instead\n", "48 % of one processor", "So it is used"]),
                             ("the film came in VP9", {"cpu": 130, "card": 0, "asks": False, "next": True}, ["from its next start on", "a kind that the card cannot unpack"]),
                             ("no film", {"cpu": 2, "card": 0, "asks": False, "next": False}, ["node film attic h264", "no film seems to play"])):
        text = "\n".join(films.told({**fine, "firefox": {"runs": True, "tells": True, **fox}}, "attic"))
        same(name, [w for w in words if w not in text], [])
    # Firefox is told by a file in its profile, and what somebody else wrote there stays.
    home, there = work / "foxhome", work / "foxhome/.config/mozilla/firefox/one"
    there.mkdir(parents=True)
    (work / "foxhome/.mozilla/firefox/old").mkdir(parents=True)
    for folder, age in ((there, 5), (work / "foxhome/.mozilla/firefox/old", 500)):
        (folder / "prefs.js").write_text("")
        os.utime(folder / "prefs.js", (time.time() - age,) * 2)
    same("the profile that was used last", films.profile([], home), there)
    (there / "user.js").write_text('user_pref("yours", 1);')
    can = [(["H.264"], "Mesa", "")]
    films.switch(True, there, can)
    films.switch(True, there, can)
    same("told once, and yours is still there", ((there / "user.js").read_text().count("\n"), (there / "user.js").read_text().startswith('user_pref("yours", 1);\n'), films.told_so(there, "user.js"), len(list(there.glob("user.js.bak.*")))), (3, True, True, 1))
    films.switch(False, there)
    same("taken back", (films.told_so(there, "user.js"), (there / "user.js").read_text().count(", true);")), (False, 2))
    before = (there / "user.js").read_text()
    for name, can, words in (("no card for it", [([], "", "")], "would not help"), ("not known", [([], "", films.LATE)], films.LATE)):
        try:
            films.switch(True, there, can)
            said = "it was changed"
        except SystemExit as no:
            said = str(no)
        same(name, (words in said, (there / "user.js").read_text() == before), (True, True))
    same("no card", "no graphics card" in films.told({"cards": [], "packages": None}, "attic")[0], True)
    # How long nothing changed on a screen, by the X server's own clock, although this program read of it only later.
    desk, now = screen.Screen.__new__(screen.Screen), time.monotonic()
    desk.armed = now - 1.0
    same("nothing changed for 0.4 s, and it was read 0.6 s later", abs(desk.between(round((now - 0.6) * 1000) & 0xFFFFFFFF) - 400) < 60, True)
    same("another clock: then when it was read", abs(desk.between(5) - 1000) < 100, True)
    # What a program uses the processor for, by the names of its threads. This one is called like the thread of Firefox that unpacks videos.
    stop, ids = threading.Event(), []

    def film():
        ids.append(str(threading.get_native_id()))
        with open(f"/proc/self/task/{ids[0]}/comm", "w") as f:
            f.write("MediaPD~oder #2")
        stop.wait(20)
    threading.Thread(target=film, daemon=True).start()
    while not ids or tasks_name(ids[0]) != "MediaPD~oder #2":
        time.sleep(0.01)
    me = (os.getpid(), 1)
    does = stalls.works({me[0]}, {me: {"runs": {ids[0]: 10**9}}, (7, 1): {"runs": {"7": 0}}}, {me: {"runs": {ids[0]: 6 * 10**9, str(me[0]): 6 * 10**8}}, (7, 1): {"runs": {"7": 9 * 10**9}}}, 6)
    stop.set()
    same("what the processor is used for", does, [("unpacking video", 83), ("other things", 10)])
    same("a film without the graphics card, only where that is known", [stalls.by_hand({"does": does, "card": card}) for card in ({"gfx": 20}, {"gfx": 20, "dec": 9}, {"render": 4, "video": 30}, {}, None)], [True, False, False, False, False])
    same("in words", stalls.spent({"name": "firefox", "does": does, "card": {"gfx": 20}, "hand": True}),
         "firefox used it for: unpacking video 83 %, other things 10 %. The graphics card worked for it meanwhile: drawing 20 %. So it unpacks the film with the processor, and the graphics card, which may be able to do that, does not help")
    same("what the disk is used for", stalls.purposes({os.getpid()}, {(os.getpid(), 1): read(0), (7, 1): read(0)}, {(os.getpid(), 1): read(12_000_000), (7, 1): read(5_000_000)}, 6), [("its cache of web pages (Cache2 I/O)", 2.0), ("a thread that has ended", 2.0)])
    pathlib.Path("/proc/self/comm").write_text(mine)
    (work / "film").write_bytes(bytes(3_000_000))
    with open(work / "film", "rb") as film:
        threading.Timer(0.2, lambda: film.read(2_000_000)).start()
        same("which file it goes through", [f for f, n in stalls.files({os.getpid()}, 0.6) if n > 1], ["~/film"])
    same("what can be typed next", (stalls.steps({"found": found, "screen": {"standby": True}}, "attic"), stalls.steps({"found": [], "screen": {}}, "attic")),
         (["To have that proven (opencode and firefox: 4 s paused, then on as before): scripts/xlab.sh node prove attic", "To switch its monitor on: scripts/xlab.sh node wake attic"], []))
    same("not what belongs to others or to your session", [p["name"] for p in stalls.suspects({"found": [{"who": [{**row(7, "Xorg"), "needed": True}, {**row(8, "backup"), "mine": False}, {**row(9, "firefox"), "n": 10}]}, {"who": [{**row(9, "firefox"), "n": 9}]}, {"who": []}]})], ["firefox"])
    same("and the next one if it uses nearly as much", [[p["name"] for p in stalls.suspects({"found": [{"who": [{**row(9, "firefox"), "n": 164}, {**row(5, "opencode"), "n": n}]}]})] for n in (111, 12)], [["firefox", "opencode"], ["firefox"]])
    same("a hard disk at its limit", "about the most that a hard disk can do" in stalls.drive({"name": "sda", "model": "", "kind": "hard disk", "busy": 94, "each": 9.1, "times": 198, "size": 10, "moved": 2.1, "failed": 0}), True)
    with subprocess.Popen(["sleep", "50"], start_new_session=True) as child:
        asleep(child.pid)
        me, saw = f"{child.pid}:{tasks.begun_at(child.pid)}", []
        code = ("import stalls, sys, tasks, json\nshares, saw = [90, 10, 90], []\ndef measure():\n    import time; time.sleep(0.1); saw.append(tasks.stat_of(int(sys.argv[1].split(':')[0]))[0][0]); return {'cpu': shares[len(saw) - 1]}\n"
                "r = stalls.prove(sys.argv[1:], measure=measure); print(json.dumps([r['proven'], saw]))")
        done = subprocess.run([sys.executable, "-c", code, me], cwd=nodes.HERE, stdout=subprocess.PIPE, timeout=30, check=False)
        same("it is paused only in the middle", json.loads(done.stdout or "0"), [True, ["S", "T", "S"]])
        with subprocess.Popen([sys.executable, str(nodes.HERE / "stalls.py"), "prove", me], stdout=subprocess.PIPE) as prover:
            until = time.monotonic() + 15
            while state(child.pid) != "T" and time.monotonic() < until:
                time.sleep(0.05)
            saw.append(state(child.pid))
            prover.kill()  # by force, in the worst moment
            prover.wait()
            time.sleep(0.5)
            saw.append(state(child.pid))
        same("it goes on even when the experiment is killed", saw, ["T", "S"])
        child.kill()
    for name, pid, word in (("what your session needs is not paused", os.getpid(), "running, so it is not paused"), ("one that has ended", 0, "does not run any more")):
        try:
            stalls.prove([f"{pid or 999999999}:{tasks.begun_at(pid) if pid else 5}"], measure=lambda: {})
            said = "done"
        except SystemExit as exc:
            said = str(exc)
        same(name, word in said, True)
    # A program whose other processes do not notice that the first one has ended, and one that has opened another program.
    (work / "forks").write_text("import os, time\nfor _ in range(2):\n    if not os.fork():\n        break\ntime.sleep(60)\n")
    (work / "opens").write_text(f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, {str(work / 'forks')!r}])\ntime.sleep(60)\n")

    def running(name):
        out = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            with contextlib.suppress(OSError):
                if str(work / name).encode() in pathlib.Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0") and state(int(pid)) != "Z":
                    out.append(int(pid))
        return sorted(out)

    def until(name, count):
        end = time.monotonic() + 10
        while len(running(name)) != count and time.monotonic() < end:
            time.sleep(0.05)
        return running(name)

    def do(*words):
        done = subprocess.run([sys.executable, str(nodes.HERE / "tasks.py"), "act", *words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, check=False)
        return done.stdout.decode().strip()
    # It is started by a shell that has ended, as from a menu: so it is the first process of a program of its own.
    subprocess.run(["sh", "-c", '"$@" </dev/null >/dev/null 2>&1 &', "sh", sys.executable, str(work / "opens")], start_new_session=True, check=True)
    old, opener = until("forks", 3), until("opens", 1)
    said = do("end", *(f"{p}:{tasks.begun_at(p)}" for p in opener))
    same("what a program has opened is left alone", (said.endswith("ended"), running("opens"), running("forks")), (True, [], old))
    said = do("restart", f"{old[0]}:{tasks.begun_at(old[0])}")
    new = until("forks", 3)
    same("started again, and not twice", (said, len(new), set(old) & set(new)), ("forks (python3): was started again. 2 of its processes had to be asked as well", 3, set()))
    same("ended with all its processes", ("ended. 2 of its processes" in do("end", f"{new[0]}:{tasks.begun_at(new[0])}"), running("forks")), (True, []))
    # It ends so quickly that it is gone before the second signal: no error, and its other processes are asked all the same.
    sent, real = [], tasks.signal.pidfd_send_signal

    def send(handle, what):
        sent.append(what)
        if what == signal.SIGCONT:
            raise ProcessLookupError
    tasks.signal.pidfd_send_signal = send
    try:
        tasks.ask_to_end(3)
    finally:
        tasks.signal.pidfd_send_signal = real
    same("gone before the second signal", sent, [signal.SIGTERM, signal.SIGCONT])
    # On GitHub this test runs inside a service, and so does what it starts: until 30 Dec 2026 that was taken for the service itself.
    asked, real = [], (tasks.place_of, tasks.bus)
    try:
        for place, first, want in (("/user.slice/user@7.service/app.slice/desk.service", "7", "desk.service"), ("/user.slice/user@7.service/app.slice/desk.service", "6", ""), ("/system.slice/runner.service", "6", ""),
                                   ("/system.slice/web.service", "7", "web.service"), ("/user.slice/user-7.slice/session-2.scope", "7", ""), ("/user.slice/user-7.slice/user@7.service", "7", "")):
            tasks.place_of, tasks.bus = lambda _, place=place: place, lambda *words, first=first: asked.append(words) or (0, first)
            same(f"process 7 in {place} with {first} as its first", tasks.service_of(7), want)
    finally:
        tasks.place_of, tasks.bus = real
    same("your services are asked of your systemd", ["--user" in words for words in asked], [True, True, False, False])
    # Files that change under a running helper: it goes on sending what belongs together.
    (work / "copy").mkdir()
    for file in nodes.HERE.glob("*.py"):
        (work / "copy" / file.name).write_text(file.read_text())
    code = ("import nodes, pathlib\nold = nodes.bundle('health')\n(pathlib.Path(nodes.HERE) / 'node_agent.py').write_text('import something_new')\n(pathlib.Path(nodes.HERE) / 'tasks.py').unlink()\nprint(nodes.bundle('health') == old, len(nodes.bundle('view')) > 9000)")
    done = subprocess.run([sys.executable, "-c", code], cwd=work / "copy", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, check=False)
    same("an update does not change what a running helper sends", done.stdout.decode().strip(), "True True")
    # Only what an operation needs is sent, and that is enough for it.
    same("what each needs", [nodes.needs(op) for op in ("view", "windows", "menus")] + [nodes.needs("health") == nodes.PARTS], [("packets", "screen", "node_agent"), ("close_windows", "windows", "node_agent"), ("host_probe", "menus", "node_agent"), True])
    # Read from the code and not tried out: that would open the real desktop of whoever runs this, and listen to its sound.
    tree = ast.parse((nodes.HERE / "node_agent.py").read_text())
    known = {a.asname or a.name: a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name in nodes.PARTS}
    parts = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}

    def uses(some, seen):
        """Which modules these lines need, also through other functions of the same file."""
        out = set()
        for n in (n for s in some for n in ast.walk(s)):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in known:
                out.add(known[n.value.id])
            elif isinstance(n, ast.Name) and n.id in parts and n.id not in seen:
                out |= uses([parts[n.id]], seen | {n.id})
        return out
    branches = {op: n.body for n in ast.walk(parts["main"]) if isinstance(n, ast.If) for op in {c.value for c in ast.walk(n.test) if isinstance(c, ast.Constant)} & set(nodes.STARTS_IN)}
    same("every one of them was found", sorted(branches), sorted(nodes.STARTS_IN))
    same("all that each needs is sent along", {op: missing for op, body in branches.items() if (missing := uses(body, {"main"}) - set(nodes.needs(op)))}, {})
    text = nodes.plain(("node_agent",)).decode()
    same("what is left out is there by name, and nothing else", (text.count("not sent along"), "import stalls" in text), (len(nodes.PARTS) - 1, True))
    # Sound: no more than a second of it is ever on its way, and packed it is small.
    flow, went = screen.Flow(), []
    for n in range(200):  # the way stands still from the start until piece 100, then all that was sent arrives
        if n >= 100:
            flow.told({"seen": flow.sent})
        went.append(flow.may())
    same("a way that stands still gets one second of sound, and then what is new", (sum(went[:100]), went[50:101], all(went[100:])), (51, [True] + [False] * 49 + [True], True))
    flow.told({})
    flow.told({"seen": None})
    same("no number changes nothing", flow.seen, flow.sent - 1)
    try:
        opus = screen.Opus()
        wave = b"".join(int(9000 * math.sin(2 * math.pi * 440 * n / 48000)).to_bytes(2, "little", signed=True) * 2 for n in range(960 * 10))
        sizes = [len(opus.pack(wave[n * 3840:(n + 1) * 3840])) for n in range(10)]
        same("20 ms of sound are packed into less than a tenth", all(3 <= s < 384 for s in sizes), True)
    except OSError:
        pass  # this computer has no libopus, so the sound is not packed, and the page says so
    # The made-up video of "node try": always whole, and something new in every picture.
    video, seen = screen.Trial((640, 480)), []
    for n in range(3):
        video.begun = time.monotonic() - n / 30 - 0.01
        seen.append(bytes(video.grab()))
    same("a made-up video", ({len(s) for s in seen}, len(set(seen)), video.measure(), screen.Stream(video).damage), ({640 * 480 * 4}, 3, (640, 480), 0))
    even = nodes.Even()
    shown = [even.plan(n * 33, n * 33 + (400 if 100 < n < 110 else 50)) for n in range(300)]
    same("evened out as the page does it: one stop, then none", sum(b - a > 100 for a, b in zip(shown, shown[1:])), 1)
    # Half the size, when a whole film does not fit.
    data = bytearray(b"".join(bytes([x, y, 7, 255]) for y in range(8) for x in range(16)))
    small = screen.smaller(data, 16, [4, 2, 8, 4])
    same("every second dot", (small[1:], bytes(small[0][:8]), bytes(small[0][16:20])), ((4, 2), bytes([4, 2, 7, 255, 6, 2, 7, 255]), bytes([4, 4, 7, 255])))
    if screen.shrinker():
        quick = screen.smaller(data, 16, [4, 2, 8, 4], screen.shrinker())
        same("the same with libyuv", (quick[1:], max(abs(a - b) for a, b in zip(quick[0], small[0])) <= 2), ((4, 2), True))
    clock, real = [100.0], screen.time
    screen.time = types.SimpleNamespace(monotonic=lambda: clock[0])
    try:
        stream = screen.Stream(types.SimpleNamespace(watch=lambda: True, size=(1280, 720)))
        stream.size, stream.kinds, seen = (1280, 720), ["vp9", "vp8"], []
        for moment, rate, cost, pieces in ((100, 200, 0.01, 1), (103, 900, 0.01, 90), (106, 420, 0.01, 90), (112, 900, 0.01, 90), (118, 350, 0.01, 90), (124, 900, 0.01, 90), (130, 900, 0.04, 90), (140, 1200, 0.02, 90), (150, 1500, 0.02, 90), (160, 1000, 0.02, 90)):
            clock[0], stream.rate, stream.cost, stream.pieces, stream.flow = moment, rate, cost, pieces, 1e6
            seen.append(stream.form(921600))
        whole, half, other, least = ("vp9", False), ("vp9", True), ("vp8", False), ("vp8", True)
        same("the kind and the size of a film follow the way and the computer, and no to and fro", seen, [half, half, half, whole, whole, whole, half, half, other, other])
        # Even half the size takes too long, or the whole one of VP8: what needs least of the processor, for a minute.
        seen = []
        for moment, rate, cost, pieces in ((170, 800, 0.02, 90), (180, 800, 0.03, 90), (200, 1500, 0.02, 90), (230, 800, 0.02, 90), (250, 800, 0.02, 90), (260, 1500, 0.02, 90), (270, 1500, 0.03, 90), (271, 1500, 0.03, 90)):
            clock[0], stream.rate, stream.cost, stream.pieces = moment, rate, cost, pieces
            seen.append(stream.form(921600))
        same("a crowded computer makes the cheapest film, and tries the better one again", seen, [half, least, other, least, half, other, other, other if stream.shrink else half])
        # Only the processor is too slow for the whole size: three quarters, until that takes too long as well. Where the way is too narrow, half.
        if stream.shrink:
            sizes = [stream.mid]
            for moment, rate, cost, pieces in ((280, 1500, 0.025, 90), (290, 1500, 0.036, 90), (291, 1500, 0.036, 90), (304, 1500, 0.02, 90), (306, 1500, 0.02, 90), (315, 1500, 0.02, 90), (340, 1500, 0.02, 90), (346, 1500, 0.03, 90), (347, 1500, 0.03, 90), (353, 500, 0.02, 90)):
                clock[0], stream.rate, stream.cost, stream.pieces, stream.steady = moment, rate, cost, pieces, cost
                sizes.append("three quarters" if (form := stream.form(921600)) == other and stream.mid else {True: "half", False: "whole"}[form[1]])
            same("three quarters of the size where only the processor is slow", sizes, [True, "three quarters", "three quarters", "half", "half", "three quarters", "three quarters", "whole", "whole", "three quarters", "half"])
            film = screen.Film(48, 36, "vp8")
            film.make(bytearray(bytes([10, 20, 200, 255]) * (64 * 48)), 64, [[0, 0, 64, 48]], stream.shrink)
            same("and it fills the whole film", len({film.dots[n] for n in (0, 47, 48 * 35, 48 * 36 - 1)}), 1)
        stream.kinds = ["vp8"]
        clock[0], stream.rate = 370, 300
        same("a page without VP9", stream.form(921600), ("vp8", True))
        # Nothing is known of the way yet: one picture, a small one, and the next only when that has arrived.
        stream = screen.Stream(types.SimpleNamespace(watch=lambda: True, size=(1280, 720)))
        stream.size, open_ = (1280, 720), [stream.room()]
        hand = screen.Hand(stream, lambda: None)
        hand.at = 1.0  # it packs the first one
        hand.give([], False, 0.0, 0.0)
        open_.append(stream.room())
        same("one picture while nothing is known of the way", open_, [True, False])
        # The packets say how long the way is and what it takes.
        pace = types.SimpleNamespace(near=0.04, rate=100_000.0, lost=0.1, proven=90_000.0, sure=lambda: 100_000.0)
        stream.air, stream.film = types.SimpleNamespace(live=True, pace=pace, late=lambda: 0.0, waiting=60_000), None
        same("the packets lead", (stream.follow(), stream.flow, round(stream.rate), stream.best), (True, 100_000.0, 648, 0.04))
        same("what waits for less than the page can bridge is no reason to look away", stream.room(), True)
        stream.quick = True
        same("but it is while mouse and keyboard are used", stream.room(), False)
    finally:
        screen.time = real


def tasks_name(thread):
    with open(f"/proc/self/task/{thread}/comm") as f:
        return f.read().strip()


def limit_tests():
    """What holds the picture back. On 31 Dec 2026 the way was blamed for 11 pictures/s, although that computer had no time for more."""
    import packets
    import screen
    clock, real = [100.0], screen.time
    screen.time = types.SimpleNamespace(monotonic=lambda: clock[0])
    try:
        said = []
        for changes, made, way, node, cut in ((29, 11, 0.0, 0.9, 0), (29, 11, 0.8, 0.1, 0), (29, 28, 0.0, 0.5, 0), (29, 28, 0.0, 0.5, 98), (12, 11, 0.0, 0.5, 0)):
            stream = screen.Stream(types.SimpleNamespace(watch=lambda: True, size=(1280, 720), changes=changes))
            stream.size, stream.playing, stream.rate, stream.able, stream.flow, stream.told, stream.made, stream.held = (1280, 720), True, 300, 8000, 60_000, clock[0] - 1, made, {"way": way, "node": node}
            stream.air = types.SimpleNamespace(live=True, pace=packets.Pace(), strays=0, sent=9)
            stream.air.pace.when = cut
            told = stream.how()["how"]
            said.append((told["limit"], told["made"]))
        same("the computer, the way, nothing, a way that was full just now, a screen that changes no more often", said, [("node", 11), ("way", 11), ("", 28), ("way", 28), ("", 11)])
    finally:
        screen.time = real


def half_tests():
    """While the film has half the size, only that much is read, and nothing of it is lost: not when the film changes while a picture waits to be packed, and not
    when something stands still again."""
    import screen
    wide, tall = 1280, 720
    dots, news, reads = bytearray(b"\x10\x20\x30\0" * (wide * tall)), [], []

    class Desk:
        size, changes = (wide, tall), 0
        watch, measure = (lambda s: True), (lambda s: (wide, tall))

        def where(self):
            found = screen.bands(news, self.size)
            news.clear()
            return found

        def grab(self, part=None):
            reads.append(("whole", part))
            return bytes(screen.cut(dots, wide, part)) if part else bytes(dots)

        def little(self, part, shrink):
            reads.append(("half", tuple(part)))
            return screen.smaller(dots, wide, part, shrink)

    def paint(value, x, y, w, h):
        for r in range(y, y + h):
            dots[(r * wide + x) * 4:(r * wide + x + w) * 4] = bytes([value, value, value, 0]) * w
        news.append((x, y, w, h))
    stream = screen.Stream(Desk())
    stream.look()
    stream.play(["vp9", "vp8"])
    stream.playing, stream.heavy, stream.flow, stream.rate, stream.slow = True, 1e6, 1e6, 800, True
    stream.is_, stream.turned = ("vp9", True), time.monotonic()
    paint(90, 64, 64, 960, 576)
    rows = stream.pack(stream.look())
    same("the first one was read as a whole", ([r[2] for r in rows], stream.film.size, stream.looked), (["vp9"], (640, 360), False))
    reads.clear()
    for value in (120, 150):
        paint(value, 64, 64, 960, 576)
        parts = stream.look()
        small = stream.small if stream.looked else None
        rows = stream.pack(parts, small=small)
    same("then only half of it is read", ({kind for kind, _ in reads}, parts, [r[2] for r in rows]), ({"half"}, [[64, 64, 960, 576]], ["vp9"]))
    same("and what the encoder got is that", abs(stream.film.dots[200 * 640 + 200] - (16 + 150 * 219 // 255)) <= 2, True)
    same("nothing new, nothing sent", stream.look(), [])
    paint(151, 64, 64, 960, 576)
    parts = stream.look()
    waiting, stream.is_ = stream.small, ("vp8", False)
    paint(152, 64, 64, 960, 576)
    stream.look()
    same("a picture that waited when the film changed", ([r[2] for r in stream.pack(parts, small=waiting)][:1] in (["vp9"], ["vp8"]), stream.small), (True, None))
    stream.play(False)
    same("and one whose film is gone comes later, exactly", (stream.pack(parts, small=waiting), len(stream.rough) >= 15 * 9), ([], True))
    stream.playing, stream.rough = False, dict.fromkeys(stream.rough, 0.0)
    paint(200, 0, 0, 64, 64)
    stream.look()
    exact, parts = {}, True
    stream.stale.update(stream.rough)
    while parts:
        parts = stream.renew(stream.still())
        for (x, y, w, h), data, kind in stream.pack(parts, exact=True):
            exact[y // 64] = kind, zlib.decompress(data[41:-16])[1 + (100 - x) * 3] if x <= 100 < x + w else None
    same("what stands still is read once more and sent exactly", ({k for k, _ in exact.values()}, {v for _, v in exact.values() if v is not None}, stream.stale), ({"png"}, {0x30, 152}, set()))


def unit_tests():
    import units
    same("names of services", [bool(units.NAME.fullmatch(n)) for n in ("a.service", "serial-getty@ttyS0.service", "a\\x2db.timer", "-x.service", "a b.service", "a.scope", "a.service;x")], [True, True, True, False, False, False, False])
    same("for a terminal", [units.command(*w) for w in (("system", "off", "a.service", "enabled"), ("system", "off", "a.service", "static"), ("user", "stop", "a.timer", "enabled"))],
         ["sudo systemctl disable --now a.service", "sudo systemctl mask --now a.service", "systemctl --user stop a.timer"])
    for words in (("stop", "system", "a.scope"), ("stop", "all", "a.service")):
        try:
            units.main(*words)
            same("refused", words, None)
        except SystemExit as exc:
            same("refused", str(exc), "that is not the name of a service")


def way_tests(nodes, work):
    """Several ways to a node, without a network: which ones there are, which one is taken, and when."""
    import network
    import paths
    cards = [{"ifname": "lo", "flags": ["LOOPBACK", "UP"], "addr_info": [{"local": "127.0.0.1"}]},
             {"ifname": "wlp1s0", "flags": ["BROADCAST", "UP"], "addr_info": [{"local": "198.51.100.7"}, {"local": "2001:db8::7"}, {"local": "fe80::7"}]},
             {"ifname": "nebula0", "flags": ["POINTOPOINT", "UP"], "addr_info": [{"local": "192.0.2.7"}, {"local": "fe80::8"}]},
             {"ifname": "docker0", "flags": ["UP"], "addr_info": [{"local": "172.17.0.1"}]}, {"ifname": "eth0", "flags": ["NO-CARRIER", "UP"], "addr_info": [{"local": "198.51.100.9"}]}]
    found = network.addresses(json.dumps(cards), lambda name: "Wi-Fi")
    same("addresses that others can use", [(a["address"], a["kind"]) for a in found], [("198.51.100.7", "Wi-Fi"), ("fe80::7", "Wi-Fi"), ("192.0.2.7", "tunnel")])

    (work / "jev").mkdir()
    network.JEV = [str(work / "jev")]
    same("no watchdog there", (network.watchdog(), network.folder()), (None, ""))
    (work / "jev" / network.STATE).write_text(json.dumps({"overall": "degraded", "primary_if": "wlp1s0", "why": ["no lease"], "radios": {"wlp1s0": {"state": "healthy"}}}))
    told = network.watchdog()
    same("what the watchdog says", (told["overall"], told["card"], told["why"], told["radios"]), ("degraded", "wlp1s0", ["no lease"], {"wlp1s0": "healthy"}))
    (work / "jev" / network.STATE).write_text("[1]")
    same("a damaged state", network.watchdog(), None)
    line = json.dumps({"type": "state_change", "overall": "offline", "ts_ms": 5000})
    same("its events", [(r["level"], r["at"], r["text"] == line) for r in [network.event(line, "f")]], [(3, 5.0, True)])
    same("a cut line is no event", network.event(line[:20], "f"), None)
    import messages
    (work / "jev" / network.EVENTS).write_text(line + "\n" + line.replace("5000", "9000") + "\n")
    same("only events since then", [r["at"] for r in messages.Events(str(work / "jev" / network.EVENTS), 6).news()], [9.0])

    every = [{"name": "gate", "address": "192.0.2.1"}, {"name": "far", "address": "192.0.2.7", "port": "2222", "user": "me"}]
    far = every[1]
    nodes.save(every)
    paths.own_addresses = lambda _: [{"address": "198.51.100.1", "card": "wlan8", "kind": "Wi-Fi"}, {"address": "fe80::1", "card": "wlan9", "kind": "Wi-Fi"}]
    same("it reports a new address", paths.learn(far, found), True)
    same("and no new one", paths.learn(far, found), False)
    keys = [w["key"] for w in paths.ways(far, every)]
    same("the order of the ways", keys, ["", "198.51.100.7", "fe80::7%wlan9", "192.0.2.7 via gate", "198.51.100.7 via gate"])
    paths.learn(far, [{"address": "-oProxyCommand=id", "card": "x", "kind": "x"}])
    same("an address that is none is not kept", [w["key"] for w in paths.ways(far, every)], keys)
    line = nodes.ssh(far, every, way="fe80::7%wlan9")
    same("another address, the same key", [w for w in line if w.startswith("Host")], ["HostName=fe80::7%%wlan9", "HostKeyAlias=[192.0.2.7]:2222"])
    same("strict there too", ("StrictHostKeyChecking=yes" in line, line[-1]), (True, "me@192.0.2.7"))
    line = next(w for w in nodes.ssh(far, every, way="198.51.100.7 via gate") if w.startswith("ProxyCommand="))
    same("through another node", (line[-6:-1], "StrictHostKeyChecking=yes" in line, "-W" in line, line.replace("%%", "").count("%")), ("%h %p", True, False, 2))

    sockets = {way: next(w for w in nodes.ssh(far, every, way=way) if w.startswith("ControlPath=")) for way in ("192.0.2.7 via gate", "")}
    same("a way through a node has a connection of its own", (len(set(sockets.values())), sockets[""].endswith("%C")), (2, True))
    alive, real = {"198.51.100.7 via gate"}, paths.prove
    paths.away, paths.LEAST = lambda address: "" if address in alive | {"198.51.100.7"} else "Network is unreachable", 0.1
    paths.prove = lambda node, every, way: {"ok": way in alive, "ms": 9, "why": "" if way in alive else "refused"}
    same("the last resort", "now reached by 198.51.100.7 via gate" in paths.recover(far, every), True)
    alive.add("198.51.100.7")
    same("not more than one search in 20 s", (paths.recover(far, every), paths.now(far)), ("", "198.51.100.7 via gate"))
    same("fewer hops first", ("now reached by 198.51.100.7 (Wi-Fi" in paths.recover(far, every, patient=False), paths.now(far)), (True, "198.51.100.7"))
    same("ssh takes it by itself", "HostName=198.51.100.7" in nodes.ssh(far, every), True)
    same("a card that is not in that network says nothing about the node", next(r for r in paths.test(far, every)[0] if r["key"].startswith("fe80")).get("away"), True)
    same("a false alarm changes nothing", (paths.recover(far, every, patient=False), paths.now(far)), ("", "198.51.100.7"))
    same("the usual address is not well yet", paths.back(far, every), "")
    alive.add("")
    same("twice is not enough", [bool(paths.back(far, every)) for _ in range(2)], [False, False])
    alive.discard("")
    same("and a failure starts anew", bool(paths.back(far, every)), False)
    alive.add("")
    same("three in a row are", ([bool(paths.back(far, every)) for _ in range(3)], paths.now(far)), ([False, False, True], ""))
    # It comes and goes: three good tests are not enough any more, until the count has faded. Nor is it the first choice.
    clock, shift = time.time, [0]
    paths.time = types.SimpleNamespace(**{k: getattr(time, k) for k in ("sleep", "monotonic", "strftime", "gmtime")}, time=lambda: clock() + shift[0])
    for _ in range(2):
        alive.discard("")
        paths.recover(far, every, patient=False)
        alive.add("")
        shift[0] += 60
        for _ in range(3):
            paths.back(far, every)
    same("a usual address that comes and goes is not used again at once", (paths.now(far) != "", paths.view(far, every)["rows"][0]["held"] > 600), (True, True))
    shift[0] += 1800
    same("but later", [bool(paths.back(far, every)) for _ in range(3)].count(True), 1)
    paths.time = time
    import control
    said, some = [], types.SimpleNamespace(shaky={}, tell=lambda *w: said.append(w[5]))
    for restless in (None, {"drops": 3}, {"drops": 4}, {"drops": 4}, None, None):  # the third and fourth as after connecting anew
        control.Far.unrest(some, "two", {"cards": [{"card": "w0", "restless": restless}]})
    same("one line when it starts, and one when it ends", said, ["w0 is unstable: it dropped out 3 times in the last hour", "w0 is steady again"])
    two = {**far, "name": "two", "address": "192.0.2.9"}
    paths.learn(two, [{"address": "198.51.100.8", "card": "eth9", "kind": "cable"}, {"address": "198.51.100.9", "card": "wlan8", "kind": "Wi-Fi"}])

    def direct():
        return [w["card"] for w in paths.ways(two, every) if w["hops"] == 1 and w["key"]]
    before = direct()
    paths.steady(two, ["eth9"])
    same("ways to a card that drops out come later", (before, direct()), (["eth9", "wlan8"], ["wlan8", "eth9"]))
    same("another address of yours starts anew", paths.now({**far, "address": "192.0.2.8"}) + str(paths.entry({**far, "address": "192.0.2.8"})), "{}")
    same("the page sees them", (paths.view(far, every)["now"], paths.view(far, every)["rows"][0]["ok"]), ("", True))
    paths.FILE.write_text("{")
    same("a damaged file is no obstacle", (paths.now(far), nodes.ssh(far, every)[-1]), ("", "me@192.0.2.7"))
    paths.prove = real
    (work / "fails").write_text("Connection to UNKNOWN port 65535 timed out\n")
    same("no answer through a node", paths.prove(far, every, "198.51.100.7 via gate")["why"], "no answer through gate. It stopped at getting there through gate")
    (work / "fails").write_text("debug1: Executing proxy command: exec x\n    sys.exit(\"no connection to the next node: %s\")\ndebug1: next\nno connection to the next node: Connection refused (directly on eth0)\nConnection closed by UNKNOWN port 65535\n")
    same("the node in between says why", paths.prove(far, every, "198.51.100.7 via gate")["why"], "gate gets no connection to that address: Connection refused (directly on its eth0)")
    (work / "fails").write_text("no connection to the next node: No route to host (directly on wlan0; nobody)\n")
    same("nobody has that address there", paths.prove(far, every, "198.51.100.7 via gate")["why"], "gate gets no connection to that address: No route to host (directly on its wlan0, where no computer answers for that address)")
    (work / "fails").write_text("no connection to the next node: timed out (a router behind wlan0)\n")
    with paths.changing(far) as mine:
        mine["known"] = [{"address": "192.0.2.77", "kind": "tunnel", "card": "wg0", "at": int(time.time())}, {"address": "198.51.100.7", "kind": "Wi-Fi", "card": "wlp1s0", "at": int(time.time())}]
    same("a tunnel that the node in between is not in is no fault", [paths.prove(far, every, w + " via gate").get("away") for w in ("192.0.2.77", "198.51.100.7")], [True, None])
    speak = "import sys,time\nfor w in ('debug1: Connection established.','debug1: Remote protocol version 2','debug1: SSH2_MSG_NEWKEYS received','Authenticated to x'): print(w,file=sys.stderr,flush=True)\ntime.sleep(%s)\nprint('debug1: Exit status 0',file=sys.stderr)"
    # Only the step that was made slow is judged. How long the program needs to start belongs to the first step, and with a busy hard disk that was more than the 0.3 s here: lighthouse, 2 Jan 2027.
    code, words, steps, _ = paths.listen([sys.executable, "-c", speak % 1], 60)
    same("the time of each step", (code, words, list(steps), steps["opening the session"] >= 500), (0, "", [name for _, name in paths.STEPS], True))
    code, _, _, step = paths.listen([sys.executable, "-c", speak % 60], 8)
    same("where it stopped when time ran out", (code, step), (None, "opening the session"))
    slow = {"ok": True, "ms": 4000, "hops": 1, "steps": {"reaching it over the network": 9, "opening the session": 3900}}
    same("the slow step", (paths.slowest(slow), paths.slowest({**slow, "ms": 500}), paths.slowest({**slow, "ok": False})), (("opening the session", 3900), None, None))
    same("two sign-ins may take twice as long", (paths.slowest({**slow, "hops": 2}), paths.slowest({**slow, "hops": 2, "ms": 6000})), (None, ("opening the session", 3900)))
    import control
    wrote, desk = [], types.SimpleNamespace(slow=set(), rows={"far": {"health": {"load": 7.5, "cores": 8}}}, tell=lambda *w: wrote.append(w[5]))
    for rows in ([slow, slow], [slow, slow], [{**slow, "ok": False}], [{**slow, "ms": 90}] * 2):
        control.Far.slowly(desk, far, rows)
    same("a slow time is written down once, with its end", (len(wrote), "The load of far: 7.5 on 8." in wrote[0], wrote[1:]), (2, True, ["signing in to far is quick again"]))
    same("slow over every network: the node itself", ["no fault of one network" in paths.verdict("far", rows) for rows in ([slow, slow], [slow, {**slow, "ms": 90}], [slow], [slow, {**slow, "hops": 2, "ms": 9}, slow])], [True, False, False, True])
    # The live picture takes the way that carried clearly more, but only one that works and is steady.
    keep = {k: v for k, v in paths.entry(far).items()}
    fine = {"ok": True, "at": time.time(), "ms": 9}

    def widest(carry, tests, **more):
        with paths.changing(far) as mine:
            mine.update({"now": "", "tests": tests, "carry": {k: [v, time.time() - age] for k, (v, age) in carry.items()}, "restless": [], **more})
        return paths.widest(far)
    two = {"": fine, "198.51.100.7": fine}
    same("the wider way", (widest({"": (9.0, 0), "198.51.100.7": (30.0, 0)}, two), widest({"": (9.0, 0), "198.51.100.7": (10.0, 0)}, two)), ("198.51.100.7", None))
    same("not one that failed, was measured long ago, was never compared, or drops out", (widest({"": (9.0, 0), "198.51.100.7": (30.0, 0)}, {**two, "198.51.100.7": {**fine, "ok": False}}), widest({"": (9.0, 0), "198.51.100.7": (30.0, 9e5)}, two),
         widest({"198.51.100.7": (30.0, 0)}, two), widest({"": (9.0, 0), "198.51.100.7": (30.0, 0)}, {**two, "198.51.100.7": {**fine, "worn": 9000, "held": True}})), (None, None, None, None))
    paths.carried(far, "198.51.100.7", 44.0)
    same("what a way took last time", (paths.took(far, "198.51.100.7"), paths.took(far, "198.51.100.8")), (5_500_000.0, 0))
    same("what it carried is kept", paths.entry(far)["carry"]["198.51.100.7"][0], 44.0)
    with paths.changing(far) as mine:
        mine.clear()
        mine.update(keep)
    said = control.Look.held([{"limit": "way", "flow": 4.0, "way": 20}] * 3 + [{"limit": "", "flow": 5.0, "way": 20}])
    same("what held the picture back", (said, control.Look.held([])), (". The way took about 4.0 Mbit/s and 20 ms. Held back by: the way 75 % of the time", ""))
    (work / "fails").write_text("REMOTE HOST IDENTIFICATION HAS CHANGED\nHost key verification failed.\n")
    same("somebody else has the address", "another computer answers there" in paths.prove(far, every, "198.51.100.7")["why"], True)
    (work / "fails").unlink()


def relay_tests(work):
    """Two ends of the relay in one process, between programs and an X server that are played by the test."""
    import socket
    import threading
    import relay
    given, real = b"g" * 16, b"r" * 16
    (a, b), (c, d) = os.pipe(), os.pipe()
    heard, servers = [], []

    def dial():
        mine, theirs = socket.socketpair()
        servers.append(theirs)
        return mine
    number, listener = relay.listen()
    ends = relay.Relay(a, d, listener=listener), relay.Relay(c, b, dial=dial, keys=(given, real))
    threads = [threading.Thread(target=e.run, daemon=True) for e in ends]
    for t in threads:
        t.start()

    def program(key):
        s = socket.create_connection(("127.0.0.1", 6000 + number), 5)
        s.settimeout(10)
        hello = relay.greeting(key)
        s.sendall(hello[:5])  # cut in two on the way
        time.sleep(0.05)
        s.sendall(hello[5:] + b"more")
        return s

    def got(s, size):
        s.settimeout(10)
        return relay.whole(s, size)

    def server(count):
        until = time.monotonic() + 5
        while len(servers) < count and time.monotonic() < until:
            time.sleep(0.01)
        return servers[count - 1]
    one = program(given.hex())
    size = len(relay.greeting(real.hex())) + 4
    server(1)
    same("the real key is put in place on the way", got(servers[0], size), relay.greeting(real.hex()) + b"more")
    try:
        answer = program(b"x".hex() * 16).recv(1)
    except ConnectionResetError:  # it may end before it has read everything
        answer = b""
    same("nobody comes in with another key", (answer, got(server(2), 1)), (b"", b""))
    two = program(given.hex())
    got(server(3), size)
    # The first X server takes nothing any more, although its program sends much. The second one is not held up by that.
    one.settimeout(1)
    try:
        for _ in range(1000):
            one.send(bytes(65536))
    except TimeoutError:
        heard.append("the first waits")
    much = os.urandom(3000000)
    threading.Thread(target=lambda: heard.append(got(servers[-1], len(much)) == much), daemon=True).start()
    two.sendall(much)
    until = time.monotonic() + 10
    while len(heard) < 2 and time.monotonic() < until:
        time.sleep(0.01)
    same("one that hangs holds up nobody else", heard, ["the first waits", True])
    threading.Thread(target=servers[-1].sendall, args=(much,), daemon=True).start()
    same("and back, byte for byte", got(two, len(much)) == much, True)
    same("and little is kept for it", len(ends[0].waiting) + sum(len(s.out) for s in ends[1].streams.values()) < 3 * relay.CREDIT, True)
    servers[-1].close()
    same("an end is passed on", two.recv(1), b"")
    ends[0].stop()
    threads[0].join(5)
    os.close(d)
    threads[1].join(5)
    same("it ends with the other side", [t.is_alive() for t in threads], [False, False])
    file = str(work / "relay.key")
    relay.key_file(file, 7, real.hex())
    same("a key file", (relay.key_for({"DISPLAY": "localhost:7.0", "XAUTHORITY": file}), relay.key_of(file, "8"), oct(os.stat(file).st_mode)[-3:]), (real.hex(), "", "600"))
    same("a display that is not there says why", relay.knock({"DISPLAY": "localhost:99", "XAUTHORITY": file}), "Connection refused")
    (r, w) = os.pipe()
    os.write(w, b"Welcome!\n")
    relay.say_hello(w, "ab")
    same("a greeting of the shell does not disturb", relay.hear_hello(r, 5), "ab")


def radio_tests(nodes, work):
    """Network cards from words as nmcli 1.54 and iw say them, and pings from a clock and answers that are made up."""
    import pulse
    import radios
    text = "\n\n".join("\n".join(f"{k}:{v}" for k, v in {"GENERAL.DEVICE": name, "GENERAL.TYPE": "wifi", "GENERAL.STATE": state, "GENERAL.REASON": why, "GENERAL.IP4-CONNECTIVITY": net, "GENERAL.CONNECTION": "a\\:b", "IP4.ADDRESS[1]": address, "IP4.GATEWAY": router}.items())
                       for name, state, why, net, address, router in (("w0", "100 (connected)", "0 (No reason given)", "4 (full)", "192.0.2.5/24", "192.0.2.1"), ("w1", "120 (connection failed)", "53 (The Wi-Fi network could not be found)", "0 (unknown)", "", "")))
    one, two = radios.devices(text)
    same("a block for each card", (one["GENERAL.DEVICE"], one["GENERAL.CONNECTION"], one["IP4.ADDRESS"], two["GENERAL.STATE"]), ("w0", "a:b", "192.0.2.5/24", "120 (connection failed)"))
    same("the reason in the words of NetworkManager", radios.judge(two), (1, "down", "connecting failed: The Wi-Fi network could not be found"))

    def state(answers, **more):
        return radios.judge({**one, **{k.replace("_", "."): v for k, v in more.items()}}, answers=answers)[:2]
    net = "GENERAL.IP4-CONNECTIVITY"
    same("all steps", state(True), (5, "healthy"))
    same("a router that ignores pings is no fault", state(False), (5, "healthy"))
    same("no router", radios.judge({**one, net: "1 (none)"}, answers=False)[:2], (3, "attached_no_path"))
    same("no Internet", radios.judge({**one, net: "3 (limited)"}, answers=True)[:2], (4, "no_internet"))
    same("a page to sign in", radios.judge({**one, net: "2 (portal)"}, answers=True)[:2], (4, "portal"))
    same("not tested is no fault", radios.judge({**one, net: "0 (unknown)"}, answers=True)[:2], (4, "healthy"))
    same("no address", radios.judge({**one, "IP4.ADDRESS": ""})[:2], (2, "attached_no_ip"))
    same("a direct link needs no router", radios.judge({**one, "IP4.GATEWAY": ""}, direct=True)[:2], (3, "direct"))
    same("a line of nmcli", radios.fields("a\\:b:c"), ["a:b", "c"])
    same("the air", radios.station("Station aa (on w0)\n\ttx packets:\t900\n\ttx retries:\t100\n\tsignal:  \t-71 [-72, -73] dBm\n\tsignal avg:\t-70 dBm"), {"signal": -71, "sent": 900, "again": 100})
    same("sent again: since it joined, then since the last look", [radios.resent("w0", *c) for c in ((900, 100), (1900, 1100), (1910, 1101), (200, 20))], [10, 50, 37, 9])
    same("works, but", (radios.risk(-40, 42), radios.risk(-80, 5), radios.risk(-60, 25)), ("42 of 100 packets had to be sent again", "it is heard only weakly (-80 dBm)", ""))
    same("one drop is no alarm", radios.unrest([0, 5, 29], 60), None)
    same("three are", radios.unrest([0, 300, 600], 660), {"drops": 3, "calm": 1463})
    same("no all-clear after a good minute, but after its time", [bool(radios.unrest([0, 300, 600], t)) for t in (1200, 2120, 2126)], [True, True, False])
    same("one drop an hour never is", radios.unrest(range(0, 36000, 3600), 36000), None)
    same("at most an hour", radios.unrest(range(0, 7200, 40), 7200)["calm"] <= 3600, True)
    lines = "1700000000.5 h kernel: w1: deauthenticating from aa by local choice\n1700000001.5 h NetworkManager[1]: <info> device (w1): state change: config -> failed (reason 'ssid-not-found')\n1700000002.5 h NetworkManager[1]: device (w10): Activation: failed for connection 'x'\n1700000003.5 h kernel: usb 1-2: reset high-speed USB device"
    found = radios.causes(radios.events(["w0", "w1"], lines, 1))
    same("causes, never from a card with a similar name", sorted((r["card"], r["what"]) for r in found), [("", "connecting failed"), ("", "the USB card was reset or came anew"), ("w1", "it was disconnected"), ("w1", "the network was not found")])
    cards = [{"card": "w0", "address": "192.0.2.5", "order": 1, "network": "one"}, {"card": "w1", "address": "", "order": 0, "network": ""}]
    old = os.environ.pop("SSH_CONNECTION", None)
    same("at its own keyboard nothing is cut", radios.carries("w0", cards), False)
    os.environ["SSH_CONNECTION"] = "192.0.2.9 5 192.0.2.5 22"
    same("never the card that this runs over", [radios.carries(c, cards) for c in ("w0", "w1")], [True, False])
    os.environ["SSH_CONNECTION"] = "10.0.0.9 5 10.0.0.5 22"
    same("nor the one below the mesh", [radios.carries(c, cards) for c in ("w0", "w1")], [True, False])
    os.environ.pop("SSH_CONNECTION")
    if old:
        os.environ["SSH_CONNECTION"] = old
    same("connect again", radios.commands("connect", "w0", cards), [["nmcli", "--wait", "20", "connection", "up", "id", "one", "ifname", "w0"]])
    same("connect at all", radios.commands("connect", "w1", cards)[0][3:], ["device", "connect", "w1"])
    same("only its own networks, or those of no card", [c[4] for c in radios.commands("auto", "w1", cards, [{"uuid": "1", "card": "w1"}, {"uuid": "2", "card": "w0"}, {"uuid": "3", "card": ""}])], ["1", "3"])
    same("the network of a card that is gone", [c[2:] for c in radios.commands("adopt", "w1", cards, [{"uuid": "1", "card": "w9", "gone": True}])], [["modify", "uuid", "1", "connection.interface-name", "w1", "connection.autoconnect", "yes"], ["20", "connection", "up", "uuid", "1", "ifname", "w1"]])
    same("none is gone", radios.commands("adopt", "w1", cards, [{"uuid": "1", "card": "w0", "gone": False}]), [])
    real, radios.look = radios.look, lambda why=False: {"why": "", "cards": [{**cards[0], "state": "healthy", "why": ""}, {**cards[1], "state": "down", "why": "it has joined no network"}]}

    def said(*words):
        try:
            return radios.prepare(*words)
        except SystemExit as exc:
            return str(exc)
    same("what works is left alone", "left alone" in said("connect", "w0"), True)
    same("no such card", "no card w9" in said("connect", "w9"), True)
    same("nothing that is no card", [said("connect", "a;b"), said("nuke", "w0")], ["unknown action"] * 2)
    radios.look = real

    alive, told, rows, sent = {"a", "b"}, [], [], []

    class Quiet(pulse.Pulse):  # without a network: who is alive answers after 5 ms
        def once(self):
            for key in self.targets():
                way = self.ways.setdefault(key, pulse.Way())
                way.sent += 1
                sent.append(key)
                if self.targets()[key] in alive:
                    way.got, way.lost, way.ever = way.got + 1, 0, True
                    way.times.append(5.0)
                    way.recent.append(5.0)
                else:
                    way.lost += 1
                    way.recent.append(None)
    beat = Quiet(lambda: {("n", ""): "a", ("n", "x"): "b", ("n", "y"): "c"}, lambda node: "", told.append, rows.append)
    beat.once()
    same("no hurry while all is well", beat.pause(), pulse.EVERY)
    alive.discard("a")
    beat.once()
    same("quick when the used way is silent", beat.pause(), 1.0)
    same("what never answered proves nothing", beat.shown("n", "y"), {})
    same("lost and time", beat.shown("n", ""), {"ping": 5.0, "loss": 50})
    beat.write()
    same("one row for each way that ever answered", sorted(rows[0]), [("n", "", 2, 1, 5.0, True), ("n", "x", 2, 2, 5.0, False)])
    import socket
    data = pulse.packet(socket.AF_INET, 7)
    same("a packet with a right checksum", (data[0], data[7], pulse.checksum(data)), (8, 7, 0))

    import history
    store = history.History(work / "net.db")
    store.ways([("n", "", 60, 45, 12.0, True)], 1000)
    store.proofs("n", [{"key": "", "ok": False, "at": 1000}, {"key": "z", "ok": False, "at": 1000, "away": True}], "")
    store.cards("n", [{"card": "w0", "step": 3, "state": "attached_no_path", "signal": -70}], 1000)
    store.tell("n", 1000.0, "way", "connections", 0, "n is now reached by x", 4)
    past = store.net(["n"], 900, 1800)
    same("the past of a way", past["nodes"]["n"]["ways"], {"": [[1, 60, 45, 12.0, 1, 0]]})
    same("and of a card", past["nodes"]["n"]["cards"], {"w0": [[1, 3, 3, -70]]})
    same("and what happened", [m["text"] for m in past["marks"]], ["n is now reached by x"])
    store.forget()
    same("it can be forgotten", store.net(["n"], 900, 1800)["nodes"]["n"]["ways"], {})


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
    same("jumps, never asks, never accepts a key", (line[-1], line[-2][:17], "BatchMode=yes" in line, "StrictHostKeyChecking=yes" in line, "-J" in line), ("me@192.0.2.24", "ProxyCommand=ssh ", True, True, False))
    chain = nodes.add(["third=192.0.2.30,via=ws24"])
    line = nodes.ssh(nodes.find("third", chain), chain)
    same("a chain of two: only the last address belongs to the outer ssh", (line[-2].replace("%%", "").count("%"), "192.0.2.24" in line[-2], "192.0.2.1" in line[-2]), (2, True, True))
    same("no circle", "through itself" in refused(nodes.add, [f"{nodes.find('ws24', chain)['via']}=192.0.2.1,via=third"]), True)
    with contextlib.redirect_stdout(io.StringIO()):
        nodes.main(["remove", "third"])

    lists = json.loads(nodes.ask(far, every, "menus"))
    same("its programs", [(p["command"], p["kinds"]) for p in lists["programs"]], [("true --x", ["Other"])])
    import host_probe
    same("their kinds", [host_probe.groups(k.split(";")) for k in ("Qt;KDE;Utility;TextEditor", "System;TerminalEmulator", "GTK;Development;IDE;TextEditor", "System;Monitor", "Office;Graphics;Viewer", "X-Mine")],
         [["Text editors"], ["Terminals"], ["Text editors", "Programming"], ["System"], ["Office", "Graphics"], ["Other"]])
    same("not installed there", "not installed there: nope-x" in refused(nodes.ask, far, every, "plan", "nope-x"), True)
    how = nodes.plan("ws24", every, ["true", "a b"])
    same("how to start it there", (how["words"], how["note"]), (["true", "a b"], ""))
    import node_agent
    with open("/proc/self/comm") as f:
        node_agent.ALONE["true"] = (f.read().strip(),)
    same("a copy is open already", node_agent.plan(["true"])["words"][1], f"--user-data-dir={work}/.local/share/xlab/far-true")
    key = work / "key"
    key.write_bytes(b"".join(len(p).to_bytes(2, "big") * (i > 0) + p for i, p in enumerate([b"\xff\xff", b"", b"5", b"MIT-MAGIC-COOKIE-1", b"\x01\xab"])))
    import relay
    same("the key of a display", [relay.key_of(key, n) for n in ("5", "6")], ["01ab", ""])
    same("both ends here", "both are this computer" in refused(nodes.open_window, "me", "here", every, ["true"]), True)
    same("here is taken", "always means this computer" in refused(nodes.parse, "here=192.0.2.9"), True)
    words = ["printf", "%s|", "a b", "$(touch bad)", ";", "touch bad", "'"]
    out = subprocess.run(["bash", "-c", nodes.there(words)], stdout=subprocess.PIPE, cwd=work, text=True, check=True).stdout
    same("words stay words", (out, (work / "bad").exists()), ("a b|$(touch bad)|;|touch bad|'|", False))
    here = nodes.show_here(far, "try", ["kate", "a b;id"])
    same("a window from there", (here[1:3], here[-4:]), (["run", "try"], ["lend", "WS24", "kate", "a b;id"]))

    for text, state in {"@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.": "changed", "No ED25519 host key is known for x and you have requested strict checking.\nHost key verification failed.": "new",
                        "me@x: Permission denied (publickey,password).": "key", "ssh: connect to host x port 22: No route to host": "off", "bash: line 1: python3: command not found": "python", "": "off", "something else": "failed"}.items():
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
    same("on a finer grid, for half the width and height", screen.changed(old, bytes(new), 200, 100, 32), [[128, 64, 32, 32]])

    # A second function of the same name silently replaces the first: that broke `node list` on 28 Dec 2026.
    for path in sorted(pathlib.Path(screen.__file__).parent.glob("*.py")):
        for part in [n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, (ast.Module, ast.ClassDef))]:
            names = [n.name for n in part.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and not n.decorator_list]
            same(f"{path.name}: no name twice", sorted({n for n in names if names.count(n) > 1}), [])

    # Keys and the clipboard, with a stand-in for the X server.
    pressed = []
    desk = object.__new__(screen.Screen)
    desk.d, desk.spare, desk.held = None, 0, {}
    desk.t = type("Keys", (), {"XTestFakeKeyEvent": lambda s, d, code, down, w: pressed.append((code, down))})()
    desk.named, desk.code = (lambda name: 0xFFE1), (lambda sym, group=0: (50, 0) if sym == 0xFFE1 else (sym | 0x20, int(sym < 0x60)))
    for held, sym, mods, want in (([], 0x43, 0, [(50, 1), (99, 1), (99, 0), (50, 0)]), (["Control"], 0x43, 0, [(99, 1), (99, 0)]), (["Control", "Shift"], 0x63, 1, [(99, 1), (99, 0)]), (["Shift"], 0x43, 1, [(99, 1), (99, 0)])):
        desk.held, desk.state = dict.fromkeys(held, 1), lambda mods=mods: (0, mods)
        pressed.clear()
        desk.tap(sym)
        same(f"{'+'.join(held)} {chr(sym)}: the Shift that is held decides in a shortcut", pressed, want)
    heard, pieces = [], []
    clip = object.__new__(screen.Clip)
    clip.d, clip.window, clip.here, clip.board, clip.utf8, clip.latin, clip.incr, clip.parts, clip.on, clip.notice, clip.tell = None, 7, 8, 9, 10, 11, 12, None, False, 87, heard.append

    class Board:
        def XConvertSelection(self, d, board, kind, *_):
            pieces.append(kind)

        def XGetSelectionOwner(self, d, board):
            return 5

        def XGetWindowProperty(self, d, w, name, start, most, delete, any_kind, kind, form, count, rest, data):
            what, text = said_there.pop(0)
            kind._obj.value, form._obj.value, count._obj.value, rest._obj.value = what, 8, len(text), 0
            self.keep = ctypes.create_string_buffer(text)
            data._obj.value = ctypes.addressof(self.keep)

        def XFree(self, data):
            pass
    clip.x = Board()
    copied = [87, 0, 0, 0, 7, 0, 5, 9, 1]
    same("nobody asked, so what is copied is not read", (clip.take(copied), pieces), (True, []))
    clip.on = True
    said_there = [(10, "ä b".encode())]
    same("what is copied there arrives", (clip.take(copied), pieces, clip.take([31, 0, 0, 0, 7, 9, 10, 8, 1]), heard), (True, [10], True, [{"clip": "ä b"}]))
    said_there, more = [(12, b"xxxx"), (10, b"long "), (10, b"text"), (10, b"")], [28, 0, 0, 0, 7, 8, 1, 0]
    clip.take([31, 0, 0, 0, 7, 9, 10, 8, 1])
    same("a long text comes in pieces", ([clip.take(more) for _ in range(3)], heard[-1]), ([True] * 3, {"clip": "long text"}))
    clip.asked = clip.latin
    clip.take([31, 0, 0, 0, 7, 9, 11, 0, 1])
    same("a picture is no text", heard[-1], {"clip": "", "why": "what was copied there is no text"})
    same("other events are not its own", clip.take([22, 0, 0, 0, 0, 0, 0, 0, 0]), False)

    same("changes become rows of squares", screen.bands([(10, 10, 5, 5), (130, 20, 20, 60), (0, 300, 9, 9), (-5, 90, 3, 3)], (200, 270)), [[0, 0, 192, 64], [128, 64, 64, 64]])

    class Fake:  # a desktop of 640 x 256 dots without an X server
        size, dots = (640, 256), bytes(640 * 256 * 4)
        watch, measure, grab = (lambda s: False), (lambda s: s.size), (lambda s: s.dots)
    fake = Fake()
    stream = screen.Stream(fake)
    stream.jpeg = type("Stub", (), {"make": lambda *a: b"rough" * int(isinstance(a[-1], int))})()  # libjpeg takes whole numbers only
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
        try:
            film, used = screen.Film(640, 256, "vp9"), []
            pieces = [film.make(dots, 640, [[0, 0, 640, 256]]) for _ in range(3)]
            film.finest = used.append
            film.make(bytearray(b"\x08\x04\x02\0" * (640 * 256)), 640, [[0, 0, 640, 256]])
            same("a film in VP9, and a new scene is packed roughly at first", ([p[0] & 4 for p in pieces], used), ([0, 4, 4], [film.NEW, film.FINE]))
            film.end()
            stream.play(["vp9", "vp8"])
            film = stream.filmed((640, 256), "vp9")
            stream.pieces, stream.cost, stream.playing, stream.flow, stream.film, stream.apart, stream.is_, stream.turned = 31, 0.03, True, 1e6, film, 0.05, ("vp9", False), 1.0
            stream.heavy = 1e6
            fake.dots = b"\5" * len(fake.dots)
            rows = stream.pack(stream.look())
            same("a computer that is too slow for VP9 makes VP8", (film.kind, rows[0][2], stream.slow), ("vp9", "vp8", True))
            film = stream.film
            stream.play(stream.kinds)
            same("told twice what the page can play, it goes on", stream.film is film, True)
            stream.play(False)
            half_tests()
            limit_tests()
        except OSError:
            pass  # a libvpx without VP9
        cores, os.cpu_count = os.cpu_count, lambda: 4
        same("4 of 10 processors for the picture, less where others wait", [round(0.032 / (stream.waits.update(cpu=c) or stream.rest(0.032)), 1) for c in (5, 80)], [1.6, 0.8])
        os.cpu_count, stream.film, stream.playing, stream.enough, stream.cost, stream.flow = cores, None, False, 0.0, 0.0, 0
        stream.play(True)
        stream.quality = 80
        same("a quick connection keeps single pictures", stream.pack([[0, 0, 640, 256]])[0][2], "jpeg")
        stream.quality, stream.flow = 50.5, stream.heavy * 10
        fake.dots = b"\2" * len(fake.dots)
        rows = stream.pack(stream.look())
        same("large moving parts are a film", [(r[0], r[2], bool(r[1])) for r in rows], [([0, 0, 640, 256], "vp8", True)])
        stream.play(False)
        fake.dots = b"\3" * len(fake.dots)
        same("and single pictures without one", [(r[2], len(r[1]) > 0) for r in stream.pack(stream.look())], [("jpeg", True)])
        stream.best, stream.delay = 0.2, 0.25
        same("a long way alone is no brake", (stream.late() < 0.06, stream.room()), (True, True))
    except OSError:
        pass  # this computer has no libvpx, so there are single pictures only
    picture_tests()
    audit_tests()
    past_tests(work)
    circle_tests(nodes, work)
    gpu_tests(work)
    card = work / "drm"
    for name, driver in (("card0", "simple-framebuffer"), ("card1", "amdgpu")):
        (card / "drivers" / driver).mkdir(parents=True)
        (card / name / "device").mkdir(parents=True)
        (card / name / "device/driver").symlink_to(card / "drivers" / driver)
    import gpu_use
    same("a card with a real driver comes first", gpu_use.Card(str(card)).now()["driver"], "amdgpu")
    history_tests(work)
    link_tests()
    unit_tests()
    pci = work / "pci"
    for name, kind, driver in (("0000:01:00.0", "0x030000", False), ("0000:02:00.0", "0x020000", False), ("0000:03:00.0", "0x030000", True)):
        (pci / name).mkdir(parents=True)
        for k, v in (("class", kind), ("vendor", "0xfffe"), ("device", "0x0001")):
            (pci / name / k).write_text(v + "\n")
        if driver:
            (pci / name / "driver").mkdir()
    (work / "cmdline").write_text("BOOT_IMAGE=x nomodeset rhgb rd.driver.blacklist=nouveau\n")
    same("why there is no driver", gpu_use.undriven(str(pci), str(work / "cmdline")), "card fffe:0001 has no driver; the computer was started with nomodeset rd.driver.blacklist=nouveau")
    task_tests(nodes, far, every)
    stall_tests(nodes, work)
    (work / "fails").write_text("Host key verification failed.\nREMOTE HOST IDENTIFICATION HAS CHANGED\n")
    same("says it plainly", "nothing was sent" in refused(nodes.ask, far, every, "menus"), True)
    same("a node that others need stays", "reached through gate" in refused(nodes.main, ["remove", "gate"]), True)
    (work / "fails").unlink()
    way_tests(nodes, work)
    radio_tests(nodes, work)
    relay_tests(work)
    print("fine" if not BAD else "; ".join(BAD))
    sys.exit(1 if BAD else 0)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
# END test_nodes.py
