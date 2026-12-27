#!/usr/bin/env python3
"""Show this computer's desktop to the control desk of another node with its sound, and pass mouse and keyboard on to it.

node_agent.py runs this on the node, through ssh; nothing listens on the network and nothing is installed. Libraries
that a desktop has anyway do the work, and without them it still works, only slower:
  libXdamage says which part of the screen changed, so nothing is read while nothing moves (else: compare pictures)
  libjpeg makes small pictures while something moves (else: PNG). What stands still is sent once more, exact, as PNG
  libXtst presses the keys; libpulse-simple hears what the speakers play, never the microphone
A few pictures may be on their way at once. The page says which one it has drawn, and that is the brake: a slow
connection gets fewer and rougher pictures, not older ones. VNC does the same with its requests.
Input, one JSON line each:
  {"seen": N}                            the page has drawn picture N
  {"input": [["move", X, Y], ["button", N, DOWN], ["hold", MODIFIER, DOWN], ["key", NAME], ["text", WORDS], ["up"]]}
Output: one JSON line {"n", "w", "h", "rects": [[x, y, w, h, bytes, "png" or "jpeg"], ...]}, then these pictures.
The idea of a desktop inside the app that also shows the nodes is Haven's, an Android app. No code was taken from it.
Ref: https://github.com/GlassHaven/Haven/blob/main/docs/features/desktops.md (license: AGPL-3.0)
Ref: https://www.rfc-editor.org/rfc/rfc6143 (VNC) and https://www.x.org/releases/current/doc/libXtst/xtestlib.html
Ref: https://www.x.org/releases/current/doc/damageproto/damageproto.txt
Ref: https://github.com/libjpeg-turbo/libjpeg-turbo/blob/main/doc/libjpeg.txt
"""
import ctypes
import ctypes.util
import json
import os
import select
import struct
import sys
import threading
import time
import zlib

TILE = 64
KEYS = {"Enter": "Return", "Backspace": "BackSpace", "ArrowLeft": "Left", "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down",
        "PageUp": "Page_Up", "PageDown": "Page_Down", "ContextMenu": "Menu", "PrintScreen": "Print",
        **{k: k for k in ("Tab", "Escape", "Delete", "Insert", "Home", "End", *(f"F{n}" for n in range(1, 13)))}}
HOLD = {"Shift": "Shift_L", "Control": "Control_L", "Alt": "Alt_L", "Meta": "Super_L"}
SHIFT, LOCK, LEVEL3 = 1, 2, 0x80


def png(rows, width, height):
    """A picture from rows of blue, green, red, unused. Ref: https://www.w3.org/TR/png-3/"""
    raw = bytearray(width * height * 3)
    raw[0::3], raw[1::3], raw[2::3] = rows[2::4], rows[1::4], rows[0::4]
    step, view = width * 3, memoryview(raw)
    body = zlib.compress(b"".join(part for y in range(height) for part in (b"\0", view[y * step:(y + 1) * step])), 1)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", body) + chunk(b"IEND", b"")


