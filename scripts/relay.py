#!/usr/bin/env python3
"""Brings windows from node to node inside one ordinary ssh command, without the forwarding of the ssh server. Used by nodes.py.

Until 28 Dec 2026 windows went through "ssh -L" and "ssh -Y". Both need the ssh server's consent, and two things take it away:
  * "X11Forwarding no" or "AllowTcpForwarding no" in its settings, as ssh-harden.py of opencode-deepseek-jev writes the first;
  * the SELinux rules of newer Fedora releases, which do not let sshd itself connect to a socket such as that of the X server.
A command that you start through ssh runs as you, so it may do both. This is such a command.

One side listens like an X server, the other one connects to the real one. In between, all connections share the input and
output of the command, in frames: number of the connection, what it is, length, data. No connection may have more than CREDIT
bytes on the way that its other end has not taken yet, so a program that hangs holds up nobody else.

The key of a desktop never leaves its computer. The other side gets a key that is made up for this one use; whoever connects
with it gets the real one put in its place, and everybody else is refused. ssh -X does the same.

Ref: https://www.x.org/releases/current/doc/xproto/x11protocol.html#Connection_Setup
     https://www.x.org/releases/current/doc/man/man3/Xau.3.xhtml
     https://man.openbsd.org/ssh#Y
"""
import contextlib
import json
import os
import select
import socket
import struct
import time

HEAD = struct.Struct(">IBI")
OPEN, DATA, CLOSE, TAKEN, HELLO = range(5)
PIECE, CREDIT, FULL = 1 << 16, 1 << 20, 1 << 22  # bytes: of one frame, on the way for one connection, waiting for all of them
KIND = b"MIT-MAGIC-COOKIE-1"


def key_of(file, number):
    """The key of a display from an Xauthority file."""
    try:
        with open(file, "rb") as f:
            data = f.read()
    except OSError:
        return ""
    found, at = "", 0
    while at + 2 <= len(data):
        family, at, parts = int.from_bytes(data[at:at + 2], "big"), at + 2, []
        for _ in range(4):
            size = int.from_bytes(data[at:at + 2], "big")
            parts.append(data[at + 2:at + 2 + size])
            at += 2 + size
        address, shown, kind, key = parts
        if kind == KIND and shown in (b"", number.encode()) and (family == 0xFFFF or family == 256 and address == socket.gethostname().encode()):
            found = key.hex()
    return found


def key_file(path, number, key):
    """An Xauthority file with this one key: for this computer by name, and for any."""
    def field(b):
        return struct.pack(">H", len(b)) + b
    rows = [struct.pack(">H", family) + field(host) + field(str(number).encode()) + field(KIND) + field(bytes.fromhex(key)) for family, host in ((256, socket.gethostname().encode()), (0xFFFF, b""))]
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(b"".join(rows))


def listen():
    """A free display number, and what listens there. It is a network display, as with ssh -X, because programs then do not
    try to share memory or a graphics card with it. Only this computer can reach it."""
    for number in range(100, 200):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", 6000 + number))
            s.listen(64)
            return number, s
        except OSError:
            s.close()
    raise SystemExit("too many windows are open on other nodes")


def connect(display):
    """To the X server of this display, as programs do it."""
    host, _, rest = display.rpartition(":")
    number = int(rest.split(".")[0])
    if host and host != "unix":
        return socket.create_connection((host, 6000 + number), 5)
    for path in (f"/tmp/.X11-unix/X{number}", f"\0/tmp/.X11-unix/X{number}"):
        s = socket.socket(socket.AF_UNIX)
        try:
            s.connect(path)
            return s
        except OSError as exc:
            s.close()
            problem = exc
    raise problem


def key_for(env):
    return key_of(env.get("XAUTHORITY") or os.path.expanduser("~/.Xauthority"), env["DISPLAY"].rpartition(":")[2].split(".")[0])


def padded(b):
    return b + bytes(-len(b) % 4)


def greeting(key):
    """The first words of a program to an X server."""
    kind, key = (KIND, bytes.fromhex(key)) if key else (b"", b"")
    return struct.pack("<BxHHHH2x", ord("l"), 11, 0, len(kind), len(key)) + padded(kind) + padded(key)


def swap(data, given, real):
    """Put the real key into the first words of a program. Gives nothing while they are not complete, and False if it
    does not know the key that was given out."""
    if len(data) < 12:
        return None
    order = {ord("l"): "<", ord("B"): ">"}.get(data[0])
    if not order:
        return False
    major, minor, name, size = struct.unpack(order + "HHHH", data[2:10])
    end = 12 + len(padded(bytes(name))) + len(padded(bytes(size)))
    if name > 256 or size > 256:
        return False
    if len(data) < end:
        return None
    start = 12 + len(padded(bytes(name)))
    if bytes(data[12:12 + name]) != KIND or bytes(data[start:start + size]) != given:
        return False
    kind = KIND if real else b""
    return struct.pack("BB", data[0], 0) + struct.pack(order + "HHHH2x", major, minor, len(kind), len(real)) + padded(kind) + padded(real) + bytes(data[end:])


def whole(s, size):
    """So many bytes, or fewer if the other side ends. MSG_WAITALL does not wait on a socket with a time limit."""
    data = b""
    while len(data) < size and (more := s.recv(size - len(data))):
        data += more
    return data


