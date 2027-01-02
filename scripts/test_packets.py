#!/usr/bin/env python3
"""Tests for the live picture in single packets: does every message arrive, once and in order, over a connection that loses, swaps and doubles packets,
that lets none through, or that breaks in the middle? Nothing leaves this computer.

  python3 scripts/test_packets.py
"""
import contextlib
import os
import random
import socket
import sys
import threading
import time

import packets

BAD = []


def same(what, got, want):
    if got != want:
        BAD.append(f"{what}: {got!r} instead of {want!r}")


def seal_tests():
    key = bytes(range(16))
    node, here, other = packets.Seal(key, 0), packets.Seal(key, 1), packets.Seal(bytes(16), 1)
    one, two = node.shut(b"a picture"), node.shut(b"a picture")
    same("it can be read at the other end", (here.open(one), here.open(two)), ((1, b"a picture"), (2, b"a picture")))
    same("the same content never looks the same", one[8:] != two[8:], True)
    same("not with another key", other.open(one), None)
    same("not at the end that sent it", node.open(one), None)
    same("not when a single bit was changed", [here.open(one[:n] + bytes([one[n] ^ 1]) + one[n + 1:]) for n in (0, 7, 8, len(one) - 1)], [None] * 4)
    same("not when it is cut off", [here.open(one[:n]) for n in (0, 8, 24, len(one) - 1)], [None] * 4)
    same("and the next good one is read again", here.open(one), (1, b"a picture"))
    for seal in (node, here, other):
        seal.end()
    real, tried = packets.ctypes.PyDLL, []

    def newer(name):
        tried.append(name)
        if name == "libcrypto.so.3":
            raise OSError(name)
        return real("libcrypto.so.3")
    packets.ctypes.PyDLL = newer
    try:
        packets.Seal(key, 0).end()
        same("a newer OpenSSL does as well", tried, ["libcrypto.so.3", "libcrypto.so.4"])
    finally:
        packets.ctypes.PyDLL = real


class Air:
    """What is between the two ends: passes packets on from one to the other as RULE says: it gets the seconds since the start and gives how many copies arrive."""

    def __init__(self, rule):
        self.rule, self.begun, self.r, self.over = rule, time.monotonic(), random.Random(3), False
        self.doors = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2)]
        for door in self.doors:
            door.bind(("127.0.0.1", 0))
            door.settimeout(0.2)
        self.ends = [None, None]
        for n in (0, 1):
            threading.Thread(target=self.run, args=(n,), daemon=True).start()

    def run(self, n):
        kept = None
        while not self.over:
            try:
                blob, self.ends[n] = self.doors[n].recvfrom(2048)
            except OSError:
                continue
            copies = self.rule(time.monotonic() - self.begun, self.r)
            if copies < 0 and self.ends[1 - n]:  # it comes, but so many ms later
                threading.Timer(-copies / 1000, self.doors[1 - n].sendto, (blob, self.ends[1 - n])).start()
            for _ in range(copies):
                if self.r.random() < 0.1 and not kept:
                    kept = blob  # this one comes after the next one
                elif self.ends[1 - n]:
                    self.doors[1 - n].sendto(blob, self.ends[1 - n])
            if kept and kept != blob and self.ends[1 - n]:
                self.doors[1 - n].sendto(kept, self.ends[1 - n])
                kept = None


def until(done, seconds=20):
    """Waits, since a busy computer (or one of GitHub's) may take its time."""
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        time.sleep(0.01)
    return done()


