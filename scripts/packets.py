#!/usr/bin/env python3
"""The live picture in single packets (UDP), next to the ssh connection that opened it.

An ssh connection is TCP: when one packet is lost, all that came after it waits until the lost one was sent again, and CUBIC, the usual rule
of Linux, then sends much less, because it takes every loss for a jam. A Wi-Fi loses packets without a jam: on 30 Dec 2026 seven of a hundred
from Darkhouse had to be sent again, and the picture got 0.3 to 0.7 Mbit/s. Here only what was lost is sent again, at once, and the amount
follows how long the packets wait on the way, not how many are lost.
  Ref: https://www.rfc-editor.org/rfc/rfc9438 (CUBIC), https://www.rfc-editor.org/rfc/rfc9002 (QUIC: how to see that a packet is lost, and why
  its content goes out again under a new number), https://mosh.org/ (sign in with ssh, then go on over UDP).
Nothing is installed and nothing stays open: the socket lives as long as the picture. The key is new each time and travels inside ssh. Every
packet is encrypted and signed (AES-GCM, by the same OpenSSL library that ssh uses), so a stranger can neither read nor send any.
  Ref: https://docs.openssl.org/3.0/man3/EVP_EncryptInit/
Both ends begin to send at once, so that a firewall at each end sees answers to its own packets and lets them in. Where no packet comes through,
or none for a while, all goes through ssh as before, and nothing is missing.
"""
import collections
import contextlib
import ctypes
import ctypes.util
import itertools
import json
import os
import secrets
import select
import socket
import struct
import threading
import time

PIECE = 1150  # bytes of a message in one packet; with all headers below the 1280 that every IPv6 link carries
HEAD = struct.Struct(">cII")  # in the ssh connection: a zero, so that it is no JSON; the number of the message; its bytes
PART = struct.Struct(">cIIHH")  # D, or E for sound, where the message before this one follows again; when it went out, in units of 10 us; the number of the message; which part of how many
BACK = struct.Struct(">cIQQQiH")  # F; the next message that is missing here; the newest packet that came; which of the 128 before it came; the least that one
# was on its way, or NONE; ms since the newest
HELLO = struct.Struct(">cI")  # H; the next message that is missing here
NONE = -1 << 31
GONE = 2.5  # seconds without an answer until ssh takes over


