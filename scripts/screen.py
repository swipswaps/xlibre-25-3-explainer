#!/usr/bin/env python3
"""Show this computer's desktop to the control desk of another node, and pass mouse and keyboard on to it.

node_agent.py runs this on the node, through ssh; nothing listens on the network and nothing is installed. The two
sides take turns, as in VNC: the page asks for the next picture when it has drawn the last one, so a slow connection
never piles up old pictures. Only the parts that changed are sent.
Input, one JSON line each:
  {"next": 1, "full": 0}                 the next picture; it waits up to 20 s for a change
  {"input": [["move", X, Y], ["button", N, DOWN], ["hold", MODIFIER, DOWN], ["key", NAME], ["text", WORDS], ["up"]]}
Output: one JSON line {"w", "h", "rects": [[x, y, w, h, bytes], ...]}, then the PNG pictures of these parts.
The idea of a desktop inside the app that also shows the nodes is Haven's, an Android app. No code was taken from it.
Ref: https://github.com/GlassHaven/Haven/blob/main/docs/features/desktops.md (license: AGPL-3.0)
Ref: https://www.rfc-editor.org/rfc/rfc6143 (VNC) and https://www.x.org/releases/current/doc/libXtst/xtestlib.html
"""
import ctypes
import ctypes.util
import json
import os
import select
import struct
import sys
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


def changed(old, new, width, height):
    """The parts that differ, as x, y, width, height. Whole bands are compared first, because most are the same."""
    line, out = width * 4, []
    old, new = memoryview(old), memoryview(new)
    for y in range(0, height, TILE):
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

    def grab(self):
        """All dots of the desktop, or nothing while its size changes."""
        a, b, w, h = (ctypes.c_uint() for _ in range(4))
        root, border, depth = ctypes.c_ulong(), ctypes.c_uint(), ctypes.c_uint()
        self.x.XGetGeometry(self.d, self.root, *(ctypes.byref(v) for v in (root, a, b, w, h, border, depth)))
        image = self.x.XGetImage(self.d, self.root, 0, 0, w.value, h.value, 0xFFFFFFFF, 2)
        if not image:
            return None
        try:
            i = image.contents
            if i.bits != 32 or i.byte_order != 0 or i.line != i.width * 4:
                raise SystemExit(f"that desktop has {i.depth} bits for each dot in a form that this viewer does not know")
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


def serve():
    screen, out = Screen(), sys.stdout.buffer
    last, size, wanted, asked, look, pause, rest = None, None, False, 0.0, 0.0, 0.05, b""

    def send(head, parts=()):
        out.write(json.dumps(head).encode() + b"\n" + b"".join(parts))
        out.flush()
    send({"ready": 1, "control": bool(screen.t)})
    try:
        while True:
            now = time.monotonic()
            if select.select([0], [], [], max(0, look - now) if wanted else None)[0]:
                data = os.read(0, 65536)
                if not data:
                    return
                *lines, rest = (rest + data).split(b"\n")
                for want in map(json.loads, filter(None, lines)):
                    if want.get("next"):
                        wanted, asked = True, time.monotonic()
                        last = None if want.get("full") else last
                    for event in want.get("input", []) if screen.t else []:
                        screen.do(event)
                        screen.x.XSync(screen.d, 0)
                        pause, look = 0.03, min(look, time.monotonic() + 0.03)  # what you did shows quickly; never later than planned
                continue
            # Look often while something moves, and seldom on a still desktop: each look costs that computer time.
            new = screen.grab()
            if new is not None:
                if last is None or size != screen.size:
                    parts = [[0, 0, *screen.size]]
                else:
                    parts = changed(last, new, *size)
                if parts or time.monotonic() - asked > 20:
                    pictures = [png(cut(new, screen.size[0], p), p[2], p[3]) for p in parts]
                    send({"w": screen.size[0], "h": screen.size[1], "rects": [p + [len(b)] for p, b in zip(parts, pictures)]}, pictures)
                    wanted = False
                pause = 0.05 if parts else min(0.4, pause * 1.2)
                last, size = new, screen.size
            look = time.monotonic() + pause
    finally:
        screen.end()
# END screen.py