def carry(rule, sizes, wait=0.0, open_=True, twice=False):
    """Send messages of these sizes through such an air. OPEN_: only once the first packets have come through; the seconds of RULE begin then. TWICE: as sound.
    Gives whether all arrived, the node's end and this computer's."""
    read, write = os.pipe()
    lock, air = threading.Lock(), Air((lambda at, r: 1) if open_ else rule)

    def ssh(blob):
        with lock:
            while blob:
                blob = blob[os.write(write, blob):]
    os.environ["SSH_CONNECTION"] = "127.0.0.1 1 127.0.0.1 22"
    out = packets.Out(ssh, twice=twice)
    offer = out.offer()
    real, packets.place = packets.place, lambda address, port: ("127.0.0.1", port)
    try:
        come = packets.In(os.fdopen(read, "rb"), lambda told: out.answer(air.doors[0].getsockname()[1], told["flow"]) if "port" in told else None)
        same("this computer's end found the node's", come.meet({**offer, "port": air.doors[1].getsockname()[1]}, "", 50_000), "")
    finally:
        packets.place = real
    air.ends = [("127.0.0.1", offer["port"]), come.sock.getsockname()[:1] and ("127.0.0.1", come.sock.getsockname()[1])]
    if open_:
        until(lambda: out.live and come.heard > 0)
        air.begun, air.rule = time.monotonic(), rule
    r, sent = random.Random(7), []
    for size in sizes:
        sent.append(r.randbytes(size))
        out.send(sent[-1])
        time.sleep(wait)
    got = []

    def take():
        while len(got) < len(sent):
            got.append(come.take())
    threading.Thread(target=take, daemon=True).start()
    until(lambda: len(got) == len(sent) and (not out.live or not out.left))
    out.end()
    come.over = air.over = True
    with contextlib.suppress(OSError):
        os.close(write)
    return got == sent, out, come


def turn_tests():
    """How often the thread for the packets is woken. Each time it waits for its turn, and where processors are short that costs pictures. Measured on 31 Dec
    2026: 2.2 to 2.8 turns for each picture, 3.9 to 5.4 before. Here 60 pictures of 5 kB, 20 a second, as Darkhouse sends them."""
    turns, real = [], packets.select.select

    def count(*words):
        if threading.current_thread() is not threading.main_thread() and len(words[0]) == 2:
            turns.append(1)
        return real(*words)
    packets.select.select = count
    try:
        fine, out, _ = carry(lambda at, r: 1, [5000] * 60, 0.05)
    finally:
        packets.select.select = real
    same("all there, and few turns for each picture", (fine, len(turns) / 60 < 3.5), (True, True))
    same("by another library call, the same bytes", *there_and_back())


def there_and_back():
    """thrower() against sendto(), with both kinds of addresses."""
    got = []
    for address in ("127.0.0.1", "::1"):
        try:
            one, two = packets.door(address), packets.door(address)
        except OSError:  # no IPv6 here
            continue
        with one, two:
            packets.thrower(one)(b"\0a\0b", packets.place(address, two.getsockname()[1]))
            two.settimeout(5)
            blob, far = two.recvfrom(100)
            got.append((blob, far[:2] == one.getsockname()[:2]))
    return got, [(b"\0a\0b", True)] * len(got)


def way_tests():
    sizes = [1, 1149, 1150, 1151, 40_000, *([2300, 700] * 60)]
    fine, out, come = carry(lambda at, r: 1, sizes, 0.003)
    same("a good way: all there, in order", fine, True)
    same("most of it in packets", come.count["in packets"] > len(sizes) * 0.8, True)
    fine, out, come = carry(lambda at, r: (r.random() > 0.15) + (r.random() < 0.05), sizes, 0.003)
    same("one of seven lost, some doubled, some swapped: all there, in order", (fine, out.repeated > 5), (True, True))
    # Nothing comes through for half a second, and more than 100 messages wait. On lighthouse it was a busy moment on 2 Jan 2027, and the oldest was thrown away.
    fine, out, come = carry(lambda at, r: not 0.05 < at < 1.2, [700] * 250, 0.003)
    same("more wait than it kept before: all there, in order", fine, True)
    packets.Out.MOST, most = 120, packets.Out.MOST
    fine, out, come = carry(lambda at, r: not 0.05 < at < 1.2, [700] * 250, 0.003)
    packets.Out.MOST = most
    same("even more: ssh brings them", (fine, come.count["through ssh"] > 100), (True, True))
    fine, out, come = carry(lambda at, r: (r.random() > 0.15) + (r.random() < 0.05), sizes, 0.003)
    same("nothing is counted as still missing", (out.waiting, out.flying, len(out.open)), (0, 0, 0))
    # Every fifth is only late, by 15 ms. Until 1 Jan 2027 each of those was sent twice.
    fine, out, come = carry(lambda at, r: -15 if r.random() < 0.2 else 1, [6000] * 150, 0.02)
    same("late is not lost: it learns to wait, and all is there, in order", (fine, out.strays > 0, out.slack > 0, out.repeated < out.sent * 0.1, out.pace.lost < 0.05), (True, True, True, True, True))
    fine, out, come = carry(lambda at, r: 0, sizes[:20], open_=False)
    same("no packet comes through: all through ssh", (fine, come.count["in packets"], out.live), (True, 0, False))
    real, packets.GONE = packets.GONE, 0.4
    try:
        fine, out, come = carry(lambda at, r: not 0.3 < at < 1.6, [1500] * 120, 0.02)
        same("broken for more than a second: ssh takes over, then packets again, and all is there, in order", (fine, come.count["through ssh"] > 5, come.count["in packets"] > 10, out.live), (True, True, True, True))
        fine, out, come = carry(lambda at, r: at < 0.3, [1500] * 60, 0.02)
        same("broken for good: ssh brings what was on its way, and the rest", (fine, out.live), (True, False))
    finally:
        packets.GONE = real
    # Sound: every packet brings the piece before it as well.
    turn = iter(range(10_000))
    fine, out, come = carry(lambda at, r: next(turn) % 9 != 4, [240, 180, 300] * 40, 0.01, twice=True)
    same("single losses are not missed", (fine, come.count["came twice"] > 3, come.count["in packets"]), (True, True, 120))
    fine, out, come = carry(lambda at, r: r.random() > 0.3, [240, 1000, 1149, 3000, 5] * 24, 0.01, twice=True)
    same("a third lost, and some pieces too large to come twice: all there, in order", fine, True)
    same("a node without the library says so, and ssh does it all", "none" in bad_offer(), True)