class Seal:
    """Encrypts and signs. SIDE keeps the two directions apart, since a key must never see the same number twice."""

    def __init__(self, key, side):
        # PyDLL and not CDLL: each of these calls takes a few millionths of a second. To let another thread go on meanwhile, and then to wait until that one lets go
        # again, takes a thousand times as long where processors are short. Ref: https://docs.python.org/3/library/ctypes.html#ctypes.PyDLL
        for file in ("libcrypto.so.3", "libcrypto.so.4", "libcrypto.so.1.1", ctypes.util.find_library):  # the functions used here are in each of them
            with contextlib.suppress(OSError, TypeError):
                c = self.c = ctypes.PyDLL(file if isinstance(file, str) else file("crypto") or "libcrypto.so")
                break
        else:
            raise OSError("the library libcrypto is missing")
        for name in ("EVP_CIPHER_CTX_new", "EVP_aes_128_gcm"):
            getattr(c, name).restype = ctypes.c_void_p
        for name in ("EVP_EncryptInit_ex", "EVP_DecryptInit_ex"):
            getattr(c, name).argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_char_p] * 2
        for name in ("EVP_EncryptUpdate", "EVP_DecryptUpdate"):
            getattr(c, name).argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
        for name in ("EVP_EncryptFinal_ex", "EVP_DecryptFinal_ex"):
            getattr(c, name).argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
        c.EVP_CIPHER_CTX_ctrl.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p]
        c.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
        self.mine, self.far, self.number = bytes([side]) * 4, bytes([1 - side]) * 4, 0
        self.shutting, self.opening = c.EVP_CIPHER_CTX_new(), c.EVP_CIPHER_CTX_new()
        self.space, self.n = ctypes.create_string_buffer(2048), ctypes.c_int()  # for shutting; and for opening, which another thread may do meanwhile
        self.room, self.m = ctypes.create_string_buffer(2048), ctypes.c_int()
        if len(key) != 16 or not c.EVP_EncryptInit_ex(self.shutting, c.EVP_aes_128_gcm(), None, key, None) or not c.EVP_DecryptInit_ex(self.opening, c.EVP_aes_128_gcm(), None, key, None):
            raise OSError("no AES-GCM here")

    def shut(self, plain):
        """One packet: its number, the encrypted content, the signature over both."""
        self.number += 1
        head, c, n = self.number.to_bytes(8, "big"), self.c, ctypes.byref(self.n)
        c.EVP_EncryptInit_ex(self.shutting, None, None, None, self.mine + head)
        c.EVP_EncryptUpdate(self.shutting, None, n, head, 8)
        c.EVP_EncryptUpdate(self.shutting, self.space, n, plain, len(plain))
        body = self.space.raw[:self.n.value]
        c.EVP_EncryptFinal_ex(self.shutting, self.space, n)
        c.EVP_CIPHER_CTX_ctrl(self.shutting, 0x10, 16, self.space)
        return head + body + self.space.raw[:16]

    def open(self, blob):
        """(number, content), or nothing when the other end did not make it."""
        if not 24 < len(blob) <= 2000:
            return None
        head, body, sign, c, n = blob[:8], blob[8:-16], blob[-16:], self.c, ctypes.byref(self.m)
        c.EVP_DecryptInit_ex(self.opening, None, None, None, self.far + head)
        c.EVP_DecryptUpdate(self.opening, None, n, head, 8)
        c.EVP_DecryptUpdate(self.opening, self.room, n, body, len(body))
        plain = self.room.raw[:self.m.value]
        c.EVP_CIPHER_CTX_ctrl(self.opening, 0x11, 16, sign)
        return (int.from_bytes(head, "big"), plain) if c.EVP_DecryptFinal_ex(self.opening, self.room, n) == 1 else None

    def end(self):
        for context in (self.shutting, self.opening):
            self.c.EVP_CIPHER_CTX_free(context)


def door(address=""):
    """A socket for ADDRESS, or for every address of this computer. It takes any free port."""
    kind = socket.AF_INET6 if ":" in address else socket.AF_INET
    s = socket.socket(kind, socket.SOCK_DGRAM)
    s.setblocking(False)
    with contextlib.suppress(OSError):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        s.setsockopt(socket.IPPROTO_IPV6 if kind == socket.AF_INET6 else socket.IPPROTO_IP, 67 if kind == socket.AF_INET6 else socket.IP_TOS, 0x88)  # a picture: some Wi-Fi cards let it go first
    s.bind(place(address, 0) if address else ("", 0))
    return s


def thrower(sock):
    """sock.sendto() that does not let other threads go on meanwhile, for the same reason. It never waits either: the socket does not."""
    try:
        out = ctypes.PyDLL(None, use_errno=True).sendto
    except (OSError, AttributeError):
        return sock.sendto
    out.argtypes, out.restype = [ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint], ctypes.c_ssize_t
    known = {}

    def throw(blob, far):
        if far not in known:
            known.clear()
            if sock.family == socket.AF_INET6:
                known[far] = struct.pack("=H", socket.AF_INET6) + struct.pack(">HI", far[1], far[2]) + socket.inet_pton(socket.AF_INET6, far[0].split("%")[0]) + struct.pack("=I", far[3])
            else:
                known[far] = struct.pack("=H", socket.AF_INET) + struct.pack(">H", far[1]) + socket.inet_aton(far[0]) + bytes(8)
        out(sock.fileno(), blob, len(blob), 0, known[far], len(known[far]))
    return throw