def changed(old, new, width, height, top=0, bottom=None):
    """The parts that differ between two rows of dots, as x, y, width, height. Whole bands are compared first, because most are the same."""
    line, out = width * 4, []
    old, new = memoryview(old), memoryview(new)
    for y in range(top // TILE * TILE, height if bottom is None else min(height, bottom), TILE):
        tall = min(TILE, height - y)
        if old[y * line:(y + tall) * line] == new[y * line:(y + tall) * line]:
            continue
        hit = [x for x in range(0, line, TILE * 4)
               if any(old[r * line + x:min((r + 1) * line, r * line + x + TILE * 4)] != new[r * line + x:min((r + 1) * line, r * line + x + TILE * 4)] for r in range(y, y + tall))]
        left, right = hit[0] // 4, min(width, hit[-1] // 4 + TILE)
        if out and out[-1][0] == left and out[-1][2] == right - left and out[-1][1] + out[-1][3] == y:
            out[-1][3] += tall
        else:
            out.append([left, y, right - left, tall])
    return out


def cut(data, width, part):
    x, y, w, h = part
    return data if (x, w) == (0, width) and len(data) == w * h * 4 else b"".join(data[(r * width + x) * 4:(r * width + x + w) * 4] for r in range(y, y + h))


class Jpeg:
    """libjpeg.so.62, the version that Fedora and Debian have, without a compiler. The numbers are the places of the fields
    in its jpeg_compress_struct on 64-bit computers; the library refuses to start if the size (520) does not fit."""

    def __init__(self):
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            raise OSError("not a 64-bit computer")
        j = self.j = ctypes.CDLL("libjpeg.so.62")
        ptr, num = ctypes.c_void_p, ctypes.c_int
        j.jpeg_std_error.argtypes, j.jpeg_std_error.restype = [ptr], ptr
        j.jpeg_CreateCompress.argtypes, j.jpeg_mem_dest.argtypes = [ptr, num, ctypes.c_size_t], [ptr, ptr, ptr]
        j.jpeg_set_defaults.argtypes = j.jpeg_finish_compress.argtypes = [ptr]
        j.jpeg_set_quality.argtypes, j.jpeg_start_compress.argtypes = [ptr, num, num], [ptr, num]
        j.jpeg_write_scanlines.argtypes, j.jpeg_write_scanlines.restype = [ptr, ptr, ctypes.c_uint], ctypes.c_uint
        self.free = ctypes.CDLL(None).free
        self.free.argtypes = [ptr]
        self.errors, self.c = ctypes.create_string_buffer(1024), ctypes.create_string_buffer(520)
        ctypes.c_void_p.from_buffer(self.c, 0).value = j.jpeg_std_error(self.errors)
        j.jpeg_CreateCompress(self.c, 62, 520)

    def make(self, data, width, part, quality):
        """One part of a desktop that is WIDTH dots wide."""
        x, y, w, h = part
        out, size = ctypes.c_void_p(), ctypes.c_ulong()
        self.j.jpeg_mem_dest(self.c, ctypes.byref(out), ctypes.byref(size))
        struct.pack_into("=IIii", self.c, 48, w, h, 4, 9)  # width, height, four bytes for each dot: blue, green, red, unused
        self.j.jpeg_set_defaults(self.c)
        self.j.jpeg_set_quality(self.c, quality, 1)
        struct.pack_into("=i", self.c, 276, 1)  # the fast transform
        base = ctypes.addressof(ctypes.c_char.from_buffer(data)) + (y * width + x) * 4
        rows, done = (ctypes.c_void_p * h)(*range(base, base + h * width * 4, width * 4)), 0
        self.j.jpeg_start_compress(self.c, 1)
        while done < h:
            done += self.j.jpeg_write_scanlines(self.c, ctypes.byref(rows, done * 8), h - done)
        self.j.jpeg_finish_compress(self.c)
        try:
            return ctypes.string_at(out, size.value)
        finally:
            self.free(out)


class Image(ctypes.Structure):  # the start of XImage. Ref: https://www.x.org/releases/current/doc/libX11/libX11/libX11.html
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int), ("format", ctypes.c_int), ("data", ctypes.c_void_p),
                ("byte_order", ctypes.c_int), ("unit", ctypes.c_int), ("bit_order", ctypes.c_int), ("pad", ctypes.c_int), ("depth", ctypes.c_int),
                ("line", ctypes.c_int), ("bits", ctypes.c_int)]