def bad_offer():
    real, packets.Seal = packets.Seal, None
    try:
        out = packets.Out(lambda blob: None)
        packets.Seal = lambda *a: (_ for _ in ()).throw(OSError("no libcrypto"))
        return out.offer()
    finally:
        packets.Seal = real


def pace(course, size=3000, rate=60_000.0):
    """The rate after a COURSE of answers: (seconds since the last one, seconds that packets waited, part that was lost)."""
    p, now = packets.Pace(), 1000.0
    p.rate, p.begin, p.last = rate, False, now
    seen = []
    for passed, queue, lost in course:
        now += passed
        p.went(now, 0.05 + queue)
        p.told(now, 0.02 + queue, size, 100 - lost, lost, True)
        seen.append(p.rate)
    return seen


def pace_tests():
    calm = [(0.04, 0.0, 0)] * 50
    same("nothing waits: it rises, but no quicker than half in a second", 1.05 < pace(calm)[-1] / pace(calm)[24] < 1.6, True)
    hold = pace([*calm, (0.35, 0.3, 0), (0.005, 0.2, 0), (0.005, 0.1, 0), *calm])
    same("the air stands still once: no less after that", min(hold[50:]) >= hold[49] * 0.99, True)
    jam = pace([*calm, *[(0.04, 0.12, 0)] * 12])
    same("what waits for longer is a jam: less", jam[-1] < jam[49] * 0.95, True)
    same("losses that are always there say nothing", pace([(0.04, 0.0, 12)] * 50)[-1] > 60_000, True)
    same("many more than usual do", pace([*calm, *[(0.04, 0.0, 30)] * 40])[-1] < pace(calm)[-1], True)
    same("it never stops", min(pace([(0.04, 0.9, 0)] * 400)) >= packets.Pace.LEAST, True)
    p = packets.Pace()
    p.start(30_000)
    same("it begins with what the way took last time", (round(p.rate), p.sure()), (21_000, 20_000))
    p.trip = 3.0
    same("a queue does not make the way longer", p.near, 0.1)


if __name__ == "__main__":
    try:
        packets.Seal(bytes(16), 0).end()
        seal_tests()
        turn_tests()
        way_tests()
    except (OSError, AttributeError) as exc:
        print(f"[INFO] no single packets on this computer ({exc}), so that part was left out", file=sys.stderr)
        BAD.append(f"not tested, since the library is missing: {exc}")
    pace_tests()
    print("fine" if not BAD else "; ".join(BAD))
    sys.exit(1 if BAD else 0)
# END test_packets.py