def place(address, port):
    """What a socket wants as the other end, a name or an address with its card (fe80::1%wlan0) included."""
    return socket.getaddrinfo(address, port, type=socket.SOCK_DGRAM)[0][4]


class Pace:
    """How much goes out in a second. More and more while the packets do not wait on the way; when they do for 0.15 s, 85 % of what really arrived.
    Losses alone change nothing, unless they become clearly more than usual here: then a queue on the way is short and overflows.
    Ref: https://datatracker.ietf.org/doc/html/draft-ietf-rmcat-gcc-02 (the rule of WebRTC, which this follows but for the losses)"""
    LEAST = 10_000  # bytes a second: 80 kbit/s

    def __init__(self):
        self.rate, self.begin, self.full, self.when = 100_000.0, True, 0.0, 0.0  # bytes a second; until the first queue; what the way took when it was full
        self.trip, self.queue, self.lost, self.usual = 0.1, 0.0, 0.0, None  # seconds there and back; seconds in a queue; part that is lost, and the least of that lately
        self.low, self.came, self.over, self.cut = collections.deque(), collections.deque(), 0.0, 0.0
        self.trips, self.near = collections.deque(), 0.1  # the shortest trip of each second, and of the last half minute: how long the way is without a queue
        self.stood = 0.0  # the queue when it was cut last
        self.sums, self.last, self.proven = collections.deque(), time.monotonic(), 0.0  # the most that arrived in a second lately

    def really(self, now, seconds=0.7, most=9.0):
        """Bytes in a second that arrived lately. MOST: a longer silence than this counts as this long, so that a moment in which the air stood still does not
        look like a narrow way. What waited then arrives as quickly as the way can."""
        some = [c for c in self.came if c[0] > now - seconds]
        return sum(size for _, size in some[1:]) / max(0.15, sum(min(most, b[0] - a[0]) for a, b in itertools.pairwise(some))) if len(some) > 2 else 0.0

    def start(self, flow):
        """What this way carried last time, in bytes a second: better than any guess to begin with."""
        if self.begin and flow > 0:
            self.rate = min(300_000.0, max(self.LEAST * 2, flow * 0.7))

    def went(self, now, trip):
        """One packet took so long there and back."""
        self.trip = self.trip * 0.9 + trip * 0.1
        if not self.trips or now - self.trips[-1][0] > 1:
            self.trips.append([now, trip])
        self.trips[-1][1] = min(self.trips[-1][1], trip)
        while now - self.trips[0][0] > 30:
            self.trips.popleft()
        self.near = min(t for _, t in self.trips)

    def sure(self):
        """Bytes a second that the way takes for sure: in the beginning no more than twice what has arrived."""
        return min(self.rate, max(20_000, self.proven * 2)) if self.begin else self.rate

    def told(self, now, least, size, good, bad, waiting):
        """The other end has SIZE more bytes. LEAST: the least that a packet was on its way since it said so last, by two clocks that differ. GOOD
        packets came, BAD ones did not. WAITING: more is ready to go out."""
        passed, self.last = min(0.5, now - self.last), now
        if not self.low or now - self.low[-1][0] > 1:
            self.low.append([now, least])
        self.low[-1][1] = min(self.low[-1][1], least)
        while now - self.low[0][0] > 30:
            self.low.popleft()
        self.queue = max(0.0, least - min(v for _, v in self.low))
        self.came.append((now, size))
        self.sums.append((now, good, bad))
        for some, keep in ((self.came, 2), (self.sums, 2)):
            while now - some[0][0] > keep:
                some.popleft()
        all_ = sum(g + b for _, g, b in self.sums)
        if all_ > 30:
            self.lost = max(0, sum(b for *_, b in self.sums)) / all_  # fewer than none for a moment: one that was taken for lost came after all
            self.usual = self.lost if self.usual is None else min(self.lost, self.usual + 0.01 * passed)
        self.over = self.over + min(passed, 0.05) if self.queue > 0.05 else 0.0
        real = sum(size for at, size in self.came if at > now - 0.7) / 0.7  # three packets that come together prove nothing
        self.proven = max(self.proven * 0.97 ** passed, real)
        # The last cut has had time to show. With a long queue that takes as long as the queue is, but if it has not even become shorter by then, it was too little.
        due = now - self.cut > 0.4 + (self.near if self.queue > self.stood * 0.9 else self.trip)
        if (self.over > 0.15 or self.lost > (self.usual or 0) + 0.15) and due:
            self.stood = self.queue
            able = min(self.really(now, 0.7, 0.05) or self.rate, max(self.proven, self.LEAST) * 1.3)
            self.begin, self.full, self.when, self.cut = False, able, now, now
            self.rate = max(self.LEAST, self.rate * 0.6, min(self.rate, able * (0.85 if self.queue < 0.3 else 0.7)))
        elif self.queue < 0.03 and self.lost < (self.usual or 0) + 0.08:
            if self.begin:
                quick = self.really(now, 0.2)
                self.rate = max(self.rate, min(quick * 2, 1_250_000))
            # Quickly back to what the way took, then slowly beyond it. Only what was really sent says that the way takes it.
            part = self.rate / self.full if self.full and now - self.when < 60 else 0.5
            grown = self.rate * (1.5 if part < 0.8 else 1.08) ** passed
            if waiting or grown < real * 1.5:
                self.rate = min(max(self.rate, min(grown, max(real * 1.6, 60_000))), 1_250_000)