class Screen:
    def __init__(self):
        x = self.x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        ptr, num = ctypes.c_void_p, ctypes.c_ulong
        x.XOpenDisplay.restype = ptr
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise SystemExit("cannot open the display there")
        x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [ptr], num
        x.XGetImage.argtypes, x.XGetImage.restype = [ptr, num, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, num, ctypes.c_int], ctypes.POINTER(Image)
        x.XDestroyImage.argtypes = [ctypes.POINTER(Image)]
        x.XGetGeometry.argtypes = [ptr, num] + [ptr] * 7
        x.XSync.argtypes = [ptr, ctypes.c_int]
        x.XStringToKeysym.restype = num
        x.XkbKeycodeToKeysym.argtypes, x.XkbKeycodeToKeysym.restype = [ptr, ctypes.c_ubyte, ctypes.c_int, ctypes.c_int], num
        x.XkbGetState.argtypes = [ptr, ctypes.c_uint, ptr]
        x.XChangeKeyboardMapping.argtypes = [ptr, ctypes.c_int, ctypes.c_int, ptr, ctypes.c_int]
        self.quiet = ctypes.CFUNCTYPE(ctypes.c_int, ptr, ptr)(lambda *_: 0)  # the size may change while we ask
        x.XSetErrorHandler(self.quiet)
        self.root = x.XDefaultRootWindow(self.d)
        try:
            t = self.t = ctypes.CDLL(ctypes.util.find_library("Xtst") or "libXtst.so.6")
            t.XTestFakeKeyEvent.argtypes = t.XTestFakeButtonEvent.argtypes = [ptr, ctypes.c_uint, ctypes.c_int, num]
            t.XTestFakeMotionEvent.argtypes = [ptr, ctypes.c_int, ctypes.c_int, ctypes.c_int, num]
        except OSError:
            self.t = None  # looking still works
        self.held, self.pressed, self.tables, self.spare, self.size = {}, set(), {}, 0, (0, 0)

    def watch(self):
        """Ask the X server to say when something changes, if it can."""
        try:
            self.dm, self.fx = (ctypes.CDLL(ctypes.util.find_library(n) or f"lib{n}.so.{v}") for n, v in (("Xdamage", 1), ("Xfixes", 3)))
        except OSError:
            return False
        ptr, num, first, spare = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int(), ctypes.c_int()
        for f in (self.dm.XDamageQueryExtension, self.fx.XFixesQueryExtension):
            f.argtypes = [ptr, ptr, ptr]
        if not self.fx.XFixesQueryExtension(self.d, ctypes.byref(first), ctypes.byref(spare)) or not self.dm.XDamageQueryExtension(self.d, ctypes.byref(first), ctypes.byref(spare)):
            return False
        self.dm.XDamageCreate.argtypes, self.dm.XDamageCreate.restype = [ptr, num, ctypes.c_int], num
        self.dm.XDamageSubtract.argtypes = [ptr, num, num, num]
        self.fx.XFixesCreateRegion.argtypes, self.fx.XFixesCreateRegion.restype = [ptr, ptr, ctypes.c_int], num
        self.fx.XFixesFetchRegionAndBounds.argtypes, self.fx.XFixesFetchRegionAndBounds.restype = [ptr, num, ptr, ptr], ptr
        self.x.XFree.argtypes = self.x.XPending.argtypes = [ptr]
        self.x.XNextEvent.argtypes = [ptr, ptr]
        self.region = self.fx.XFixesCreateRegion(self.d, None, 0)
        self.damage = self.dm.XDamageCreate(self.d, self.root, 3)  # one message when something changed, until it is fetched
        self.x.XSync(self.d, 0)
        return bool(self.damage)

    def told(self):
        """Has the X server said that something changed?"""
        event, some = (ctypes.c_long * 24)(), False
        while self.x.XPending(self.d):
            self.x.XNextEvent(self.d, event)
            some = True
        return some

    def where(self):
        """The part of the screen that changed since the last call: x, y, width, height."""
        self.dm.XDamageSubtract(self.d, self.damage, 0, self.region)
        count, box = ctypes.c_int(), (ctypes.c_short * 4)()
        rows = self.fx.XFixesFetchRegionAndBounds(self.d, self.region, ctypes.byref(count), box)
        if rows:
            self.x.XFree(rows)
        x, y, w, h = box[0], box[1], box[2] & 0xFFFF, box[3] & 0xFFFF
        left, top = max(0, x), max(0, y)
        return left, top, min(x + w, self.size[0]) - left, min(y + h, self.size[1]) - top

    def measure(self):
        a, b, w, h = (ctypes.c_uint() for _ in range(4))
        root, border, depth = ctypes.c_ulong(), ctypes.c_uint(), ctypes.c_uint()
        self.x.XGetGeometry(self.d, self.root, *(ctypes.byref(v) for v in (root, a, b, w, h, border, depth)))
        return w.value, h.value

    def grab(self, part=None):
        """The dots of the desktop or of one part, or nothing while its size changes."""
        x, y, w, h = part or (0, 0, *self.measure())
        image = self.x.XGetImage(self.d, self.root, x, y, w, h, 0xFFFFFFFF, 2)
        if not image:
            return None
        try:
            i = image.contents
            if i.bits != 32 or i.byte_order != 0 or i.line != i.width * 4:
                raise SystemExit(f"that desktop has {i.depth} bits for each dot in a form that this viewer does not know")
            if not part:
                self.size = (i.width, i.height)
            return ctypes.string_at(i.data, i.line * i.height)
        finally:
            self.x.XDestroyImage(image)

    def state(self):
        """The active layout, and which of Shift, Caps Lock and the rest are on."""
        now = ctypes.create_string_buffer(64)
        self.x.XkbGetState(self.d, 0x100, now)
        return now.raw[0], now.raw[6]

    def code(self, sym, group=0):
        """The key and level that make this sign in the layout there. One that no key makes borrows an unused key."""
        if group not in self.tables:
            self.tables[group] = table = {}
            for level in range(4):
                for code in range(8, 256):
                    found = self.x.XkbKeycodeToKeysym(self.d, code, group, level)
                    if found:
                        table.setdefault(found, (code, level))
        if sym in self.tables[group]:
            return self.tables[group][sym]
        if not self.spare:
            self.spare = next((c for c in range(255, 8, -1) if not any(self.x.XkbKeycodeToKeysym(self.d, c, 0, n) for n in range(4))), 0)
        if not self.spare:
            return 0, 0
        self.lend(sym)
        return self.spare, 0

    def lend(self, sym):
        self.x.XChangeKeyboardMapping(self.d, self.spare, 2, (ctypes.c_ulong * 2)(sym, sym), 1)
        self.x.XSync(self.d, 0)
        time.sleep(0.05)  # programs read the new keyboard first

    def named(self, name):
        return self.x.XStringToKeysym(name.encode())

    def tap(self, sym):
        group, mods = self.state()
        code, level = self.code(sym, group)
        if not code:
            return
        letter = 0x41 <= sym <= 0x5A or 0x61 <= sym <= 0x7A or 0xC0 <= sym <= 0xFE
        shift = bool(level & 1) != bool(letter and mods & LOCK)
        around = []
        if code != self.spare and sym < 0xFE00 and shift != bool(mods & SHIFT):  # Shift+Home and the like keep Shift
            around += [(self.code(self.named("Shift_L"), group)[0], int(shift))]
        if level > 1 and not mods & LEVEL3:
            around += [(self.code(self.named("ISO_Level3_Shift"), group)[0], 1)]
        for key, down in around:
            self.t.XTestFakeKeyEvent(self.d, key, down, 0)
        self.t.XTestFakeKeyEvent(self.d, code, 1, 0)
        self.t.XTestFakeKeyEvent(self.d, code, 0, 0)
        for key, down in reversed(around):
            self.t.XTestFakeKeyEvent(self.d, key, 1 - down, 0)

    def do(self, event):
        kind, rest = event[0], event[1:]
        if kind == "move" and self.size[0]:
            x, y = (max(0, min(int(v), limit - 1)) for v, limit in zip(rest, self.size))
            self.t.XTestFakeMotionEvent(self.d, -1, x, y, 0)
        elif kind == "button" and rest[0] in range(1, 10):
            self.t.XTestFakeButtonEvent(self.d, rest[0], int(bool(rest[1])), 0)
            (self.pressed.add if rest[1] else self.pressed.discard)(rest[0])
        elif kind == "hold" and rest[0] in HOLD and bool(rest[1]) != (rest[0] in self.held):
            code = self.held.pop(rest[0], 0) or self.code(self.named(HOLD[rest[0]]))[0]
            self.t.XTestFakeKeyEvent(self.d, code, int(bool(rest[1])), 0)
            if rest[1]:
                self.held[rest[0]] = code
        elif kind == "key" and rest[0] in KEYS:
            self.tap(self.named(KEYS[rest[0]]))
        elif kind == "key" and len(rest[0]) == 1 or kind == "text":
            for c in rest[0]:
                n = ord(c)
                self.tap(self.named({"\n": "Return", "\t": "Tab"}[c]) if c in "\n\t" else n if 32 <= n < 127 or 160 <= n < 256 else 0x20AC if c == "€" else 0x1000000 + n)
                if kind == "text":
                    self.x.XSync(self.d, 0)
                    time.sleep(0.008)
        elif kind == "up":
            self.release()

    def release(self):
        """No key or button stays pressed when you leave or the connection ends."""
        for name in list(self.held):
            self.do(["hold", name, 0])
        for button in list(self.pressed):
            self.do(["button", button, 0])
        self.x.XSync(self.d, 0)

    def end(self):
        if self.t:
            self.release()
        if self.spare:
            self.lend(0)