def knock(env):
    """Does this display accept a program? Nothing is opened on it. Gives the reason if not, in the words of the X server."""
    try:
        with connect(env["DISPLAY"]) as s:
            s.settimeout(15)
            s.sendall(greeting(key_for(env)))
            head = whole(s, 8)
            if len(head) < 8:
                return "the connection was closed at once"
            if head[0] == 1:
                return ""
            return whole(s, head[1]).decode(errors="replace").strip() or "it refused without a reason"
    except (OSError, ValueError) as exc:
        return getattr(exc, "strerror", None) or str(exc) or type(exc).__name__


def say_hello(out, key):
    data = json.dumps({"key": key}).encode()
    os.write(out, HEAD.pack(0, HELLO, len(data)) + data)


def hear_hello(inp, seconds):
    """Wait for the other side to be ready. Gives the key that it made up, or nothing if it ended before."""
    data, until = b"", time.monotonic() + seconds
    while True:
        at = data.find(HEAD.pack(0, HELLO, 0)[:5])  # a shell there may print a greeting of its own first
        if at >= 0 and len(data) >= at + HEAD.size:
            size = HEAD.unpack_from(data, at)[2]
            if len(data) >= at + HEAD.size + size:
                return json.loads(data[at + HEAD.size:at + HEAD.size + size])["key"]
        if not select.select([inp], [], [], max(0, until - time.monotonic()))[0]:
            return None
        more = os.read(inp, 1)  # one at a time: what follows belongs to the relay
        if not more:
            return None
        data += more


class Stream:
    def __init__(self, sock, first=None):
        self.sock, self.first = sock, first  # FIRST: what came until the key could be put in place
        self.out, self.credit, self.ending = bytearray(), CREDIT, False
        sock.setblocking(False)
        if sock.family == socket.AF_INET:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


class Relay:
    """INP and OUT lead to the other side. One side has a LISTENER; the other one DIAL, which gives a connection to the X
    server, and KEYS: the one that was given out and the real one."""

    def __init__(self, inp, out, listener=None, dial=None, keys=None):
        self.inp, self.out, self.listener, self.dial, self.keys = inp, out, listener, dial, keys
        self.streams, self.waiting, self.heard, self.count = {}, bytearray(), bytearray(), 0
        self.awake, self.wake = os.pipe()
        for fd in (inp, out):
            os.set_blocking(fd, False)

    def stop(self):
        with contextlib.suppress(OSError):
            os.write(self.wake, b"x")

    def send(self, number, what, data=b"", size=None):
        self.waiting += HEAD.pack(number, what, len(data) if size is None else size) + data

    def drop(self, number, tell=True):
        s = self.streams.pop(number, None)
        if s:
            s.sock.close()
            if tell:
                self.send(number, CLOSE)

    def write(self, number, s):
        try:
            n = s.sock.send(s.out)
        except BlockingIOError:
            return
        except OSError:
            self.drop(number)
            return
        del s.out[:n]
        self.send(number, TAKEN, size=n)
        if s.ending and not s.out:
            self.drop(number, tell=False)

    def frame(self, number, what, size, data):
        s = self.streams.get(number)
        if what == OPEN and self.dial:
            try:
                self.streams[number] = Stream(self.dial(), bytearray())
            except (OSError, ValueError):
                self.send(number, CLOSE)
        elif s and what == TAKEN:
            s.credit += size
        elif s and what == CLOSE:
            s.ending = True
            if not s.out:
                self.drop(number, tell=False)
        elif s and what == DATA:
            if s.first is not None:
                s.first += data
                ready = swap(s.first, *self.keys)
                if ready is False:
                    self.drop(number)
                if not ready:
                    return
                # The real key may be shorter than the other one; what the other side counts is what it has sent.
                if len(s.first) > len(ready):
                    self.send(number, TAKEN, size=len(s.first) - len(ready))
                data, s.first = ready, None
            s.out += data

    def run(self):
        """Until the other side is gone, or stop()."""
        try:
            while True:
                room = len(self.waiting) < FULL
                reads = [self.inp, self.awake, *([self.listener] if self.listener else []), *(s.sock for s in self.streams.values() if room and s.credit > 0 and not s.ending)]
                writes = [*([self.out] if self.waiting else []), *(s.sock for s in self.streams.values() if s.out)]
                can_read, can_write, _ = select.select(reads, writes, [])
                if self.awake in can_read:
                    return
                if self.inp in can_read:
                    more = os.read(self.inp, PIECE)
                    if not more:
                        return
                    self.heard += more
                    while len(self.heard) >= HEAD.size:
                        number, what, size = HEAD.unpack_from(self.heard)
                        end = HEAD.size + (size if what in (DATA, HELLO) else 0)
                        if len(self.heard) < end:
                            break
                        data = bytes(self.heard[HEAD.size:end])
                        del self.heard[:end]
                        self.frame(number, what, size, data)
                if self.listener in can_read:
                    with contextlib.suppress(OSError):
                        sock, _ = self.listener.accept()
                        self.count += 1
                        self.streams[self.count] = Stream(sock)
                        self.send(self.count, OPEN)
                for number, s in list(self.streams.items()):
                    if s.sock in can_write:
                        self.write(number, s)
                    if s.sock in can_read and number in self.streams:
                        try:
                            data = s.sock.recv(min(PIECE, s.credit))
                        except BlockingIOError:
                            continue
                        except OSError:
                            data = b""
                        if data:
                            s.credit -= len(data)
                            self.send(number, DATA, data)
                        else:
                            self.drop(number)
                if self.out in can_write:
                    with contextlib.suppress(BlockingIOError):
                        del self.waiting[:os.write(self.out, self.waiting[:PIECE])]
        except OSError:
            return  # the connection broke
        finally:
            for number in list(self.streams):
                self.drop(number, tell=False)
            if self.listener:
                self.listener.close()
# END relay.py