class Out:
    """The node's end: takes whole messages and brings each to the other end. MAIN writes to the ssh connection, WAKE says that something changed."""

    def __init__(self, main, wake=lambda: None, twice=False):
        """TWICE, for sound: each packet brings the message before it once more, so that a single lost one is not missed at all. To ask for it again takes longer
        than sound can wait. Ref: https://www.rfc-editor.org/rfc/rfc2198 (the same for telephones)"""
        self.main, self.wake, self.number, self.lock = main, wake, 0, threading.RLock()
        self.twice, self.before = twice, (0, b"")
        self.pace, self.live, self.sock, self.seal, self.far = Pace(), False, None, None, None
        if twice:
            self.pace.LEAST = 20_000  # sound cannot do with less, and it is next to nothing
        self.new, self.again, self.open = collections.deque(), collections.deque(), collections.OrderedDict()  # parts: not sent yet, lost, on their way
        self.left = {}  # number of a message: [content, parts that are not there yet]
        self.waiting, self.flying, self.heard, self.newest, self.top, self.told = 0, 0, 0.0, 0, 0, {}  # bytes that are not there yet, those of them on their way
        self.least, self.asked, self.tries, self.probe = 0, 0.0, 0, False  # PROBE: one packet goes out now, however many are on their way
        self.eager = True  # MAIN waits for room on the way, so it wants to hear of every answer, not only of news. Each time costs a slow computer a turn
        self.sent, self.repeated, self.over = 0, 0, False
        self.gone, self.strays, self.slack, self.strayed = collections.OrderedDict(), 0, 0.0, 0.0  # taken for lost; how many of them came after all; how much longer to wait because of that, and since when
        self.allowed, self.reckoned = 3000.0, time.monotonic()  # bytes that may go out at once, and when that was reckoned last
        self.wakes = 0.0  # when run() looks again by itself
        self.hands = os.pipe()

    MOST = 1000  # messages that are not there yet. Pictures wait at 40 and sound at 50, so it is only a limit for the memory: then ssh brings them

    def offer(self):
        """A socket and a key, for the line that says that the desktop is ready. Nothing where that does not work."""
        try:
            mine = os.environ.get("SSH_CONNECTION", "").split()
            self.client, server = mine[0], mine[2]
            key = secrets.token_bytes(16)
            self.seal, self.sock = Seal(key, 0), door(server)
            self.away = thrower(self.sock)
            return {"port": self.sock.getsockname()[1], "key": key.hex(), "at": server}
        except (OSError, IndexError, AttributeError) as exc:
            return {"none": f"{type(exc).__name__}: {exc}"[:200]}

    def answer(self, port, flow=0):
        """The other end waits at this port. FLOW: see start()."""
        self.pace.start(flow)
        if self.sock and not self.far:
            try:
                self.far = place(self.client, port)
            except OSError:
                return
            threading.Thread(target=self.run, daemon=True).start()

    def send(self, blob):
        with self.lock:
            self.number += 1
            old, self.before = self.before, (self.number, blob)
            if self.sock:  # it may have to go out once more, over the other one: what comes later waits for it
                self.left[self.number] = [blob, set(), old[1] if self.twice and len(blob) + len(old[1]) < PIECE else b""]
                while len(self.left) > (100 if self.newest else 20):
                    first = next(iter(self.left))
                    if self.live and self.left[first][1]:  # not all of it is there yet, and the other end waits for it. Until 2 Jan 2027 it was forgotten, and nothing came any more
                        if len(self.left) <= self.MOST:
                            break
                        self.give_up()
                    del self.left[first]
            if not self.live:
                self.main(HEAD.pack(b"\0", self.number, len(blob)) + blob)
                return
            self.plan(self.number)
            wait = self.push(time.monotonic())  # most pictures go out here as a whole, and nobody has to be woken for that
        if time.monotonic() + wait < self.wakes:
            os.write(self.hands[1], b".")

    def plan(self, number):
        blob = self.left[number][0]
        count = -(-len(blob) // PIECE)
        self.left[number][1] = set(range(count))
        self.new.extend((number, n, count) for n in range(count))
        self.waiting += len(blob)

    def late(self):
        """Seconds that what goes out now has to wait: here and on the way."""
        return self.pace.queue + max(0.0, self.waiting / self.pace.rate - 0.02)

    def give_up(self):
        """No answer: ssh takes over, with all that is not known to be there."""
        with self.lock:
            self.live = False
            for number, (blob, *_) in sorted(self.left.items()):
                self.main(HEAD.pack(b"\0", number, len(blob)) + blob)
            self.new.clear(), self.again.clear(), self.open.clear(), self.gone.clear()
            self.waiting = self.flying = 0
        self.wake()

    def push(self, now):
        """Send what may go out now. Gives the seconds until there is something to do again if no answer comes. Each time that this thread is woken it has to wait
        for its turn, and the thread that packs the pictures waits with it, because both are Python. So a picture goes out in few pieces, and nobody looks in
        between. Measured on 31 Dec 2026 with 60 small pictures, 20 a second: 2.2 to 2.8 turns for each, 3.9 to 5.4 before. On a crowded test computer with 5 Mbit/s
        it was 29 before, and packets made 21 pictures/s where ssh made 24; now both are equal there. How much of that a real node has is not measured.
        Ref: https://docs.python.org/3/glossary.html#term-global-interpreter-lock"""
        speed = self.pace.rate * 2  # each picture is spread over about half the time until the next one
        self.allowed, self.reckoned = min(3000 + speed * 0.025, self.allowed + (now - self.reckoned) * speed), now
        free = self.live and now - self.heard < self.pace.near + 0.4 and self.flying < self.pace.sure() * (self.pace.near + 0.4) + 3000  # more would only wait on the way
        # When all that was on its way got lost, no answer comes, and it counts as on its way for ever. Until 2 Jan 2027 the question had to wait for that as well, and was
        # asked five times at most: then the picture stood still for good. Ref: https://www.rfc-editor.org/rfc/rfc9002 (section 7.5: such a probe is never held back)
        while self.probe and self.live and (self.again or self.new):
            sent = self.part(now)
            self.allowed, self.probe = self.allowed - sent, not sent
        while free and (self.again or self.new) and self.allowed > 0:
            self.allowed -= self.part(now)
        if free and (self.again or self.new):
            return max(0.006, -self.allowed / speed)
        return max(0.005, self.unheard() - now) if self.live and self.open else 1.0

    def unheard(self):
        """Until when an answer to the newest packet should be there."""
        once = self.pace.trip * 2 + 0.05
        return max(next(reversed(self.open.values()))[1], self.asked) + max(once, min(1.0, once * 2 ** self.tries))

    def run(self):
        hello, begun = 0.0, time.monotonic()
        while not self.over:
            now = time.monotonic()
            with self.lock:  # send() may be at work at the same time
                if self.live and self.open and now - max(self.heard, next(iter(self.open.values()))[1]) > GONE:
                    self.give_up()
                if now >= hello:
                    self.throw(HELLO.pack(b"H", 0))
                    hello = now + (0.1 if now - begun < 3 else 1)
                self.look_for_lost(now)
                wait = min(self.push(now), hello - now)
                self.wakes = now + wait
            for f in select.select([self.sock, self.hands[0]], [], [], max(0.0, wait))[0]:
                if f is self.sock:
                    self.hear()
                else:
                    os.read(f, 4096)

    def throw(self, plain):
        """Off it goes. If the card takes no more, it counts as lost."""
        with contextlib.suppress(OSError):
            self.away(self.seal.shut(plain), self.far)
        return self.seal.number

    def part(self, now):
        """The next part: first what was lost."""
        number, n, count = self.again.popleft() if self.again else self.new.popleft()
        known = self.left.get(number)
        if not known or n not in known[1]:
            return 0
        some = known[0][n * PIECE:(n + 1) * PIECE]
        self.sent += 1
        self.flying += len(some)
        more = len(some).to_bytes(2, "big") + some + known[2] if known[2] else some
        self.open[self.throw(PART.pack(b"E" if known[2] else b"D", int(time.monotonic() * 1e5) & 0xffffffff, number, n, count) + more)] = ((number, n, count), now, len(some))
        return len(some) + 80

    def look_for_lost(self, now):
        """Lost is what three later ones have overtaken, or a later one by a quarter of a trip. The last ones of all have nothing behind them. So when no answer
        came for two trips, the newest one goes out once more: the answer to that says what is missing. Each time it waits twice as long, up to a second, since in most cases the
        air stands still, and more packets would not help. Ref: https://www.rfc-editor.org/rfc/rfc9002 (sections 6.1 and 6.2)
        Some ways swap packets by more than that. Then what is only late is sent twice, which takes room, and time of a computer that has none. When one that was
        taken for lost comes after all, the order says nothing any more, and each gets a little longer: SLACK, up to 40 ms, and less again after 10 s without
        such a one. Ref: https://www.rfc-editor.org/rfc/rfc8985 (RACK, section 6.2, which does the same for TCP)"""
        trip = self.pace.trip
        if self.slack and now - self.strayed > 10:
            self.slack, self.strayed = self.slack - 0.004 if self.slack > 0.005 else 0.0, now
        for number, (part, when, some) in list(self.open.items()):
            if number >= self.top:
                break
            if not self.slack and number + 3 <= self.top or self.passed - when > max(0.005, trip / 4) + self.slack:
                self.gone[number] = self.open.pop(number)
                if len(self.gone) > 128:  # the answers go no further back
                    self.gone.popitem(last=False)
                self.flying -= some
                self.again.append(part)
                self.repeated += 1
                self.bad += 1
        if self.live and self.open:
            if now >= self.unheard():
                self.again.appendleft(next(reversed(self.open.values()))[0])
                self.asked, self.tries, self.probe = now, min(5, self.tries + 1), True
                self.repeated += 1

    passed, bad = 0.0, 0  # when the newest packet that came had gone out; lost ones since the last answer

    def hear(self):
        while True:
            try:
                blob, far = self.sock.recvfrom(2048)
            except OSError:
                return
            if not (found := self.seal.open(blob)):
                continue
            number, plain = found
            now, was = time.monotonic(), (self.live, self.told)
            with self.lock:
                if number > self.newest:  # where the newest one came from is where the other end is now
                    self.newest, self.far, self.heard, before, self.live = number, far, now, self.live, True
                    missing = HELLO.unpack(plain[:HELLO.size])[1]  # both kinds begin with it
                    for old in [n for n in self.left if n < missing]:
                        blob, parts, _ = self.left.pop(old)
                        self.waiting -= sum(min(PIECE, len(blob) - n * PIECE) for n in parts)
                    if not before:  # ssh may still be busy with what the other end waits for
                        for waits in sorted(self.left):
                            self.plan(waits)
                if plain[:1] == b"F":
                    self.answered(now, *BACK.unpack(plain[:BACK.size])[2:])
                    if number == self.newest and len(plain) > BACK.size:
                        self.told = json.loads(plain[BACK.size:])
            if self.eager or self.live != was[0] or self.told is not was[1]:
                self.wake()

    def answered(self, now, top, near, further, least, held):
        size = good = 0
        came = lambda back: not back or (near >> back - 1 & 1 if back <= 64 else further >> back - 65 & 1 if back <= 128 else 0)  # noqa: E731
        for number in [n for n in self.gone if n <= top and came(top - n)]:  # not lost, only late
            part, _, some = self.gone.pop(number)
            size, good, self.bad, self.strays = size + some, good + 1, self.bad - 1, self.strays + 1
            self.slack, self.strayed = min(0.04, self.slack + 0.004), now
            if (known := self.left.get(part[0])) and part[1] in known[1]:
                known[1].discard(part[1])
                self.waiting -= some
        for number in [n for n in self.open if n <= top]:
            if not came(top - number):
                continue
            part, when, some = self.open.pop(number)
            size, good, self.flying, self.tries = size + some, good + 1, self.flying - some, 0
            if number == top:
                self.pace.went(now, max(0.001, now - when - held / 1000))
            if number > self.top:
                self.top, self.passed = number, when
            if known := self.left.get(part[0]):
                if part[1] in known[1]:
                    known[1].discard(part[1])
                    self.waiting -= some
        self.look_for_lost(now)
        if good:
            self.least = self.least if least == NONE else least / 1e5
            self.pace.told(now, self.least, size, good, self.bad, bool(self.new))
            self.bad = 0

    def end(self):
        self.over = True
        with contextlib.suppress(OSError):
            os.write(self.hands[1], b".")


class In:
    """This computer's end: takes what comes through ssh and in packets, and gives the messages in order."""

    def __init__(self, main, say):
        """MAIN: the output of ssh. SAY: writes a line to the node."""
        self.here, self.next, self.over, self.change, self.say = {}, 1, False, threading.Condition(), say
        self.sock, self.seal, self.far, self.parts, self.news, self.said, self.heard = None, None, None, {}, None, {}, -9.0
        self.count = collections.Counter()
        threading.Thread(target=self.read, args=(main,), daemon=True).start()

    def read(self, main):
        with contextlib.suppress(OSError, ValueError, struct.error):
            while head := main.read(HEAD.size):
                _, number, size = HEAD.unpack(head)
                data = main.read(size)
                if len(data) < size:
                    break
                self.count["through ssh"] += 1
                self.keep(number, data)
        with self.change:
            self.over = True
            self.change.notify_all()

    def keep(self, number, data):
        with self.change:
            if number >= self.next and number not in self.here:
                self.here[number] = data
                self.change.notify_all()

    def take(self):
        """The next message, or nothing when the ssh connection has ended."""
        with self.change:
            while self.next not in self.here:
                if self.over:
                    return None
                self.change.wait()
            self.next += 1
            return self.here.pop(self.next - 1)

    def meet(self, offer, address, flow=0):
        """The node waits at that port with that key. ADDRESS: where ssh found it, if that is not what the node itself says. FLOW: bytes a second that this way
        carried last time, if that is known."""
        try:
            self.seal, self.far = Seal(bytes.fromhex(offer["key"]), 1), place(address or offer["at"], offer["port"])
            self.sock = door("::" if len(self.far) == 4 else "")
        except (OSError, KeyError, ValueError, AttributeError) as exc:
            return f"{type(exc).__name__}: {exc}"
        self.say({"port": self.sock.getsockname()[1], "flow": round(flow)})
        threading.Thread(target=self.run, daemon=True).start()
        return ""

    def run(self):
        top, had, least, first, since, due, hello, begun, came = 0, 0, None, None, 0, 0.0, 0.0, time.monotonic(), 0.0
        while not self.over:
            now = time.monotonic()
            if since and now >= due or since > 24 or self.news and top:
                extra, self.news = json.dumps(self.news, separators=(",", ":")).encode() if self.news else b"", None
                self.throw(BACK.pack(b"F", self.next, top, had & (1 << 64) - 1, had >> 64 & (1 << 64) - 1, least if least is not None else NONE, min(65535, round((now - came) * 1000))) + extra)
                least, since, due = None, 0, now + (0.02 if had & 255 != 255 else 0.04)  # sooner while something is missing. Each answer costs the node a turn
                hello = now + 1
            elif now >= hello:
                self.throw(HELLO.pack(b"H", self.next))
                hello, self.news = now + (0.1 if not top and now - begun < 3 else 1), self.said or None  # in case that the last one was lost
            wait = min(hello, due if since else hello) - now
            if not select.select([self.sock], [], [], max(0.0, min(wait, 0.02)))[0]:
                continue
            for _ in range(25):
                try:
                    blob = self.sock.recv(2048)
                except OSError:
                    break
                if not (found := self.seal.open(blob)):
                    continue
                (number, plain), now = found, time.monotonic()
                self.heard = now
                if plain[:1] not in b"DE":
                    continue
                back = top - number
                if back >= 0 and (back == 0 or back > 128 or had >> back - 1 & 1):
                    continue  # it came before
                if back > 0:
                    had |= 1 << back - 1
                else:
                    had, top, came = (had << -back | (1 << -back - 1 if top else 0)) & (1 << 128) - 1, number, now
                _, stamp, message, n, count = PART.unpack(plain[:PART.size])
                took = int(now * 1e5) - stamp & 0xffffffff
                first = took if first is None else first
                took = (took - first + 0x80000000 & 0xffffffff) - 0x80000000
                least, since = took if least is None else min(least, took), since + 1
                self.count["packets"] += 1
                some = plain[PART.size:]
                if plain[:1] == b"E":  # and the message before it
                    long = int.from_bytes(some[:2], "big") + 2
                    if message - 1 not in self.here and message - 1 >= self.next:
                        self.count["came twice"] += 1  # and only the second one in time
                    self.gather(message - 1, 0, 1, some[long:])
                    some = some[2:long]
                self.gather(message, n, count, some)
        self.sock.close()

    def gather(self, message, n, count, some):
        if message < self.next or message in self.here or not n < count:
            return
        parts = self.parts.setdefault(message, [None] * count)
        if len(parts) == count and parts[n] is None:
            parts[n] = some
            if None not in parts:
                self.keep(message, b"".join(self.parts.pop(message)))
                self.count["in packets"] += 1
                for old in [m for m in self.parts if m < self.next]:
                    del self.parts[old]

    def throw(self, plain):
        with contextlib.suppress(OSError):
            self.sock.sendto(self.seal.shut(plain), self.far)

    def tell(self, news):
        """A few words for the node in the next packet, or through ssh where packets do not come through. Only the newest count."""
        if self.count["in packets"] and time.monotonic() - self.heard < GONE:
            old = self.news or {}
            self.news, self.said = {**news, "work": news.get("work", 0) + old.get("work", 0)}, {**news, "work": 0}
        else:
            self.say(news)