class Stream:
    """What the page sees, and what it is still missing."""

    def __init__(self, screen):
        self.screen, self.now, self.size = screen, None, None
        try:
            self.jpeg = Jpeg()
        except (OSError, AttributeError):
            self.jpeg = None
        self.damage = screen.watch()
        self.quality, self.delay, self.sent, self.seen, self.times = 80, 0.0, 0, 0, {}
        self.rough = {}  # parts that were sent as JPEG: (row, column) of 64 dots: when
        self.missed = 0

    def drawn(self, number):
        """The page has drawn this picture. How long that took tells how fast the connection is."""
        for n in [n for n in self.times if n <= number]:
            took = time.monotonic() - self.times.pop(n)
            self.delay = self.delay * 0.8 + took * 0.2
        self.seen = max(self.seen, number)
        self.quality = max(35, self.quality - 5) if self.delay > 0.2 else min(80, self.quality + 1) if self.delay < 0.1 else self.quality

    def room(self):
        """May another picture go out? Several, so that the way there and back does not limit the number for each second."""
        return self.sent - self.seen < (1 if self.delay > 0.5 else 2 if self.delay > 0.2 else 5)

    def look(self, whole=False):
        """Read what changed and say which parts differ from what the page has."""
        if self.now is None or whole or not self.damage or self.screen.measure() != self.size:
            if self.damage:
                self.screen.where()
            new = self.screen.grab()
            if new is None:
                return []
            if self.now is None or self.size != self.screen.size:
                self.now, self.size, self.rough = bytearray(new), self.screen.size, {}
                return [[0, 0, *self.size]]
            parts = changed(self.now, new, *self.size)
            if parts:
                self.now = bytearray(new)
            return parts
        x, y, w, h = part = self.screen.where()
        if w <= 0 or h <= 0:
            return []
        data = self.screen.grab(part)
        if data is None:
            return []
        wide, new = self.size[0], bytearray(self.now)
        if w == wide:
            new[y * wide * 4:(y + h) * wide * 4] = data
        else:
            for r in range(h):
                new[((y + r) * wide + x) * 4:((y + r) * wide + x + w) * 4] = data[r * w * 4:(r + 1) * w * 4]
        parts = changed(self.now, new, *self.size, y, y + h)
        self.now = new
        return parts

    def pack(self, parts, exact=False):
        rows, now = [], time.monotonic()
        for part in parts:
            x, y, w, h = part
            places = [(r, c) for r in range(y // TILE, (y + h - 1) // TILE + 1) for c in range(x // TILE, (x + w - 1) // TILE + 1)]
            if self.jpeg and not exact and w * h > 4 * TILE * TILE:
                rows.append((part, self.jpeg.make(self.now, self.size[0], part, self.quality), "jpeg"))
                self.rough.update(dict.fromkeys(places, now))
            else:
                rows.append((part, png(cut(self.now, self.size[0], part), w, h), "png"))
                for p in places:
                    self.rough.pop(p, None)
        return rows

    def still(self):
        """Rough parts that have not changed for 0.4 s, two rows at a time so that nothing else has to wait long."""
        old, parts = time.monotonic() - 0.4, []
        for r in sorted({r for (r, c), when in self.rough.items() if when < old})[:2]:
            columns = [c for (row, c), when in self.rough.items() if row == r and when < old]
            x, y = min(columns) * TILE, r * TILE
            parts.append([x, y, min(self.size[0], (max(columns) + 1) * TILE) - x, min(TILE, self.size[1] - y)])
        return parts

    def head(self, rows):
        self.sent += 1
        self.times[self.sent] = time.monotonic()
        return {"n": self.sent, "w": self.size[0], "h": self.size[1], "rects": [[*part, len(data), kind] for part, data, kind in rows]}


def serve():
    screen, out = Screen(), sys.stdout.buffer
    stream, rest = Stream(screen), b""
    ears = [0, screen.x.XConnectionNumber(ctypes.c_void_p(screen.d))] if stream.damage else [0]
    dirty, due, full, pause, spoke = True, 0.0, 0.0, 0.05, time.monotonic()

    def send(head, parts=()):
        out.write(json.dumps(head).encode() + b"\n" + b"".join(parts))
        out.flush()
    send({"ready": 1, "control": bool(screen.t)})
    try:
        while True:
            now = time.monotonic()
            # Wait for the page, for the X server, or for the next thing that is planned.
            plan = [spoke + 10]
            if stream.room():
                plan += [due if dirty or not stream.damage else max(due, full)]
                plan += [max(due, min(stream.rough.values()) + 0.41)] if stream.rough else []
            ready = select.select(ears if not dirty else ears[:1], [], [], max(0, min(plan) - now) if not screen.x.XPending(ctypes.c_void_p(screen.d)) or dirty else 0)[0]
            if 0 in ready:
                data = os.read(0, 65536)
                if not data:
                    return
                *lines, rest = (rest + data).split(b"\n")
                for want in map(json.loads, filter(None, lines)):
                    if want.get("seen"):
                        stream.drawn(int(want["seen"]))
                    for event in want.get("input", []) if screen.t else []:
                        screen.do(event)
                        screen.x.XSync(screen.d, 0)
                        due, pause = min(due, time.monotonic() + 0.015), 0.03  # what you did shows quickly
            if stream.damage and screen.told():
                dirty = True
            now = time.monotonic()
            if now - spoke > 10 and stream.size:
                send(stream.head([]))  # so that both ends notice when the other one is gone
                spoke = now
            if now < due or not stream.room():
                continue
            rows, whole = [], now > full
            if dirty or whole or not stream.damage:
                quiet = not dirty and stream.damage and stream.now is not None
                dirty, parts = False, stream.look(whole)
                if whole:
                    full = now + 2  # some programs draw past the X server's notice, so compare everything now and then
                    if quiet and parts and not screen.told():
                        stream.missed += 1
                        if stream.missed > 2:  # it cannot be relied on here
                            stream.damage, ears = False, [0]
                rows = stream.pack(parts)
            if not rows and stream.rough:
                rows = stream.pack(stream.still(), exact=True)
            took = time.monotonic() - now
            if rows:
                send(stream.head(rows), [r[1] for r in rows])
                spoke = time.monotonic()
                pause = 1 / 60
            elif not stream.damage:
                pause = min(0.4, pause * 1.2)
            # At most 60 for each second, and at most 4/5 of one processor of that computer.
            due = now + max(pause if rows or not stream.damage else 1 / 60, took * 1.25)
    finally:
        screen.end()


def listen():
    """What the speakers of this computer play: 48000 times a second, two channels of 16 bits, in pieces of 20 ms.
    Ref: https://www.freedesktop.org/software/pulseaudio/doxygen/simple.html"""
    class Spec(ctypes.Structure):
        _fields_ = [("format", ctypes.c_int), ("rate", ctypes.c_uint32), ("channels", ctypes.c_uint8)]
    try:
        p, names = ctypes.CDLL("libpulse-simple.so.0"), ctypes.CDLL("libpulse.so.0")
    except OSError:
        raise SystemExit("no sound: the library libpulse-simple is not installed there (Fedora: sudo dnf install pulseaudio-libs)") from None
    p.pa_simple_new.restype, names.pa_strerror.restype = ctypes.c_void_p, ctypes.c_char_p
    p.pa_simple_new.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int] + [ctypes.c_char_p] * 2 + [ctypes.c_void_p] * 4
    p.pa_simple_read.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    piece, error, out = ctypes.create_string_buffer(3840), ctypes.c_int(), sys.stdout.buffer
    spec, sizes = Spec(3, 48000, 2), (ctypes.c_uint32 * 5)(*[0xFFFFFFFF] * 4, len(piece))
    # 2: record. The monitor of the speakers is what they play; a microphone is another source and is never opened.
    link = p.pa_simple_new(None, b"xlab", 2, b"@DEFAULT_MONITOR@", b"for the control desk", ctypes.byref(spec), None, sizes, ctypes.byref(error))
    if not link:
        raise SystemExit(f"no sound server of yours answers there ({(names.pa_strerror(error) or b'unknown').decode()}). Is somebody logged in at its screen as you?")

    def until_gone():
        while sys.stdin.buffer.read(4096):
            pass
        os._exit(0)
    threading.Thread(target=until_gone, daemon=True).start()
    out.write(b'{"ready": 1}\n')
    out.flush()
    silent, nothing = 0, bytes(len(piece))
    while p.pa_simple_read(link, piece, len(piece), ctypes.byref(error)) == 0:
        silent = silent + 1 if piece.raw == nothing else 0
        if silent < 25 or silent % 500 == 0:  # silence is not sent, except once in 10 s to notice when nobody listens
            out.write(piece.raw)
            out.flush()
    raise SystemExit("the sound ended: " + (names.pa_strerror(error) or b"unknown").decode())
# END screen.py
