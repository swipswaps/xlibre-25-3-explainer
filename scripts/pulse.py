#!/usr/bin/env python3
"""A small ping over every direct way to each node, all the time while somebody looks: how long there and back, and how much
gets lost. Used by control.py. It is the cheap half of the truth; the other half is the sign-in (paths.py).

  * One packet of 28 bytes for each way every 5 s, from one socket for all of them, without starting a program.
  * After a first loss on the way that is used, the next two follow within a second or four times the usual delay.
  * It only raises suspicion. Three in a row lost on the way that is used, and the ways are tested at once with real
    sign-ins, instead of waiting until ssh gives up after 20 to 30 s. So does BFD, which routers use to notice a dead
    path: a number of packets that may be missed, times their interval.
  * A way that never answered a ping proves nothing: a firewall may drop them. Then only the sign-in counts.
  * The sshd of a node writes nothing about it. A connection without a sign-in, which paths.py made until 28 Dec 2026, is
    a line in the journal there each time, and sshd counts it against the computer it comes from (PerSourcePenalties).

Ref: https://www.rfc-editor.org/rfc/rfc5880#section-6.8.4 (BFD: detection time)
     https://man.openbsd.org/sshd_config#PerSourcePenalties
     https://man7.org/linux/man-pages/man7/icmp.7.html (ping_group_range: who may ping without rights)
"""
import collections
import select
import socket
import struct
import threading
import time

EVERY, MISSED, RECORD = 5, 3, 60  # seconds between two pings; lost in a row until it is suspicious; seconds of one record


class Way:
    def __init__(self):
        self.sent = self.got = self.lost = self.at = 0
        self.ever, self.away, self.times, self.open, self.recent = False, "", [], {}, collections.deque(maxlen=24)

    def shown(self):
        """The last two minutes, in short."""
        if self.away and not self.ever:
            return {"away": self.away}
        done = [r for r in self.recent if r is not None]
        return {"ping": round(sorted(done)[len(done) // 2], 1) if done else None, "loss": round(100 * (1 - len(done) / len(self.recent)))} if self.recent and self.ever else {}


def checksum(data):
    total = sum(struct.unpack(f">{len(data) // 2}H", data))
    total = (total >> 16) + (total & 0xFFFF)
    return ~(total + (total >> 16)) & 0xFFFF


def packet(family, number):
    kind = 8 if family == socket.AF_INET else 128
    body = struct.pack(">BBHHH", kind, 0, 0, 0, number) + bytes(20)
    return struct.pack(">BBHHH", kind, 0, checksum(body) if family == socket.AF_INET else 0, 0, number) + bytes(20)  # for IPv6 the kernel counts it


class Pulse:
    """TARGETS gives {(node, way): address}, USED the ways that are used now. SUSPECT is called with a node, RECORD with rows."""

    def __init__(self, targets, used, suspect, record, clock=time.monotonic):
        self.targets, self.used, self.suspect, self.record, self.clock = targets, used, suspect, record, clock
        self.ways, self.number, self.sockets, self.why, self.due = {}, 0, {}, "", 0.0
        self.lock = threading.Lock()

    def socket(self, family):
        if family not in self.sockets:
            proto = socket.IPPROTO_ICMP if family == socket.AF_INET else socket.IPPROTO_ICMPV6
            s = socket.socket(family, socket.SOCK_DGRAM, proto)
            s.setblocking(False)
            self.sockets[family] = s
        return self.sockets[family]

    def pause(self):
        """Until the next turn. Shorter as long as it is not clear whether a used way has just died."""
        doubt = [w for (node, key), w in list(self.ways.items()) if w.ever and 0 < w.lost < MISSED and self.used(node) == key]
        usual = [sorted(t)[len(t) // 2] for t in ([r for r in w.recent if r is not None] for w in doubt) if t]
        return min(EVERY, max([1.0, *(4 * ms / 1000 for ms in usual)])) if doubt else EVERY

    def once(self, wait=None):
        """Send one to each, and take what comes back until the next turn."""
        wait, now, targets = self.pause() if wait is None else wait, self.clock(), self.targets()
        with self.lock:
            for key in [k for k in self.ways if k not in targets]:
                del self.ways[key]
        waiting = {}
        for key, address in targets.items():
            way = self.ways.get(key)
            if way is None:
                with self.lock:
                    way = self.ways[key] = Way()
            self.number = (self.number + 1) & 0xFFFF
            try:
                family, _, _, _, where = socket.getaddrinfo(address, 0, type=socket.SOCK_DGRAM)[0]
                sock = self.socket(family)
                sock.sendto(packet(family, self.number), where)
                way.away = ""
            except OSError as exc:  # no road there from here, for example because this computer has no card in that network
                if isinstance(exc, PermissionError) and not self.sockets:
                    self.why = "this login may not ping (net.ipv4.ping_group_range)"
                    return
                way.away = exc.strerror or str(exc)
                if way.ever:  # there was one until now: no need to wait for more
                    way.sent, way.lost = way.sent + 1, way.lost + MISSED
                    way.recent.append(None)
                continue
            way.sent += 1
            waiting[family, self.number] = (key, self.clock())
        until = now + wait
        while waiting and (left := until - self.clock()) > 0:
            ready, _, _ = select.select(list(self.sockets.values()), [], [], left)
            for sock in ready:
                self.take(sock, waiting)
        for key, _ in waiting.values():
            way = self.ways[key]
            way.lost += 1
            way.recent.append(None)
        if (rest := until - self.clock()) > 0:
            time.sleep(rest)
        for node in {key[0] for key, way in self.ways.items() if way.lost >= MISSED and way.ever and self.used(key[0]) == key[1]}:
            self.suspect(node)
        if self.clock() >= self.due:
            self.due = self.clock() + RECORD
            self.write()

    def take(self, sock, waiting):
        while True:
            try:
                data = sock.recv(256)
            except BlockingIOError:
                return
            except OSError:
                return  # a router said that it cannot be reached; so it stays unanswered
            if len(data) < 8 or data[0] not in (0, 129):
                continue
            found = waiting.pop((sock.family, struct.unpack(">H", data[6:8])[0]), None)
            if found:
                way, ms = self.ways[found[0]], 1000 * (self.clock() - found[1])
                way.got, way.lost, way.ever = way.got + 1, 0, True
                way.times.append(ms)
                way.recent.append(ms)

    def write(self):
        rows = []
        for (node, key), way in list(self.ways.items()):
            if way.sent and way.ever:
                times = sorted(way.times)
                rows.append((node, key, way.sent, way.got, round(times[len(times) // 2], 1) if times else None, self.used(node) == key))
            way.sent, way.got, way.times = 0, 0, []
        self.record(rows)

    def shown(self, node, key):
        with self.lock:
            way = self.ways.get((node, key))
        return way.shown() if way else {}
# END pulse.py
