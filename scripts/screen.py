#!/usr/bin/env python3
"""Show this computer's desktop to the control desk of another node with its sound, and pass mouse and keyboard on to it.

node_agent.py runs this on the node, through ssh, and nothing is installed. The pictures go out in packets of their own if those come through
(packets.py), for as long as somebody looks. Libraries
that a desktop has anyway do the work, and without them it still works, only slower:
  libXdamage says which part of the screen changed, so nothing is read while nothing moves (else: compare pictures)
  libvpx, which comes with Fedora's Firefox, makes a film (VP9, or VP8 on a slow computer) of large moving parts when the connection
  is the limit and the page can play one. Single pictures cost the processors less, so a quick connection keeps them
  libjpeg makes small pictures of what else moves (else: PNG). What stands still is sent once more, exact, as PNG
  libXtst presses the keys; libpulse-simple hears what the speakers play, never the microphone
A few pictures may be on their way at once. How long the packets wait on the way is the brake, or, through ssh, which picture the page has drawn:
a slow connection gets rougher and smaller pictures, not older ones. VNC does much the same with its requests.
Input, one JSON line each:
  {"seen": N, "ms": MS}                  the page has drawn picture N, and worked so long on what came since it last said so
  {"film": ["vp9", "vp8"]}               what the page can play, the best one first. Ref: https://www.w3.org/TR/webcodecs/
  {"wake": true}                         switch its monitor on. Done as well when the mouse and keyboard are to be used
  {"port": 40000}                        it waits for packets there, too: see packets.py
  {"clip": true}                         from now on, say what is copied on this desktop; false: no more
  {"input": [["move", X, Y], ["button", N, DOWN], ["hold", MODIFIER, DOWN], ["key", NAME], ["text", WORDS], ["up"],
             ["clip", TEXT] (to be pasted here), ["fetch"] (say what was copied last)]}
Output: one JSON line {"n", "at", "w", "h", "rects": [[x, y, w, h, bytes, "png", "jpeg", "vp8" or "vp9"], ...]}, then these pictures. "at" is
the time in ms when the screen was read, by the clock of this program: with it the page can show them as evenly as they were made.
Or {"clip": TEXT}: this was copied on the desktop; with "why" and no text if it cannot be passed on.
A piece of film is always as large as the desktop, and only the named part of it is new. Parts with 0 bytes are in the piece before.
The idea of a desktop inside the app that also shows the nodes is Haven's, an Android app. No code was taken from it.
Ref: https://github.com/GlassHaven/Haven/blob/main/docs/features/desktops.md (license: AGPL-3.0)
Ref: https://www.rfc-editor.org/rfc/rfc6143 (VNC) and https://www.x.org/releases/current/doc/libXtst/xtestlib.html
Ref: https://www.x.org/releases/current/doc/damageproto/damageproto.txt
Ref: https://github.com/libjpeg-turbo/libjpeg-turbo/blob/main/doc/libjpeg.txt
Ref: https://www.rfc-editor.org/rfc/rfc6386 (VP8) and https://github.com/webmproject/libvpx/blob/main/vpx/vpx_encoder.h
"""
import collections
import contextlib
import ctypes
import ctypes.util
import json
import os
import queue
import random
import re
import select
import struct
import sys
import threading
import time
import types
import zlib

import packets

TILE = 64
KEYS = {"Enter": "Return", "Backspace": "BackSpace", "ArrowLeft": "Left", "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down",
        "PageUp": "Page_Up", "PageDown": "Page_Down", "ContextMenu": "Menu", "PrintScreen": "Print",
        **{k: k for k in ("Tab", "Escape", "Delete", "Insert", "Home", "End", *(f"F{n}" for n in range(1, 13)))}}
HOLD = {"Shift": "Shift_L", "Control": "Control_L", "Alt": "Alt_L", "Meta": "Super_L"}
SHIFT, LOCK, LEVEL3 = 1, 2, 0x80
LEAST = 90  # kbit/s of a film: half the width and height, and rough, but it moves


def png(rows, width, height):
    """A picture from rows of blue, green, red, unused. Ref: https://www.w3.org/TR/png-3/"""
    raw = bytearray(width * height * 3)
    raw[0::3], raw[1::3], raw[2::3] = rows[2::4], rows[1::4], rows[0::4]
    step, view = width * 3, memoryview(raw)
    body = zlib.compress(b"".join(part for y in range(height) for part in (b"\0", view[y * step:(y + 1) * step])), 1)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", body) + chunk(b"IEND", b"")


def changed(old, new, width, height, tile=TILE):
    """The parts that differ between two rows of dots, as x, y, width, height. Whole bands are compared first, because most are the same."""
    line, out = width * 4, []
    old, new = memoryview(old), memoryview(new)
    for y in range(0, height, tile):
        tall = min(tile, height - y)
        if old[y * line:(y + tall) * line] == new[y * line:(y + tall) * line]:
            continue
        hit = [x for x in range(0, line, tile * 4)
               if any(old[r * line + x:min((r + 1) * line, r * line + x + tile * 4)] != new[r * line + x:min((r + 1) * line, r * line + x + tile * 4)] for r in range(y, y + tall))]
        left, right = hit[0] // 4, min(width, hit[-1] // 4 + tile)
        if out and out[-1][0] == left and out[-1][2] == right - left and out[-1][1] + out[-1][3] == y:
            out[-1][3] += tall
        else:
            out.append([left, y, right - left, tall])
    return out


def squares(part):
    """The squares of 64 dots that it touches, as (row, column)."""
    x, y, w, h = part
    return [(r, c) for r in range(y // TILE, (y + h - 1) // TILE + 1) for c in range(x // TILE, (x + w - 1) // TILE + 1)]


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


def share(factor, start=0.0, less=False):
    """How much one colour adds to a value, for each of its 256 strengths. Factors as in BT.601, 16 to 235 (240)."""
    return bytes(round(factor * ((255 - v) if less else v) / 255 + start) for v in range(256))


BRIGHT = share(24.966, 16), share(128.553), share(65.481)  # what blue, green and red add
BLUE = share(112, 16), share(74.203, less=True), share(37.797, less=True)
RED = share(18.214, less=True), share(93.786, less=True), share(112, 16)


def mix(shares, colours):
    """Adds three rows of bytes, a million at a time: as one very long number each. No sum passes 255, so nothing carries over."""
    return sum(int.from_bytes(c.translate(s), "little") for s, c in zip(shares, colours)).to_bytes(len(colours[0]), "little")


class Film:
    """VP9 or VP8 from libvpx, without a compiler: a film sends only what is new since the picture before, so it needs a fraction of
    what single pictures need. Photographs in motion, 1280x720, 30 pictures/s, 1.4 Mbit/s: VP9 came 2 dB closer to the original than
    VP8 and took 6 ms for each instead of 4.5. Speeds 5 to 8 are meant for live pictures, 8 needs the least of the processor.
    Ref: https://developers.google.com/media/vp9/live-encoding
    The numbers are the places of the fields in vpx_codec_enc_cfg_t and vpx_codec_cx_pkt on 64-bit
    computers. They are the same in versions 1.13 to 1.16; the library refuses to start for a layout number that it does not know."""

    SETTINGS = {  # speed; what counts as still; the most for the first picture, in %; for VP9 also: columns that are packed at once, finer
        # where little moves, rows at once, and that the colours are mixed as in SMPTE 170, which is BT.601: Firefox takes BT.709 if the film
        # does not say it, and then green and red are 7 of 255 too bright. Ref: https://github.com/webmproject/libvpx/blob/v1.15.0/vpx/vp8cx.h (vp8e_enc_control_id)
        "vp8": ((13, -12), (17, 100), (26, 400)), "vp9": ((13, 9), (26, 400), (33, 2), (36, 3), (55, 1), (46, 3))}
    FINE, NEW = 4, 50  # the finest that it may pack, of 0 to 63, and the finest for the first picture of a new scene

    def __init__(self, width, height, kind="vp8", threads=0):
        if ctypes.sizeof(ctypes.c_void_p) != 8 or width % 2 or height % 2:
            raise OSError("not a 64-bit computer, or an odd size")
        for number in (9, 12, 11, 10, 8):
            try:
                v = self.v = ctypes.CDLL(f"libvpx.so.{number}")
                break
            except OSError:
                continue
        else:
            raise OSError("no libvpx")
        ptr, num, long = ctypes.c_void_p, ctypes.c_int, ctypes.c_long
        maker = getattr(v, f"vpx_codec_{kind}_cx")
        maker.restype = v.vpx_codec_get_cx_data.restype = v.vpx_img_wrap.restype = ptr
        v.vpx_codec_enc_config_default.argtypes = [ptr, ptr, ctypes.c_uint]
        v.vpx_codec_enc_config_set.argtypes = v.vpx_codec_get_cx_data.argtypes = [ptr, ptr]
        v.vpx_codec_enc_init_ver.argtypes = [ptr, ptr, ptr, long, num]
        v.vpx_codec_encode.argtypes = [ptr, ptr, ctypes.c_int64, ctypes.c_ulong, long, ctypes.c_ulong]
        v.vpx_img_wrap.argtypes = [ptr, num, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ptr]
        v.vpx_codec_control_.argtypes = [ptr, num]
        self.kind, made, self.cfg, self.ctx, self.img = kind, maker(), *(ctypes.create_string_buffer(n) for n in (4096, 512, 1024))
        if v.vpx_codec_enc_config_default(made, self.cfg, 0):
            raise OSError(f"no {kind}")
        self.size, self.rate, self.start = (width, height), 0, time.monotonic()
        self.put(4, threads or min(4, max(1, (os.cpu_count() or 1) // 2)), 0, width, height)  # threads, profile, size
        self.put(28, 1, 1000)  # time in thousandths of a second
        self.put(44, 0, 0, 0)  # no waiting for later pictures, none left out, none resized
        self.put(72, 1)  # an even stream
        self.put(116, self.FINE, 63, 100, 50, 600, 300, 400)  # finest and roughest, how far it may miss its aim, and for how long
        self.put(160, 0, 0, 1 << 30)  # nothing gets lost on the way, so only the first picture is a whole one
        self.aim(3000, False)
        # The number of the layout is a sum over several files of that version, so ask for each; a wrong one is only refused.
        if not any(v.vpx_codec_enc_init_ver(self.ctx, made, self.cfg, 0, n) == 0 for n in range(30, 50)):
            raise OSError("another libvpx")
        for what, value in self.SETTINGS[kind]:
            v.vpx_codec_control_(self.ctx, what, num(value))
        self.dots = bytearray(width * height) + bytearray(b"\x80") * (width * height // 2)
        self.hold = (ctypes.c_char * len(self.dots)).from_buffer(self.dots)
        if not v.vpx_img_wrap(self.img, 0x102, width, height, 1, self.hold):
            raise OSError("no picture")
        self.last, self.start_ms = -1, 0
        try:  # quicker with libyuv, which Fedora's camera support uses. Ref: https://chromium.googlesource.com/libyuv/libyuv/+/HEAD/docs/formats.md
            self.quick = ctypes.CDLL("libyuv.so.0").ARGBToI420
            self.quick.argtypes = [ptr, num] * 4 + [num, num]
        except (OSError, AttributeError):
            self.quick = None

    def put(self, place, *values):
        struct.pack_into(f"={len(values)}I", self.cfg, place, *values)

    def aim(self, kbit, now=True):
        """How much to send in a second. Small changes are not worth telling."""
        if abs(kbit - self.rate) > self.rate / 10:
            self.rate = int(kbit)
            self.put(112, self.rate)
            if now:
                self.v.vpx_codec_enc_config_set(self.ctx, self.cfg)

    def take(self, data, line_of, part, to_place=None):
        """Brightness for each dot of one part, and colour for each four, which is how films store them. DATA has LINE_OF dots in a row;
        the part goes to the same place of the film, or to TO_PLACE."""
        x, y, w, h = part
        rows, wide = None if self.quick else cut(data, line_of, part), self.size[0]
        start = (y * line_of + x) * 4
        x, y = to_place or (x, y)
        if self.quick:
            all_dots, to = wide * self.size[1], ctypes.addressof(self.hold)
            colour = to + all_dots + y // 2 * (wide // 2) + x // 2
            self.quick(ctypes.addressof(ctypes.c_char.from_buffer(data)) + start, line_of * 4,
                       to + y * wide + x, wide, colour, wide // 2, colour + all_dots // 4, wide // 2, w, h)
            return
        view = memoryview(self.dots)
        half = b"".join(rows[r * w * 4:(r + 1) * w * 4] for r in range(0, h, 2))
        # The second of two rows and dots would be as good as the first. An average would cost more time than it is worth here.
        planes = [(mix(BRIGHT, [rows[n::4] for n in range(3)]), 0, wide, x, y, w, h)]
        thin, all_dots = [half[n::8] for n in range(3)], wide * self.size[1]
        planes += [(mix(s, thin), all_dots + n * all_dots // 4, wide // 2, x // 2, y // 2, w // 2, h // 2) for n, s in enumerate((BLUE, RED))]
        for new, start, line, x, y, w, h in planes:
            for r in range(h):
                at = start + (y + r) * line + x
                view[at:at + w] = new[r * w:(r + 1) * w]

    def glance(self, parts):
        """The brightness of some dots of these parts, to see whether it is a new scene."""
        out, wide = b"", self.size[0]
        for x, y, w, h in parts:
            down, across = max(1, h // 24), max(1, w // 60)
            out += b"".join(self.dots[r * wide + x:r * wide + x + w:across] for r in range(y, y + h, down))
        return out

    def make(self, data, wide, parts, shrink=None, small=False):
        """DATA: the desktop, WIDE dots in a row, of which PARTS are new. SMALL: it has half the width and height already, as the film has."""
        half = small or self.size[0] * 2 == wide
        places = [[v // 2 for v in p] for p in parts] if half else [[v * self.size[0] // wide for v in p] for p in parts]
        before = self.glance(places) if self.last >= 0 else b""
        if small:
            parts = places
            for part in parts:
                self.take(data, wide, part)
        elif self.size[0] * 4 == wide * 3:  # three quarters, only with libyuv: filmed() sees to that
            for part, (x, y, w, h) in zip(parts, places):
                small = bytearray(w * h * 4)
                shrink(ctypes.addressof(ctypes.c_char.from_buffer(data)) + (part[1] * wide + part[0]) * 4, wide * 4, part[2], part[3], ctypes.addressof(ctypes.c_char.from_buffer(small)), w * 4, w, h, 2)
                self.take(small, w, [0, 0, w, h], (x, y))
            parts = places
        elif half:
            for n, part in enumerate(parts):
                small, w, h = smaller(data, wide, part, shrink)
                parts = [*parts[:n], [part[0] // 2, part[1] // 2, w, h], *parts[n + 1:]]
                self.take(small, w, [0, 0, w, h], parts[n][:2])
        else:
            for part in parts:
                self.take(data, wide, part)
        columns, lines = (self.size[0] + 15) // 16, (self.size[1] + 15) // 16
        busy = bytearray(columns * lines)  # squares of 16 dots that are worth looking at
        for x, y, w, h in parts:
            for r in range(y // 16, (y + h + 15) // 16):
                busy[r * columns + x // 16:r * columns + (x + w + 15) // 16] = b"\1" * ((x + w + 15) // 16 - x // 16)
        chart = ctypes.create_string_buffer(struct.pack("=QII", ctypes.addressof(ctypes.c_char.from_buffer(busy)), lines, columns))
        self.v.vpx_codec_control_(self.ctx, 9, ctypes.byref(chart))
        # A new scene is a whole picture again. At 1.4 Mbit/s it took 68 kB, and so the film stood still for 0.4 s at every one. Packed
        # roughly it took 22, and the next pictures make it good again: 0.25 dB less on average.
        new = len(before) and sum(abs(a - b) for a, b in zip(before, self.glance(places))) > 22 * len(before)
        if new:
            self.finest(self.NEW)
        # The encoder gives a picture as much as fits into the time since the one before. After a jam that was a whole second, 247 kB
        # instead of 35, and so the next jam. So its clock never goes on by more than a tenth of a second.
        now = int((time.monotonic() - self.start) * 1000)
        took, self.start_ms = min(100, max(1, now - self.start_ms)), now
        when = self.last = self.last + took
        if self.v.vpx_codec_encode(self.ctx, self.img, when, took, 0, 1):
            raise OSError("libvpx gave up")
        if new:
            self.finest(self.FINE)
        place, piece = ctypes.c_void_p(), b""
        while True:
            packet = self.v.vpx_codec_get_cx_data(self.ctx, ctypes.byref(place))
            if not packet:
                return piece
            if ctypes.c_int.from_address(packet).value == 0:
                piece += ctypes.string_at(ctypes.c_void_p.from_address(packet + 8).value, ctypes.c_size_t.from_address(packet + 16).value)

    def finest(self, value):
        self.put(116, value)
        self.v.vpx_codec_enc_config_set(self.ctx, self.cfg)

    def end(self):
        self.v.vpx_codec_destroy(ctypes.byref(self.ctx))


def smaller(data, wide, part, quick=None):
    """Every second dot of every second row of one part, or with libyuv the average of each four. Gives (dots, width, height)."""
    x, y, w, h = part
    if quick:
        out = bytearray(w * h)  # a quarter of the dots, four bytes each
        if quick(ctypes.addressof(ctypes.c_char.from_buffer(data)) + (y * wide + x) * 4, wide * 4, w, h, ctypes.addressof(ctypes.c_char.from_buffer(out)), w // 2 * 4, w // 2, h // 2, 3) == 0:
            return out, w // 2, h // 2
    dots = memoryview(data).cast("B").cast("I")
    return bytearray(b"".join(dots[(y + r) * wide + x:(y + r) * wide + x + w:2].tobytes() for r in range(0, h, 2))), w // 2, h // 2


def shrinker():
    try:
        scale = ctypes.CDLL("libyuv.so.0").ARGBScale
        scale.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int] * 2 + [ctypes.c_int]
        return scale
    except (OSError, AttributeError):
        return None


class Power:
    """The monitor of this computer. While it is in standby, the X server gives programs that wait for it a made-up monitor with one
    picture a second, so everything that plays stutters, here in the view as well. And keys that are pressed through XTEST only end
    a screen saver; standby ends when somebody asks for it. Both can be read in the X server:
    Ref: https://github.com/X11Libre/xserver/blob/xlibre-xserver-25.3.0/Xext/present/present_fake.c (present_fake_screen_init)
    Ref: https://github.com/X11Libre/xserver/blob/xlibre-xserver-25.3.0/Xext/xtest/xtest.c (ProcXTestFakeInput)
    Ref: https://www.x.org/releases/current/doc/xextproto/dpms.html"""
    LEVELS = {1: "standby", 2: "standby", 3: "standby"}

    def __init__(self, x, d):
        self.x, self.d, self.e = x, d, None
        ptr, first, spare = ctypes.c_void_p, ctypes.c_int(), ctypes.c_int()
        x.XResetScreenSaver.argtypes = [ptr]
        try:
            e = ctypes.CDLL(ctypes.util.find_library("Xext") or "libXext.so.6")
            e.DPMSQueryExtension.argtypes, e.DPMSInfo.argtypes = [ptr] * 3, [ptr] * 3
            e.DPMSCapable.argtypes, e.DPMSForceLevel.argtypes = [ptr], [ptr, ctypes.c_ushort]
            if e.DPMSQueryExtension(d, ctypes.byref(first), ctypes.byref(spare)) and e.DPMSCapable(d):
                self.e = e
        except (OSError, AttributeError):
            pass

    def state(self):
        """on, standby, or "" when this X server has no monitor that it can switch."""
        level, on = ctypes.c_ushort(), ctypes.c_ubyte()
        if not self.e or not self.e.DPMSInfo(self.d, ctypes.byref(level), ctypes.byref(on)):
            return ""
        return self.LEVELS.get(level.value, "on") if on.value else "on"

    def wake(self):
        """Says whether it was in standby."""
        was = self.state() == "standby"
        if was:
            self.e.DPMSForceLevel(self.d, 0)
        self.x.XResetScreenSaver(self.d)
        self.x.XSync(self.d, 0)
        return was


class Image(ctypes.Structure):  # the start of XImage. Ref: https://www.x.org/releases/current/doc/libX11/libX11/libX11.html
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int), ("format", ctypes.c_int), ("data", ctypes.c_void_p),
                ("byte_order", ctypes.c_int), ("unit", ctypes.c_int), ("bit_order", ctypes.c_int), ("pad", ctypes.c_int), ("depth", ctypes.c_int),
                ("line", ctypes.c_int), ("bits", ctypes.c_int)]


class Shared(ctypes.Structure):  # XShmSegmentInfo. Ref: https://www.x.org/releases/current/doc/xextproto/shm.html
    _fields_ = [("name", ctypes.c_ulong), ("id", ctypes.c_int), ("place", ctypes.c_void_p), ("closed", ctypes.c_int)]


def bands(rects, size):
    """Rectangles as parts on the grid of 64 dots: for each row of squares from the first to the last one, and equal rows together."""
    rows = {}
    for x, y, w, h in rects:
        left, top, right, bottom = max(0, x), max(0, y), min(x + w, size[0]), min(y + h, size[1])
        for r in range(top // TILE, (bottom + TILE - 1) // TILE) if right > left and bottom > top else ():
            old = rows.get(r, (left, right))
            rows[r] = min(left, old[0]), max(right, old[1])
    out = []
    for r in sorted(rows):
        left, right, tall = rows[r][0] // TILE * TILE, min(size[0], (rows[r][1] + TILE - 1) // TILE * TILE), min(TILE, size[1] - r * TILE)
        if out and out[-1][0] == left and out[-1][2] == right - left and out[-1][1] + out[-1][3] == r * TILE:
            out[-1][3] += tall
        else:
            out.append([left, r * TILE, right - left, tall])
    return out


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
        self.failed, self.shared, self.shape, self.far, self.timing = 0, None, None, None, {"until": 0.0, "left": []}

        def note(*_):  # the size may change while we ask
            self.failed += 1
            return 0
        self.quiet = ctypes.CFUNCTYPE(ctypes.c_int, ptr, ptr)(note)
        x.XSetErrorHandler(self.quiet)
        self.root = x.XDefaultRootWindow(self.d)
        try:
            t = self.t = ctypes.CDLL(ctypes.util.find_library("Xtst") or "libXtst.so.6")
            t.XTestFakeKeyEvent.argtypes = t.XTestFakeButtonEvent.argtypes = [ptr, ctypes.c_uint, ctypes.c_int, num]
            t.XTestFakeMotionEvent.argtypes = [ptr, ctypes.c_int, ctypes.c_int, ctypes.c_int, num]
        except OSError:
            self.t = None  # looking still works
        self.held, self.pressed, self.tables, self.spare, self.size = {}, set(), {}, 0, (0, 0)
        self.power, self.changes, self.armed, self.waiting = Power(x, self.d), 0, 0.0, False
        self.quiet, self.notice = 0, -1  # for how many ms nothing changed since the last picture was made, and the number of the X server's notices
        self.x.XPending.argtypes, self.x.XNextEvent.argtypes, self.clip = [ptr], [ptr, ptr], None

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
        self.x.XFree.argtypes = [ptr]
        self.fx.XFixesUnionRegion.argtypes, self.fx.XFixesSetRegion.argtypes = [ptr] + [num] * 3, [ptr, num, ptr, ctypes.c_int]
        self.region, self.fresh = (self.fx.XFixesCreateRegion(self.d, None, 0) for _ in range(2))
        self.damage = self.dm.XDamageCreate(self.d, self.root, 3)  # one message when something changed, until it is fetched
        self.x.XSync(self.d, 0)
        self.notice = first.value
        return bool(self.damage)

    def told(self):
        """Has the X server said that something changed?"""
        event, some = (ctypes.c_long * 24)(), False
        while self.x.XPending(self.d):
            self.x.XNextEvent(self.d, event)
            if event[0] & 0x7F == self.notice and self.armed:
                self.quiet = max(self.quiet, self.between(event[7]))
            some = some or not (self.clip and self.clip.take(event))
        self.waiting = self.waiting or some
        return some

    def between(self, at):
        """How many ms lay between arm() and a change AT this time. The time is the X server's own, so it is right even if this program had to wait for its turn
        before it could read the notice. Both use the same clock, of which the X server gives the last 32 bits; if not, the time of reading counts.
        Ref: https://www.x.org/releases/X11R7.7/doc/damageproto/damageproto.txt (DamageNotify, timestamp)"""
        now = round(time.monotonic() * 1000)
        ago = now - at & 0xFFFFFFFF
        return max(0, now - (ago if ago < 10000 else 0) - round(self.armed * 1000))

    def arm(self):
        """The next notice comes only after this one was taken. Do that also while nothing may be sent: so each change is counted, and
        it shows how many pictures the programs there really make. At most each 8 ms, or a busy program would keep us busy too."""
        now = time.monotonic()
        if self.waiting and now - self.armed >= 0.008:
            self.dm.XDamageSubtract(self.d, self.damage, 0, self.fresh)
            self.fx.XFixesUnionRegion(self.d, self.region, self.region, self.fresh)
            self.x.XFlush(ctypes.c_void_p(self.d))
            self.waiting, self.armed, self.changes = False, now, self.changes + 1

    def where(self):
        """The parts of the screen that changed since the last call: x, y, width, height."""
        self.dm.XDamageSubtract(self.d, self.damage, 0, self.fresh)
        self.fx.XFixesUnionRegion(self.d, self.region, self.region, self.fresh)
        if self.waiting:
            self.waiting, self.armed, self.changes = False, time.monotonic(), self.changes + 1
        count, box = ctypes.c_int(), (ctypes.c_short * 4)()
        rows = self.fx.XFixesFetchRegionAndBounds(self.d, self.region, ctypes.byref(count), box)
        found = [struct.unpack("=hhHH", ctypes.string_at(rows + n * 8, 8)) for n in range(min(count.value, 500))] if rows else []
        if rows:
            self.x.XFree(rows)
        self.fx.XFixesSetRegion(self.d, self.region, None, 0)
        return bands(found if count.value <= 500 else [struct.unpack("=hhHH", bytes(box))], self.size)

    def measure(self):
        a, b, w, h = (ctypes.c_uint() for _ in range(4))
        root, border, depth = ctypes.c_ulong(), ctypes.c_uint(), ctypes.c_uint()
        self.x.XGetGeometry(self.d, self.root, *(ctypes.byref(v) for v in (root, a, b, w, h, border, depth)))
        return w.value, h.value

    def share(self, w, h):
        """Memory that the X server writes to and we read. Without it each picture goes through a socket in many small pieces, and
        on a busy computer both sides wait for their turn at every one of them."""
        self.shape = w, h
        try:
            c, e = ctypes.CDLL(None), ctypes.CDLL(ctypes.util.find_library("Xext") or "libXext.so.6")
        except OSError:
            return
        ptr, num, flags, long = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong
        c.shmget.argtypes, c.shmat.argtypes, c.shmat.restype, c.shmdt.argtypes = [num, ctypes.c_size_t, num], [num, ptr, num], ptr, [ptr]
        e.XShmCreateImage.argtypes, e.XShmCreateImage.restype = [ptr, ptr, flags, num, ptr, ptr, flags, flags], ctypes.POINTER(Image)
        e.XShmGetImage.argtypes, e.XShmAttach.argtypes, e.XShmDetach.argtypes = [ptr, long, ptr, num, num, long], [ptr, ptr], [ptr, ptr]
        self.x.XDefaultVisual.argtypes, self.x.XDefaultVisual.restype, self.x.XDefaultDepth.argtypes = [ptr, num], ptr, [ptr, num]
        if self.shared:
            old, self.shared = self.shared, None
            e.XShmDetach(self.d, ctypes.byref(old[1]))
            self.x.XSync(self.d, 0)
            c.shmdt(old[1].place)
        if not e.XShmQueryExtension(ptr(self.d)):
            return
        part = Shared()
        part.id = c.shmget(0, w * h * 4, 0o1600)
        part.place = c.shmat(part.id, None, 0) if part.id >= 0 else None
        if part.id < 0 or part.place == ctypes.c_void_p(-1).value:
            return
        image = e.XShmCreateImage(self.d, self.x.XDefaultVisual(self.d, 0), self.x.XDefaultDepth(self.d, 0), 2, None, ctypes.byref(part), w, h)
        before = self.failed
        e.XShmAttach(self.d, ctypes.byref(part))
        self.x.XSync(self.d, 0)
        c.shmctl(part.id, 0, None)  # it goes away with the last one that uses it, also after a crash
        if image and self.failed == before and image.contents.bits == 32 and image.contents.byte_order == 0:
            image.contents.data = part.place
            self.shared = e, part, image, (ctypes.c_char * (w * h * 4)).from_address(part.place)

    def grab(self, part=None, of=0):
        """The dots of the desktop or of one part, or nothing while its size changes. Good until the next call. OF: something else that is no larger."""
        x, y, w, h = part or (0, 0, *self.measure())
        if not part and self.shape != (w, h):
            self.share(w, h)
        if self.shared:
            e, _, image, dots = self.shared
            image.contents.width, image.contents.height, image.contents.line = w, h, w * 4
            before = self.failed
            if not e.XShmGetImage(self.d, of or self.root, image, x, y, 0xFFFFFFFF) or self.failed != before:
                return None
            if not part:
                self.size = w, h
            return memoryview(dots).cast("B")[:w * h * 4]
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

    def little(self, part, shrink):
        """One part with half the width and height, as (dots, width, height). The X server can do that before anything is read, and where there is a graphics card
        that one does it: then only a quarter comes out of its memory, which is what takes long there. Without one it may take longer. So both ways are timed at
        first, and again every half minute. Ref: https://www.x.org/releases/current/doc/renderproto/renderproto.txt (section 11: transform and filter)"""
        now, timing = time.monotonic(), self.timing
        if self.far is None or self.far[0] != self.shape:
            self.far, timing["until"] = (self.shape, *self.farther()), 0.0
            if self.far[1:] and not self.alike(shrink):
                self.far = (self.shape,)
            now = time.monotonic()
        ways = ("server", "here") if self.far[1:] else ("here",)
        if now > timing["until"]:
            timing.update(until=now + 30, left=[k for k in ways for _ in range(4)], server=1.0, here=1.0)
        way = timing["left"].pop() if timing["left"] else timing["best"]
        found = self.there(part) if way == "server" else self.here(part, shrink)
        if way == "server" and not found:
            self.far, timing["until"] = (self.shape,), 0.0  # not that way
            return self.little(part, shrink)
        timing[way] = min(timing[way], (time.monotonic() - now) / (part[2] * part[3]))  # for each dot, since not all parts have the same size
        if not timing["left"]:
            timing["best"] = min(ways, key=lambda k: timing[k])
        return found

    def there(self, part):
        """The X server makes it small."""
        (x, y, w, h), (_, r, pixmap, source, target) = part, self.far
        r.XRenderComposite(self.d, 1, source, 0, target, x // 2, y // 2, 0, 0, 0, 0, w // 2, h // 2)
        data = self.grab((0, 0, w // 2, h // 2), pixmap)
        return None if data is None else (data, w // 2, h // 2)

    def here(self, part, shrink):
        data = self.grab(part)
        return None if data is None else smaller(data if self.shared else bytearray(data), part[2], [0, 0, *part[2:]], shrink)

    def alike(self, shrink):
        """Do both ways show the same? A driver that got this wrong would show a black or torn desktop, and nobody could tell why. What moves differs a little."""
        whole = 0, 0, *self.shape
        for _ in range(3):
            one = self.there(whole)
            one = one and bytes(one[0])[::997]  # 997: not always the same colour, and few enough
            two = self.here(whole, shrink)
            two = two and bytes(two[0])[::997]
            if one and two and sum(abs(a - b) > 48 for n, (a, b) in enumerate(zip(one, two)) if n * 997 % 4 != 3) < len(one) / 5:
                return True
        return False

    def farther(self):
        """What the X server needs for that: the desktop seen from twice as far, and a place for the result. Nothing where it cannot."""
        ptr, num, flags, long = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong
        try:
            r = ctypes.CDLL(ctypes.util.find_library("Xrender") or "libXrender.so.1")
        except OSError:
            return ()
        x, one, two, before = self.x, num(), num(), self.failed
        r.XRenderQueryExtension.argtypes = [ptr] * 3
        r.XRenderFindVisualFormat.argtypes, r.XRenderFindVisualFormat.restype = [ptr, ptr], ptr
        r.XRenderCreatePicture.argtypes, r.XRenderCreatePicture.restype = [ptr, long, ptr, long, ptr], long
        r.XRenderSetPictureTransform.argtypes, r.XRenderSetPictureFilter.argtypes = [ptr, long, ptr], [ptr, long, ctypes.c_char_p, ptr, num]
        r.XRenderComposite.argtypes = [ptr, num] + [long] * 3 + [num] * 6 + [flags] * 2
        x.XCreatePixmap.argtypes, x.XCreatePixmap.restype = [ptr, long, flags, flags, flags], long
        if not self.shared or ctypes.sizeof(ptr) != 8 or not r.XRenderQueryExtension(self.d, ctypes.byref(one), ctypes.byref(two)):
            return ()
        form = r.XRenderFindVisualFormat(self.d, x.XDefaultVisual(self.d, 0))
        if not form:
            return ()
        pixmap = x.XCreatePixmap(self.d, self.root, self.shape[0] // 2, self.shape[1] // 2, x.XDefaultDepth(self.d, 0))
        kind = (num * 32)()  # XRenderPictureAttributes. Its subwindow_mode: all windows on the desktop belong to it
        kind[11] = 1
        source, target = r.XRenderCreatePicture(self.d, self.root, form, 1 << 8, kind), r.XRenderCreatePicture(self.d, pixmap, form, 0, None)
        r.XRenderSetPictureTransform(self.d, source, (num * 9)(2 << 16, 0, 0, 0, 2 << 16, 0, 0, 0, 1 << 16))
        r.XRenderSetPictureFilter(self.d, source, b"bilinear", None, 0)  # it falls just between four dots: their average
        x.XSync(self.d, 0)
        return (r, pixmap, source, target) if self.failed == before else ()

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
        letter = 0x41 <= sym <= 0x5A or 0x61 <= sym <= 0x7A or 0xC0 <= sym <= 0xFE
        # Ctrl+C or Ctrl+Shift+C: the Shift that you hold decides, and not the C or c that the browser names (Caps Lock changes that).
        order = letter and sym < 0x80 and {"Control", "Alt", "Meta"} & set(self.held)
        code, level = self.code(sym | 0x20 if order else sym, group)
        if not code:
            return
        shift = bool(level & 1) != bool(letter and mods & LOCK)
        around = []
        if code != self.spare and sym < 0xFE00 and not order and shift != bool(mods & SHIFT):  # Shift+Home and the like keep Shift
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
        elif kind == "clip" and self.clip:
            self.clip.own(str(rest[0]))
        elif kind == "fetch" and self.clip:
            self.clip.fetch()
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


class Clip:
    """The clipboard of this desktop. Programs ask each other for what was copied, so this takes part as a window that nobody
    sees: it asks whoever copied something, and answers whoever pastes what the page gave it. Text only, and nothing is kept
    or written down. Ref: https://www.x.org/releases/current/doc/xorg-docs/icccm/icccm.html (section 2)
    and https://www.x.org/releases/current/doc/fixesproto/fixesproto.txt (who copied something)"""
    MOST = 1000000  # bytes
    CLEAR, REQUEST, NOTIFY, PROPERTY = 29, 30, 31, 28  # events. Ref: https://www.x.org/releases/current/doc/xproto/x11protocol.html

    def __init__(self, x, d, root, tell):
        self.x, self.d, self.tell, self.on, self.text, self.parts, self.asked = x, d, tell, False, b"", None, 0
        ptr, num, long = ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong
        x.XInternAtom.argtypes, x.XInternAtom.restype = [ptr, ctypes.c_char_p, num], long
        x.XCreateSimpleWindow.argtypes, x.XCreateSimpleWindow.restype = [ptr, long, num, num] + [ctypes.c_uint] * 3 + [long] * 2, long
        x.XSelectInput.argtypes, x.XSetSelectionOwner.argtypes = [ptr, long, ctypes.c_long], [ptr, long, long, long]
        x.XConvertSelection.argtypes, x.XSendEvent.argtypes = [ptr] + [long] * 5, [ptr, long, num, ctypes.c_long, ptr]
        x.XChangeProperty.argtypes = [ptr, long, long, long, num, num, ptr, num]
        x.XGetWindowProperty.argtypes = [ptr, long, long, ctypes.c_long, ctypes.c_long, num, long] + [ptr] * 5
        x.XGetSelectionOwner.argtypes, x.XGetSelectionOwner.restype, x.XFree.argtypes = [ptr, long], long, [ptr]
        names = ("CLIPBOARD", "UTF8_STRING", "STRING", "TARGETS", "INCR", "TEXT", "ATOM", "text/plain;charset=utf-8", "text/plain", "XLAB_CLIP")
        self.board, self.utf8, self.latin, self.targets, self.incr, self.any, self.atom, self.mime, self.plain, self.here = (x.XInternAtom(d, n.encode(), 0) for n in names)
        self.window, self.notice = x.XCreateSimpleWindow(d, root, 0, 0, 1, 1, 0, 0, 0), 0
        x.XSelectInput(d, self.window, 1 << 22)  # changes of its properties: a long text comes in pieces
        try:
            f, first, spare = ctypes.CDLL(ctypes.util.find_library("Xfixes") or "libXfixes.so.3"), num(), num()
            f.XFixesQueryExtension.argtypes, f.XFixesSelectSelectionInput.argtypes = [ptr] * 3, [ptr, long, long, long]
            f.XFixesQueryVersion.argtypes = [ptr, ptr, ptr]
            if f.XFixesQueryExtension(d, ctypes.byref(first), ctypes.byref(spare)):
                f.XFixesQueryVersion(d, ctypes.byref(num(3)), ctypes.byref(num(0)))
                f.XFixesSelectSelectionInput(d, self.window, self.board, 1)
                self.notice = first.value  # XFixesSelectionNotify, the first of its events
        except OSError:
            pass  # then only when the page asks

    def own(self, text):
        """What the page gave is what gets pasted here from now on."""
        self.text, self.parts = text.encode(errors="replace")[:self.MOST], None
        self.x.XSetSelectionOwner(self.d, self.board, self.window, 0)

    def fetch(self, when=0):
        owner = self.x.XGetSelectionOwner(self.d, self.board)
        if not owner:
            self.tell({"clip": "", "why": "nothing was copied there"})
        elif owner == self.window:
            self.tell({"clip": self.text.decode(errors="replace")})
        else:
            self.parts, self.asked = None, self.utf8
            self.x.XConvertSelection(self.d, self.board, self.utf8, self.here, self.window, when)

    def take(self, event):
        """Was this event about the clipboard? EVENT is an XEvent as long numbers."""
        kind = event[0] & 0xFFFFFFFF
        if kind == self.notice and self.notice:
            if self.on and event[6] not in (0, self.window) and event[7] == self.board:
                self.fetch(event[8] & 0xFFFFFFFF)
        elif kind == self.REQUEST:
            self.answer(event)
        elif kind == self.NOTIFY:
            if event[7]:
                self.read()
            elif self.asked == self.utf8:  # an old program knows only the other kind of text
                self.asked = self.latin
                self.x.XConvertSelection(self.d, self.board, self.latin, self.here, self.window, event[8] & 0xFFFFFFFF)
            else:
                self.tell({"clip": "", "why": "what was copied there is no text"})
        elif kind == self.PROPERTY:
            if self.parts is not None and event[5] == self.here and event[7] & 0xFFFFFFFF == 0:
                self.read()
        elif kind != self.CLEAR:
            return False
        return True

    def read(self):
        kind, form, count, rest, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
        self.x.XGetWindowProperty(self.d, self.window, self.here, 0, self.MOST, 1, 0, *(ctypes.byref(v) for v in (kind, form, count, rest, data)))
        piece = ctypes.string_at(data, count.value) if data.value and form.value == 8 else b""
        if data.value:
            self.x.XFree(data)
        if kind.value == self.incr:
            self.parts = []
            return
        if self.parts is not None and piece:  # one more; an empty one is the last
            self.parts.append(piece)
            if sum(map(len, self.parts)) <= self.MOST:
                return
            self.parts, piece, rest.value = None, b"", 1
        whole, self.parts = b"".join(self.parts or []) or piece, None
        if rest.value or len(whole) > self.MOST:
            self.tell({"clip": "", "why": f"what was copied there is longer than {self.MOST:,} bytes"})
        else:
            self.tell({"clip": whole.decode("latin-1" if self.asked == self.latin else "utf-8", "replace").rstrip("\0")})

    def answer(self, event):
        """A program pastes: put the text where it wants it, and tell it."""
        _, serial, sent, shown, _, asker, board, target, place, when = event[:10]
        place, long = place or target, ctypes.c_long
        if target == self.targets:
            all_kinds = (long * 6)(self.targets, self.utf8, self.mime, self.plain, self.any, self.latin)
            self.x.XChangeProperty(self.d, asker, place, self.atom, 32, 0, all_kinds, 6)
        elif target in (self.utf8, self.mime, self.plain, self.any, self.latin):
            text = self.text.decode(errors="replace").encode("latin-1", "replace") if target == self.latin else self.text
            self.x.XChangeProperty(self.d, asker, place, self.utf8 if target == self.any else target, 8, 0, text, len(text))
        else:
            place = 0
        self.x.XSendEvent(self.d, asker, 0, 0, (long * 24)(self.NOTIFY, 0, 1, self.d, asker, board, target, place, when))


class Stream:
    """What the page sees, and what it is still missing."""

    def __init__(self, screen):
        self.screen, self.now, self.size = screen, None, None
        try:
            self.jpeg = Jpeg()
        except (OSError, AttributeError):
            self.jpeg = None
        self.damage = screen.watch()
        self.quality, self.delay, self.best, self.sent, self.seen, self.times = 80, 0.0, 0.0, 0, 0, {}
        self.film, self.rate, self.wanted, self.took = None, 3000, False, 0.0
        # Bytes in a second that the way takes when it is full, bytes of a single picture, seconds that a piece of film takes here.
        self.flow, self.heavy, self.cost, self.playing, self.since = 0, 0, 0.0, False, time.monotonic()
        self.quick = False  # you use mouse and keyboard there
        self.pending, self.asked = 0, None  # pictures that are being packed; the films that the page can play
        self.eased, self.busy = 0.0, threading.RLock()  # who holds it may use the film
        self.begun, self.at, self.waits = self.since, self.since, {}  # when the screen was read last; what programs here wait for
        self.kinds, self.pieces = [], 0  # the films that the page can play, the best first; pieces made of this one
        self.apart = 0.02  # seconds from one picture to the next that the processor time allows, on average
        # When to measure an empty way again, the number of the few bytes that do it, and since when nothing is sent for that.
        self.again, self.empty, self.hold = 0.0, 0, 0.0
        self.trips = collections.deque()  # when the last pictures came, and how long each was on its way
        self.patience, self.hint, self.hinted, self.doubted = 3.0, 0.0, False, 0.0  # seconds that this limit is believed; what single pieces say about it
        self.arrived, self.full, self.backed = collections.deque(), 0.0, 0.0  # what came lately: when, bytes; what the way took when it was full, and when that was
        self.usual, self.first, self.cut = 0.0, (0, 0.0), 0  # the most that the way took lately; bytes and trip of the first picture; the last picture before it stepped back
        self.eyes, self.work, self.came = 0.0, 0.0, 0.0  # how much of its time the browser works on the pictures, 0 to 1
        self.shrink, self.is_, self.turned = shrinker(), ("", False), 0.0  # kind of the film, and whether it has a quarter of the dots; since when
        self.slow, self.half_only, self.cheap, self.wary = False, 0.0, 0.0, 60  # VP9 with the whole size takes too long here; until when any film with it does, and VP9 with half the size
        self.mid, self.mid_off = False, 0.0  # has it three quarters of the width and height; until when that takes too long as well
        self.steady, self.mid_wait = 0.0, 15  # what a picture took over two seconds, not over half of one; for how many seconds three quarters are off the next time
        self.able = 3000.0  # kbit/s that this computer packs in time: more bits need more of the processor
        self.counted = 0  # changes of the screen when the page was told last
        self.quiet = {}  # when a picture was made: for how many ms nothing had changed on the screen before it
        self.fine, self.enough = 3.0, 0.0  # bytes for each dot of an exact picture; since when single pictures would do again
        self.rough = {}  # parts that were sent as JPEG: (row, column) of 64 dots: when
        # While the film has half the width and height, only that much is read and compared: SMALL is the desktop so. STALE: squares of NOW from before that.
        # From LOOKED: the last look was such a one. MEASURED: when the size of the desktop was asked for last.
        self.small, self.stale, self.looked, self.measured = None, set(), False, 0.0
        self.air = None  # the pictures go out in packets of their own: packets.py
        self.held, self.made = {"way": 0.0, "node": 0.0}, 0  # since the page was told last: for how long something new had to wait for what, and pictures made
        self.missed, self.mean, self.told = 0, 0.0, 0.0  # seconds that a picture takes here on average, and when the page heard how it goes

    def drawn(self, number, ms=0, work=None, waited=True):
        """The page has drawn this picture. How long that took tells how fast the connection is. It had all of it MS ago, and worked
        for WORK ms since it said so last. If it had not WAITED for it, the picture may have been there long before.
        Until 30 Dec 2026 the aim rose by 1 % with every picture, which is a third in a second, and beyond what the way had proven to
        take. So every two or three seconds the pictures stood in a queue for 0.2 to 0.5 s: many pictures on average, and a stop all the
        time. Now it follows the rule that WebRTC has for its films: at most 8 % more in a second, and when pictures wait, 85 % of what really arrived.
        A Wi-Fi also holds everything up for a moment now and then. Then the pictures after that are less late each time, and the way is
        no narrower than before: only a queue that stays for 0.4 s says that. Until it is gone, the film gets less: see ease().
        Ref: https://datatracker.ietf.org/doc/html/draft-ietf-rmcat-gcc-02 (section 5.5)"""
        now, size, sent = time.monotonic(), 0, 0.0
        came = now - ms / 1000  # when the browser had it and began to work on it
        for n in [n for n in self.times if n <= number]:
            when, some = self.times.pop(n)
            size, sent, trip = size + some, sent or when, came - when
            if n == self.empty:  # a few bytes on an empty way: this is how long it is
                if not self.flow and self.first[0]:
                    # Both trips vary by some ms. When the difference is no more than that, count the whole trip of the first picture:
                    # it is at least so quick, and twice as much is found within a second.
                    some, long = self.first
                    less = long - trip
                    self.flow = self.usual = some / (less if less > max(0.02, long * 0.3) else long)
                if trip > self.best * 1.5 + 0.02:  # it became longer, so it was not full, and what was held back can go
                    self.flow, self.quality = self.usual, 80
                    self.rate = self.most()
                    self.arrived.clear()
                self.empty, self.best, self.delay = 0, trip, trip
            else:
                # Its own bytes need their time as well. That is no queue, or a slow way would always seem to be late.
                own = min(some / self.flow, max(0.0, trip - self.best), 0.3) if self.flow and self.best else 0.0
                self.delay = self.delay * 0.7 + (trip - own) * 0.3
                self.best = min(self.best or 9.0, trip)
                self.trips.append((came, trip - own))
                if some > 4000:  # how quickly one larger piece gets through on its own
                    self.hint = self.hint * 0.8 + some / max(0.002, trip - self.best) * 0.2
                self.first = self.first if self.first[0] else (some, trip)
        self.seen = max(self.seen, number)
        if size:
            self.arrived.append((came, size))
            while len(self.arrived) > 2 and came - self.arrived[0][0] > 2:
                self.arrived.popleft()
        while len(self.trips) > 1 and came - self.trips[1][0] > 0.4:
            self.trips.popleft()
        passed, self.came, self.work = min(1.0, max(0.0, came - self.came)), came, self.work + (ms if work is None else work) / 1000
        if now - self.since > 1:
            self.flow = max(self.flow, self.really(2))  # so much came through, whatever else is true; after a hold-up a lot comes at once, so not from less
            self.usual, self.eyes, self.work = max(self.usual * 0.97, self.flow), self.eyes * 0.5 + self.work / (now - self.since) * 0.5, 0.0
            self.since = now
        if self.follow():
            return
        late = self.late()
        if self.eyes > 0.7:  # the browser is the limit: rougher pictures would not help it, but fewer that wait for it do
            late = 0.0 if self.playing or self.flow and self.heavy / self.flow < 0.06 else 0.1
        # A step back shows its effect only in what goes out after it. Until then, another one would answer the same lateness again.
        stays = self.trips and came - self.trips[0][0] >= 0.4 and min(t for _, t in self.trips) - self.best > 0.06
        if late > 0.1 and number > self.cut and (stays or late > 0.4 or not self.playing):
            found = self.really()
            if found > 1000:  # much less than last time may have been a hold-up: ask again soon, and believe it when it says the same
                self.patience, self.flow, self.full = 15 if found > self.full * 0.8 > 0 else 3, found, found
                if self.hinted:  # more was tried because single pieces were quick, and that was wrong: some ways let only the first bytes through at once
                    self.doubted, self.hinted = now + 60, False
            self.backed, self.hint = now, 0.0
            self.quality = max(35, self.quality - 8) if late > 0.15 else self.quality
            self.rate, self.cut = max(LEAST, min(self.rate, self.flow * 0.008) * 0.85), self.sent
        elif late < 0.05:
            self.quality = min(80, self.quality + 8 * passed)
            # Quickly to what the way took when it was full, then stay below that for a while and only then try more. When that comes
            # in time as well, the old limit is gone. When single pieces go through three times as quickly as that limit says, it is probably gone already.
            part = self.rate / (self.full * 0.008) if self.full else 2.0  # 0.008: kbit/s from bytes a second
            quick = self.full and self.hint > self.full * 3 and now > self.doubted
            self.hinted = self.hinted or bool(quick and part >= 0.9)
            more = 1.6 if part < 0.7 else 1.25 if quick else 1.08 if part < 0.9 else 1.25 if part > 1.15 else 1.0 if now - self.backed < self.patience else 1.04 if self.patience > 3 else 1.2
            self.rate = min(self.most(), max(self.rate, LEAST) * more ** passed)

    def follow(self):
        """Where packets come through, they say all this much better than whole pictures: how long the way is, what waits on it, what it takes."""
        if not self.air or not self.air.live:
            return False
        pace, late, now = self.air.pace, self.air.late(), time.monotonic()
        self.best, self.delay, self.flow, self.usual, self.hold, self.empty = pace.near, pace.near + late, pace.rate, pace.rate, 0.0, 0
        self.rate = max(LEAST, pace.rate * 0.008 * 0.9 * (1 - pace.lost))  # 0.9: each packet has a head, too
        if self.eyes > 0.7:
            late = 0.0 if self.playing or self.heavy / self.flow < 0.06 else 0.2
        if late > 0.15 and now - self.backed > 0.3:
            self.quality, self.backed = max(35, self.quality - 8), now
        elif late < 0.05:
            self.quality = min(80, self.quality + 8 * min(1.0, now - self.eased))
        self.eased = now
        return True

    def ease(self):
        """How much of its rate a film gets while pictures wait, so that the queue goes away: 1 when none does, half from 0.28 s on."""
        return max(0.5, 1 - 2 * max(0.0, self.late() - 0.03))

    def really(self, seconds=0.6):
        """Bytes in a second that arrived lately."""
        some = [a for a in self.arrived if a[0] >= self.came - seconds]
        return sum(size for _, size in some[1:]) / max(0.05, seconds / 4, some[-1][0] - some[0][0]) if len(some) > 1 else 0

    def late(self):
        """How much longer than the quickest picture they take now: pictures that wait on the way. A long way alone is no reason to send less."""
        return max(0.0, self.delay - self.best)

    def most(self):
        """The most for a film, in kbit/s: half more than what came lately, or was proven before. How much the way takes shows only when it is asked for.
        More than 5 bits a second for each dot of the desktop cannot be seen any more, but others who use the same air would notice it."""
        return max(LEAST, min(self.top(), self.flow * 0.012)) if self.flow else self.top()

    def top(self):
        return min(8000, 0.005 * self.size[0] * self.size[1]) if self.size else 8000

    def better(self):
        """Is a film better now? Only where single pictures spend longer on the way than a piece of film takes to make, and so long
        that fewer than 30 arrive in a second."""
        before, limit = self.playing, max(self.cost, 0.03) * (1.1 if self.playing else 1.5) * (0.5 if self.air and self.air.live else 1)
        film, now = bool(self.wanted and self.flow) and self.heavy / self.flow > limit, time.monotonic()
        self.enough = 0.0 if film or not before else self.enough or now
        self.playing = film or before and self.wanted and now - self.enough < 5  # not back and forth with every hiccup
        if self.playing and not before:
            self.rate = self.most()  # single pictures, always late, had lowered it
        return self.playing

    def form(self, count):
        """The kind of film, and whether it has half the width and height. Photographs in motion, 1280x720, 30 pictures/s, how near they came to the original
        (in dB, more is better) and what each took on the computer that measured it:
                         300 kbit/s   500    800    1200   2500     ms
            VP9, whole      30.8     34.0   35.9    37.3   39.1   7 to 11
            VP9, half       32.0     33.4   34.3    34.8   35.4   3 to 6
            VP8, whole      30.4     30.6   33.3    35.1   37.5   4 to 6    (below 640 kbit/s it cannot get any smaller)
        Darkhouse needs five times as long, and with more than 30 ms for each the film stutters. So there VP9 with the whole size is out, and half the size is the
        best up to 1100. When even that takes too long, because other programs need the processors as well, VP8 with half the size is what is left: 1.7 ms instead of 3
        on that test computer, for 1.4 dB less at 500 kbit/s and 0.5 at 1000. More pictures are worth more than that. After a minute it tries the better one again. What moves is to go on moving. Ref: https://www.w3.org/TR/mst-content-hint/ (motion: maintain-framerate)"""
        now, rate = time.monotonic(), min(self.rate, self.most()) * 921600 / count
        kind, half = self.is_ = self.is_ if self.is_[0] in self.kinds else (self.kinds[0], self.is_[1])
        if kind == "vp9" and not half and self.pieces > 8 and (self.cost > 0.03 or self.pieces > 30 and self.apart > 0.036):
            self.slow = True  # it stays so for as long as this desktop is shown
        elif half and kind == "vp9" and self.pieces > 20 and self.cost > 0.028 and "vp8" in self.kinds:
            self.cheap, self.turned = now + 60, now - 9
        elif self.turned and now - self.turned < 5:
            return self.is_
        if "vp9" not in self.kinds:
            new, border = ("vp8", "vp8"), 600
        elif self.slow and "vp8" in self.kinds:
            new, border = ("vp9", "vp8"), 1100
        else:
            new, border = ("vp9", "vp9"), 380
        # Where only the processor is too slow for the whole size, three quarters of it: 0.56 of the dots, and small letters can still be read. With half the size they
        # cannot, and on Darkhouse that was so for most of the time. The way is no reason for that: with few bits, fewer dots look better.
        less, crowded = rate < border * (1.25 if half else 0.8 if self.is_[0] == new[1] and self.turned else 1), now < self.half_only
        mid = crowded and not less and now >= self.mid_off and "vp8" in self.kinds and bool(self.shrink) and not self.size[0] % 8 and not self.size[1] % 8
        less = less or crowded and not mid
        new = "vp8" if less and now < self.cheap else new[not less], less and not self.size[0] % 4 and not self.size[1] % 4
        if new != self.is_ or mid != self.mid or not self.turned:
            self.mid, self.is_, self.turned, self.cost, self.steady, self.pieces = mid, new, now, 0.0, 0.0, 0
        elif mid:
            # VP9 with half the size, which is next, takes hardly less where this takes 25 ms. Until 2 Jan 2027 half a second above 34 ms was enough, and then it was off for as
            # long as the whole size, 1 to 16 minutes. So Darkhouse had half the size for 48 % of a view in which three quarters took 25 ms.
            if self.pieces > 60 and self.steady > 0.034:
                self.mid_off, self.mid_wait = now + self.mid_wait, min(120, self.mid_wait * 2)
            elif now - self.turned > 60:
                self.mid_wait = 15
        elif self.pieces > 30 and self.cost > 0.026 and not less:
            # Even that takes too long here. 30 pictures/s leave 33 ms for each, and reading and sending need their part of that. Until 1 Jan 2027 the limit was 36 ms.
            # So ws24 and Darkhouse stayed at 29 to 34 ms and 19 pictures/s, and with half the size ws24 made 22 to 25 in the same minutes. Each new try costs
            # pictures, so the next one comes later each time.
            self.half_only, self.wary = now + self.wary, min(960, self.wary * 2)
            self.mid_off = 0.0
        return self.is_

    def doubt(self):
        """Pictures are late: is the way full, or only longer than before? Let it run empty, at most every 10 s, and then send a few
        bytes. Says when it is time for them. The first ones go out right after the first picture."""
        now = time.monotonic()
        if self.air and self.air.live:
            return False
        roughest = self.rate < LEAST * 1.1 if self.playing else self.quality <= 35  # and still late: then it is hardly the amount
        if self.empty or now < self.again - 7 * roughest or self.again and self.late() < 0.08:
            self.hold = 0.0
        elif self.sent > self.seen and now - (self.hold or now) < 2:
            self.hold = self.hold or now
        else:  # it is empty, or the page does not answer now
            self.hold, self.again = 0.0, now + 10
            self.empty = 0 if self.sent > self.seen else self.sent + 1
            return self.empty > 0
        return False

    def play(self, wanted):
        """The films that the page can play, the best one first; none if it could not after all."""
        with self.busy:
            if self.film and wanted == self.asked:
                return  # it plays already
            self.asked = wanted
            self.kinds = [k for k in (wanted if isinstance(wanted, list) else ["vp8"] if wanted else []) if k in Film.SETTINGS]
            self.wanted, self.pieces = bool(self.kinds), 0
            if self.film:
                self.film.end()
                self.film = None

    def room(self):
        """May another picture go out? Several, so that the way there and back does not limit the number for each second."""
        late, open_ = self.late(), self.sent - self.seen
        if self.hold or open_ > (20 if self.quick else 40):
            return False
        if not self.seen and not (self.air and self.air.live):
            # Nothing is known about the way yet. Five pictures at once were 250 kB, and at 0.3 Mbit/s nothing else moved for 7 s.
            return open_ + self.pending < 1
        if self.air and self.air.live and self.eyes <= 0.7:
            # What is not read from the screen while the air stands still is missing later. The page bridges 0.7 s while you only watch, and
            # nothing while you use mouse and keyboard: then old pictures are worse than missing ones.
            return self.air.waiting < self.air.pace.sure() * (self.best + (0.2 if self.quick else 0.7)) + 4000
        if self.playing and self.flow and self.eyes <= 0.7:
            # Pieces of a film differ much in size, so count bytes. For half a second, since the page bridges a hold-up of a quarter: what is
            # not read from the screen meanwhile is missing later. A way that is really too narrow gets less through ease().
            return open_ < 2 or sum(size for _, size in self.times.values()) < self.flow * (self.best + 0.5)
        some = 1 if late > 0.5 else 2 if late > 0.2 or self.eyes > 0.7 else 5
        return open_ < some + (min(10, round(self.best * 40)) if late < 0.2 else 0)  # a long way holds more

    def same(self):
        """Has the desktop still the same size? The answer needs two turns of a processor, so it is asked for twice in a second."""
        now = time.monotonic()
        if now - self.measured > 0.5:
            self.measured = now
            return self.screen.measure() == self.size
        return True

    def look(self, whole=False):
        """Read what changed and say which parts differ from what the page has."""
        self.looked, half = False, bool(self.playing and self.film and self.is_[1] and self.film.size[0] * 2 == self.size[0])
        self.small = self.small if half else None
        if self.now is None or not self.damage and not half or whole and not half or not self.same():
            if self.damage:
                self.screen.where()
            new = self.screen.grab()
            if new is None:
                return []
            self.small = None
            self.stale.clear()
            if self.now is None or self.size != self.screen.size:
                self.now, self.size, self.rough = bytearray(new), self.screen.size, {}
                return [[0, 0, *self.size]]
            parts = changed(self.now, new, *self.size)
            if parts:
                self.now = bytearray(new)
            return parts
        wide, out = self.size[0], []
        news = self.screen.where() if self.damage else []
        if whole or not self.damage:
            news = [[0, 0, *self.size]]
        if half and sum(w * h for _, _, w, h in news) >= 40 * TILE * TILE:
            return self.glimpse(news)
        for x, y, w, h in news:
            data = self.screen.grab((x, y, w, h))
            if data is None:
                return out
            if w == wide:
                place = slice(y * wide * 4, (y + h) * wide * 4)
                parts = changed(memoryview(self.now)[place], data, wide, h)
                self.now[place] = data
            else:
                parts = changed(cut(self.now, wide, (x, y, w, h)), data, w, h)
                for r in range(h) if parts else ():
                    self.now[((y + r) * wide + x) * 4:((y + r) * wide + x + w) * 4] = data[r * w * 4:(r + 1) * w * 4]
            self.stale.difference_update(squares((x, y, w, h)))
            found = [[x + left, y + down, *size] for left, down, *size in parts]
            for part in found if self.small else ():
                self.shrunk(part, smaller(self.now, wide, part, self.shrink)[0])
            out += found
        return out

    def shrunk(self, part, dots):
        """This part of SMALL is new."""
        x, y, w, h = (v // 2 for v in part)
        wide = self.size[0] // 2
        for r in range(h) if w < wide else ():
            self.small[((y + r) * wide + x) * 4:((y + r) * wide + x + w) * 4] = dots[r * w * 4:(r + 1) * w * 4]
        if w == wide:
            self.small[y * wide * 4:(y + h) * wide * 4] = dots

    def glimpse(self, news):
        """The same with half the width and height, which is all that the film shows now. On Darkhouse reading, comparing and copying the whole desktop took as long
        as packing it. What stands still again is read once more, and sent exactly: still()."""
        wide, tall = (v // 2 for v in self.size)
        if not self.small:
            news = [[0, 0, *self.size]]
        out, self.looked = [], True
        for part in news:
            found = self.screen.little(part, self.shrink)
            if not found:  # its size changes just now
                self.small, self.measured = None, 0.0
                return []
            data, w, h = found
            x, y = part[0] // 2, part[1] // 2
            if self.small:
                old = memoryview(self.small)[y * wide * 4:(y + h) * wide * 4] if w == wide else cut(self.small, wide, (x, y, w, h))
                parts = changed(old, data, w, h, TILE // 2)
                del old
                if parts:
                    self.shrunk(part, data)
            else:
                self.small, parts = bytearray(data), [[0, 0, wide, tall]]
            out += [[2 * (x + left), 2 * (y + down), 2 * a, 2 * b] for left, down, a, b in parts]
        for part in out:
            self.stale.update(squares(part))
        return out

    def renew(self, parts):
        """These are to be sent exactly, so read them as they are, if only half of them was read last."""
        for part in parts:
            if self.stale.intersection(squares(part)):
                x, y, w, h = part
                data, wide = self.screen.grab(part) if self.damage else None, self.size[0]
                for r in range(h) if data is not None else ():
                    self.now[((y + r) * wide + x) * 4:((y + r) * wide + x + w) * 4] = data[r * w * 4:(r + 1) * w * 4]
                self.stale.difference_update(squares(part))
        return parts

    def pack(self, parts, exact=False, small=None):
        with self.busy:
            return self.packed(parts, exact, small)

    def packed(self, parts, exact, small):
        """SMALL: only half the width and height was read, and this is it. So it is for the film, even if the next one will be another."""
        rows, now = [], time.monotonic()
        moving = [] if exact else parts if small else [p for p in parts if p[2] * p[3] > 4 * TILE * TILE and not p[2] % 2 and not p[3] % 2]
        large = sum(w * h for _, _, w, h in moving) >= 40 * TILE * TILE  # smaller ones are cheaper as single pictures
        if small and (not self.film or self.film.size[0] * 2 != self.size[0]):  # there is another film meanwhile, or none
            self.rough.update((place, now) for part in parts for place in squares(part))
            return rows
        if large and self.better() or small:
            try:
                kind, half = self.form(self.size[0] * self.size[1]) if large else self.is_
                size = tuple(v // 2 for v in self.size) if half else tuple(v * 3 // 4 for v in self.size) if self.mid else self.size
                if (half or not small) and (not self.film or self.film.size != size or self.film.kind != kind):
                    self.film = self.filmed(size, kind)
                # With half the size, more than this cannot be seen: 2.5 instead of 1.2 Mbit/s came 0.6 dB nearer, and took a third more of the processor.
                self.film.aim(min(self.rate, self.most(), self.able, (0.0028 if self.mid and not half else 0.0016) * self.size[0] * self.size[1] if self.film.size[0] < self.size[0] else 9999) * self.ease())
                since = time.monotonic()
                piece = self.film.make(small or self.now, self.size[0] // (2 if small else 1), moving, self.shrink if half or self.mid else None, bool(small))
                if not piece:
                    raise OSError("no piece came")
                self.pieces += 1
                self.cost = self.cost * 0.9 + (time.monotonic() - since) * 0.1 if self.cost else time.monotonic() - since
                self.steady = self.steady * 0.98 + self.cost * 0.02 if self.steady else self.cost
                if self.pieces % 10 == 9:
                    self.able = max(1000, min(self.able, self.film.rate) * 0.85) if self.cost > (0.034 if self.mid else 0.028) else min(8000, self.able * 1.05) if self.cost < (0.028 if self.mid else 0.022) else self.able
                rows = [(part, b"" if n else piece, self.film.kind) for n, part in enumerate(moving)]
                parts = [p for p in parts if p not in moving]
                for part in moving:
                    self.rough.update((place, now) for place in squares(part))
            except (OSError, AttributeError):
                self.play(False)  # single pictures it is
        for part in parts:
            x, y, w, h = part
            places = squares(part)
            if self.jpeg and not exact and w * h > 4 * TILE * TILE:
                if not self.sent and not w % 2 and not h % 2:  # the first one shows quickly on a slow way too, and becomes exact after that
                    dots, a, b = smaller(self.now, self.size[0], part, self.shrink)
                    rows.append((part, self.jpeg.make(dots, a, [0, 0, a, b], 60), "jpeg"))
                    self.heavy = 3 * len(rows[-1][1])  # what a whole one would be, about
                else:
                    rows.append((part, self.jpeg.make(self.now, self.size[0], part, int(self.quality)), "jpeg"))
                if large and self.sent:
                    self.heavy = self.heavy * 0.9 + len(rows[-1][1]) * 0.1 if self.heavy else len(rows[-1][1])
                self.rough.update(dict.fromkeys(places, now))
            else:
                rows.append((part, png(cut(self.now, self.size[0], part), w, h), "png"))
                if exact:
                    self.fine = self.fine * 0.7 + len(rows[-1][1]) / (w * h) * 0.3
                for p in places:
                    self.rough.pop(p, None)
        return rows

    def filmed(self, size, kind):
        """A new film, in this form or in another one that works here."""
        self.asked = None
        self.play(self.kinds)
        self.apart = 0.02
        while True:
            try:
                # Several threads wait for each other at every row of squares, and where processors are short, each time for a turn as well. One alone took 40 %
                # less of the processor for VP8 and 15 % less for VP9 with half the size, and was not slower with either.
                return Film(*size, kind, 1 if kind == "vp8" or size[0] < self.size[0] or self.waits.get("cpu", 0) > 30 else 0)
            except (OSError, AttributeError):
                self.kinds = [k for k in self.kinds if k != kind]
                if not self.kinds:
                    raise
                kind = self.kinds[0]

    def still(self):
        """Rough parts that have not changed for a while, two rows at a time so that nothing else has to wait long. On a slow way
        less at a time, as much as it takes in 0.3 s; and nothing while pictures are late: then a film only seems to stand still."""
        old, parts = time.monotonic() - self.calm(), []
        some = max(2, int(self.flow * 0.3 / (TILE * TILE * self.fine))) if self.flow else 1000
        for r in sorted({r for (r, c), when in self.rough.items() if when < old})[:2] if self.late() < 0.2 else ():
            columns = sorted(c for (row, c), when in self.rough.items() if row == r and when < old)
            columns = [c for c in columns if c < columns[0] + some]
            some -= columns[-1] - columns[0] + 1
            x, y = min(columns) * TILE, r * TILE
            parts.append([x, y, min(self.size[0], (max(columns) + 1) * TILE) - x, min(TILE, self.size[1] - y)])
            if some < 1:
                break
        return parts

    def calm(self):
        """How long a part has to stay as it is until it counts as still: longer than the pictures are apart."""
        return max(0.4, 3 * self.delay)

    def how(self):
        """Once in a second, for the page: what kind of picture it gets, what the way takes, and what keeps it from getting more."""
        now = time.monotonic()
        if now - self.told < 1:
            return {}
        passed, self.told, shown = now - self.told, now, {}
        if self.damage and passed < 60:
            shown["changes"] = round((getattr(self.screen, "changes", 0) - self.counted) / passed)
        self.counted = getattr(self.screen, "changes", 0)
        for kind in ("cpu", "io", "memory"):
            if found := re.search(r"^some avg10=([\d.]+)", small_text(f"/proc/pressure/{kind}"), re.M):
                shown[kind] = self.waits[kind] = round(float(found[1]))
        power = getattr(self.screen, "power", None)
        shown["monitor"] = power.state() if power else ""
        # Fewer pictures than the screen there has: what did the next one wait for? Until 31 Dec 2026 only the amount was looked at. A computer that makes few pictures
        # sends little, so the way looked narrow, and was blamed for 11 pictures/s although it had nothing to do.
        live, new, made = self.air and self.air.live, shown.get("changes", getattr(self.screen, "rate", 0)), round(self.made / passed)
        few, held, self.held, self.made = new >= 8 and made < 0.8 * min(new, 30), self.held, {"way": 0.0, "node": 0.0}, 0
        aim, enough = min(self.rate, self.most()), 0.9 * self.top()
        full = self.late() > 0.1 or self.flow and (aim < min(enough, self.able) if self.playing else self.quality < 65) and (not live or now - self.air.pace.when < 15)
        limit = "browser" if self.eyes > 0.7 else max(held, key=held.get) if few else "way" if full else "node" if self.mean > 0.045 or self.playing and self.able < enough else ""
        flow = self.air.pace.proven if live else self.flow
        return {"how": {"film": self.playing, "kind": self.film.kind if self.playing and self.film else "", "fine": round(self.film.rate if self.playing and self.film else self.quality), "way": round(self.best * 1000), "now": round(self.delay * 1000), "flow": round(flow / 125000, 1), "limit": limit, "half": self.playing and self.is_[1], "mid": bool(self.playing and self.mid), "pack": round(self.cost * 1000) if self.playing else 0, "made": made, "slow": self.slow,
                        "packets": bool(self.air and self.air.live), "lost": round(100 * self.air.pace.lost) if self.air and self.air.live else 0,
                        "twice": round(100 * self.air.strays / max(1, self.air.sent)) if self.air and self.air.live else 0, **shown}}

    def rest(self, work):
        """How long to wait after WORK seconds of processor time, those of all threads together. A film is packed by several at once, so
        with 4/5 of one processor a slow computer with three idle ones made 20 pictures a second of a video that has 30. Now it may be
        4 of 10 processors, but 4/5 of one as before where programs wait for their turn."""
        wait = work / (0.8 if self.waits.get("cpu", 0) > 50 else max(0.8, (os.cpu_count() or 1) * 0.4))
        self.apart = self.apart * 0.95 + wait * 0.05
        return wait

    def head(self, rows):
        self.sent, self.made = self.sent + 1, self.made + bool(rows)
        self.mean = self.mean * 0.9 + self.took * 0.1 if rows else self.mean
        self.times[self.sent] = time.monotonic(), sum(len(r[1]) for r in rows)
        still = self.quiet.pop(self.at, 0)
        return {"n": self.sent, "at": round((self.at - self.begun) * 1000), **({"still": still} if still >= 100 and rows else {}), "w": self.size[0], "h": self.size[1], "ms": round(self.took * 1000), "rects": [[*part, len(data), kind] for part, data, kind in rows], **self.how()}


def small_text(path):
    try:
        with open(path) as f:
            return f.read(4096)
    except OSError:
        return ""


def watched():
    """How many live pictures of this desktop go out now. They share the processors and the way with whatever is measured here."""
    views = 0
    for pid in filter(str.isdigit, os.listdir("/proc")):
        words = small_text(f"/proc/{pid}/cmdline").split("\0")
        views += len(words) > 4 and "_own=" in words[2] and words[4] == "view"
    return views


def age():
    """Seconds since this program was started: how long it took to get here, which is not the sign-in."""
    try:
        return round(float(small_text("/proc/uptime").split()[0]) - int(small_text("/proc/self/stat").rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK"), 2)
    except (ValueError, IndexError):
        return 0.0


class Hand:
    """Packs one picture while the next one is read: on Darkhouse, where that takes 25 and 12 ms, this makes 30 pictures in a second instead of 25. A next
    picture that changes the same dots in the meantime only tears this one, and then sends them again anyway."""

    def __init__(self, stream, ring):
        self.stream, self.ring, self.jobs, self.done, self.at, self.next, self.took = stream, ring, queue.SimpleQueue(), None, 0.0, None, 0.03
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            parts, exact, small, at, looked = self.jobs.get()
            since, fault, rows = time.monotonic(), None, []
            try:
                rows = self.stream.pack(parts, exact, small)
            except Exception as exc:  # the program ends with it, but not here
                fault = exc
            took = time.monotonic() - since
            self.took = self.took * 0.8 + took * 0.2
            self.done = rows, at, looked + took, fault
            self.ring()

    def give(self, *job):
        """Packs this now, or when it has done the one before."""
        self.stream.pending += 1
        if self.at:
            self.next = job
        else:
            self.at = time.monotonic()
            self.jobs.put(job)

    def result(self):
        """What is packed, if there is something new."""
        done, self.done = self.done, None
        if done:
            self.at, job, self.next, self.stream.pending = 0.0, self.next, None, 0
            if job:
                self.give(*job)
            if done[3]:
                raise done[3]
        return done


class Trial:
    """A made-up video in place of the desktop, for "scripts/xlab.sh node try": it needs no window there and nobody who looks. A picture that glides, and in the
    middle of it squares that are new 30 times a second, so that it uses all that the way takes."""

    def __init__(self, size=(1280, 720)):
        self.size, self.d, self.t, self.waiting, self.armed, self.begun, self.last = size, 0, None, False, 0.0, time.monotonic(), (-1, b"")
        read, self.keep = os.pipe()  # nothing ever comes from here
        nothing = lambda *_: 0  # noqa: E731
        self.x = types.SimpleNamespace(XConnectionNumber=lambda _: read, XPending=nothing, XSync=nothing, XResetScreenSaver=nothing)
        self.clip = types.SimpleNamespace(on=False)
        self.watch = self.told = self.arm = self.end = nothing
        self.quiet = 0
        self.power, self.rate = types.SimpleNamespace(wake=nothing, state=lambda: ""), 30
        some = random.Random(4)
        # Soft hills and valleys of colour, 90 squares high and scrolled by some rows with each picture.
        rows = [b"".join(bytes((40 + c * r % 170, 60 + (c * 3 + r * 5) % 140, some.randrange(30, 220), 255)) * 16 for c in range(size[0] // 16)) for r in range(90)]
        self.tall = b"".join(row * 16 for row in rows)
        self.some = [some.randbytes(3) + b"\xff" for _ in range(997)]

    def measure(self):
        return self.size

    def grab(self, part=None):
        turn = int((time.monotonic() - self.begun) * 30)
        if turn != self.last[0]:
            wide = self.size[0] * 4
            dots = bytearray(self.tall[turn * 3 % 700 * wide:][:self.size[1] * wide])
            for r in range(12):  # 20 by 12 squares of 16 dots
                line = b"".join(self.some[(turn * 7 + r * 31 + c * 17) % 997] * 16 for c in range(20))
                for y in range(256 + r * 16, 272 + r * 16):
                    dots[y * wide + 1920:y * wide + 1920 + len(line)] = line
            self.last = turn, dots
        return self.last[1]

    def little(self, part, shrink):
        return smaller(self.grab(), self.size[0], part, shrink)


def serve(films=(), screen=None):
    """FILMS: what the page can play, the best one first. Known from the start, so that no large single pictures go out before that. "slow" among them: this computer
    was too slow for the largest film the last time, so it need not find that out again, which takes some seconds that stutter."""
    screen, out = screen or Screen(), sys.stdout.buffer
    stream, rest = Stream(screen), b""
    ears = [0, screen.x.XConnectionNumber(ctypes.c_void_p(screen.d))]
    used = time.process_time()
    dirty, due, full, pause, spoke, awake = True, 0.0, 0.0, 0.05, time.monotonic(), 0.0
    new = same = time.monotonic()  # when something new was seen last, and when a look found nothing new
    bell = os.pipe()
    os.set_blocking(bell[1], False)

    def write(blob):
        out.write(blob)
        out.flush()

    def ring():
        with contextlib.suppress(BlockingIOError):
            os.write(bell[1], b".")
    air = stream.air = packets.Out(write, ring)

    def send(head, parts=()):
        air.send(json.dumps(head).encode() + b"\n" + b"".join(parts))

    def seen(told):
        stream.drawn(int(told["seen"]), int(told.get("ms", 0)), told.get("work"), told.get("waited", True))
    hand, looks = Hand(stream, ring), 0.005
    stream.play([f for f in films if f in Film.SETTINGS])
    stream.slow = "slow" in films
    screen.clip = screen.clip or Clip(screen.x, screen.d, screen.root, send)
    screen.x.XSync(screen.d, 0)
    write(json.dumps({"ready": 1, "control": bool(screen.t), "began": age(), "packets": air.offer(), **({"views": watched()} if isinstance(screen, Trial) else {})}).encode() + b"\n")
    ears.append(bell[0])
    try:
        while True:
            if stream.sent and stream.doubt():  # after the first picture: that one is small because nothing was sent before it
                send(stream.head([]))
            stream.follow()
            now = time.monotonic()
            # Wait for the page, for the X server, or for the next thing that is planned.
            plan = [spoke + 10] + ([now + 0.1] if stream.hold else []) + ([screen.armed + 0.008] if screen.waiting and stream.damage else [])
            room = stream.room()
            waits = "way" if not room else "node" if hand.next or hand.at or now < due else ""
            if room and not hand.next and not (hand.at and (now > full or not stream.damage)):
                soon = max(due, hand.at + hand.took - looks) if hand.at else due  # so that the next one is ready when the hand is
                plan += [soon if dirty or not stream.damage else max(soon, full)]
                plan += [] if hand.at else [max(due, min(stream.rough.values()) + stream.calm() + 0.01, now + 0.1 * (stream.late() >= 0.2))] if stream.rough else []
                air.eager = False
            else:
                air.eager = True
            ready = select.select(ears, [], [], max(0, min(plan) - now) if not screen.x.XPending(ctypes.c_void_p(screen.d)) else 0)[0]
            if waits and (dirty or not stream.damage):
                stream.held[waits] += time.monotonic() - now
            if bell[0] in ready:
                os.read(bell[0], 4096)
                told, air.told = air.told, {}
                if told:
                    seen(told)
            if 0 in ready:
                data = os.read(0, 65536)
                if not data:
                    return
                *lines, rest = (rest + data).split(b"\n")
                for want in map(json.loads, filter(None, lines)):
                    if want.get("port"):
                        air.answer(int(want["port"]), float(want.get("flow", 0)))
                    if want.get("seen"):
                        seen(want)
                    if "clip" in want:
                        screen.clip.on = stream.quick = bool(want["clip"])
                    if want.get("wake") or want.get("clip"):
                        screen.power.wake()
                        stream.told = 0.0  # the page hears at once that it is on
                    if "film" in want:
                        stream.play(want["film"])
                    for event in want.get("input", []) if screen.t else []:
                        screen.do(event)
                        screen.x.XSync(screen.d, 0)
                        due, pause = min(due, time.monotonic() + 0.015), 0.03  # what you did shows quickly
            if screen.told() and stream.damage:
                dirty = True
            if stream.damage:
                screen.arm()
            if done := hand.result():
                rows, stream.at, stream.took, _ = done
                if rows:
                    send(stream.head(rows), [r[1] for r in rows])
                    spoke = time.monotonic()
            now = time.monotonic()
            if screen.clip.on and now - awake > 30:  # it does not fall asleep while you use it
                screen.x.XResetScreenSaver(ctypes.c_void_p(screen.d))
                awake = now
            if now - spoke > 10 and stream.size:
                send(stream.head([]))  # so that both ends notice when the other one is gone
                spoke = now
            if now < due or not stream.room() or hand.next or hand.at and now < hand.at + hand.took - looks:
                continue
            parts, exact, whole = [], False, now > full
            if hand.at and (whole or not stream.damage or stream.now is None or not stream.same()):
                continue  # it still needs the old one
            if dirty or whole or not stream.damage:
                quiet = not dirty and stream.damage and stream.now is not None
                dirty, parts = False, stream.look(whole)
                if whole:
                    full = now + 2  # some programs draw past the X server's notice, so compare everything now and then
                    if quiet and parts:
                        # Reading a notice uses it up, and the next one comes only after where(). Until 30 Dec 2026 it was read here and
                        # forgotten. Then a film stood still for 2 s now and then, and was sent dot by dot meanwhile.
                        dirty = screen.told()
                        stream.missed += not dirty
                        if stream.missed > 2:  # it cannot be relied on here
                            stream.damage = False
                looks = looks * 0.8 + (time.monotonic() - now) * 0.2
            small = stream.small if stream.looked and parts else None  # it keeps this one, even if the next look has no more use for it
            if not parts and stream.rough and not hand.at:
                parts, exact = stream.renew(stream.still()), True
            if parts:
                # For how long did nothing change there before this one? The page needs that to say whose fault a stop is. A picture that only repeats a part in full
                # quality comes because nothing has changed since the last one.
                stream.quiet[now] = max(screen.quiet, round(1000 * ((now if exact else same) - new)))
                screen.quiet, new = 0, now
                hand.give(parts, exact, small, now, time.monotonic() - now)
                pause = 1 / 60
            else:
                same = now
                pause = pause if stream.damage else min(0.4, pause * 1.2)
            # At most 60 for each second. Time in which others work does not count.
            work, used = time.process_time() - used, time.process_time()
            due = now + max(pause if parts or not stream.damage else 1 / 60, stream.rest(work))
    finally:
        air.end()
        screen.end()


def speed():
    """What limits the number of pictures: reading them, packing them, or the way? For `node speed`."""
    lines = iter(sys.stdin.buffer.readline, b"")
    for line in lines:  # how long is the way there and back
        if line != b"ping\n":
            break
        os.write(1, b"pong\n")
    screen, tell = Screen(), {}
    data = None
    stream = Stream(screen)

    def each(work, times=8):
        since = time.monotonic()
        for _ in range(times):
            work()
        return round((time.monotonic() - since) * 1000 / times, 1)
    tell["read"], data = each(screen.grab), bytearray(screen.grab() or b"")
    if screen.shared:  # and without shared memory, as before
        keep, screen.shared = screen.shared, None
        tell["socket"], screen.shared = each(screen.grab, 4), keep
    wide, high = screen.size
    whole = [0, 0, wide, high]
    tell["size"] = [wide, high]
    try:
        for kind in ("vp8", "vp9"):
            film = Film(wide, high, kind)
            tell["film" if kind == "vp8" else kind], tell["libyuv"] = each(lambda: film.make(data, wide, [whole])), bool(film.quick)
    except (OSError, AttributeError) as exc:
        tell["no film"] = str(exc)
    if stream.jpeg:
        tell["jpeg"] = each(lambda: stream.jpeg.make(data, wide, whole, 60))
    else:
        tell["png"] = each(lambda: png(data, wide, high), 1)
    tell["notice"], tell["load"], tell["cores"] = stream.damage, round(os.getloadavg()[0], 1), os.cpu_count()
    os.write(1, json.dumps(tell).encode() + b"\n")
    piece, until = os.urandom(65536), time.monotonic() + 3
    while time.monotonic() < until:  # as much as the way takes in 3 s
        sys.stdout.buffer.write(piece)
    sys.stdout.buffer.flush()


class Opus:
    """Packs 20 ms of sound into about 240 bytes instead of 3840. Not packed, it takes 1.5 Mbit/s: on a way of 2 Mbit/s, with a video, the
    pictures then came 6 s late in a test, and 0.2 s late without sound.
    Ref: https://opus-codec.org/docs/opus_api-1.5/group__opus__encoder.html and https://www.rfc-editor.org/rfc/rfc6716"""

    def __init__(self):
        self.o, error, num, ptr = ctypes.CDLL("libopus.so.0"), ctypes.c_int(), ctypes.c_int, ctypes.c_void_p
        self.o.opus_encoder_create.restype, self.o.opus_encoder_create.argtypes = ptr, [ctypes.c_int32, num, num, ptr]
        self.o.opus_encode.argtypes = [ptr, ptr, num, ptr, ctypes.c_int32]
        self.e = self.o.opus_encoder_create(48000, 2, 2049, ctypes.byref(error))  # 2049: music as well as speech
        if not self.e:
            raise OSError(f"opus: error {error.value}")
        self.o.opus_encoder_ctl(ptr(self.e), num(4002), ctypes.c_int32(96000))  # bits a second
        self.o.opus_encoder_ctl(ptr(self.e), num(4010), ctypes.c_int32(5))  # how much work, of 10
        self.out = ctypes.create_string_buffer(4000)

    def pack(self, piece):
        size = self.o.opus_encode(self.e, piece, 960, self.out, len(self.out))
        if size < 0:
            raise OSError(f"opus: error {size}")
        return self.out.raw[:size]


class Flow:
    """Sound that waits on the way is worth nothing. The page says which piece it has; when a second of them is on its way, leave some
    out until nearly all have arrived. So a way that is too narrow gives gaps, and not a delay that grows."""

    def __init__(self, most=50, few=5):
        self.sent, self.seen, self.most, self.few, self.holds = 0, 0, most, few, False

    def told(self, news):
        self.seen = max(self.seen, int(news.get("seen") or 0))

    def may(self):
        waits = self.sent - self.seen
        self.holds = waits > (self.few if self.holds else self.most)
        self.sent += not self.holds
        return not self.holds


def listen(how=""):
    """What the speakers of this computer play: 48000 times a second, two channels of 16 bits, in pieces of 20 ms. HOW: opus or raw,
    each piece with its length in two bytes ahead of it; without it as before, for a page that does not know that.
    Ref: https://www.freedesktop.org/software/pulseaudio/doxygen/simple.html"""
    class Spec(ctypes.Structure):
        _fields_ = [("format", ctypes.c_int), ("rate", ctypes.c_uint32), ("channels", ctypes.c_uint8)]
    try:
        p, names = ctypes.CDLL("libpulse-simple.so.0"), ctypes.CDLL("libpulse.so.0")
    except OSError:
        raise SystemExit("no sound: the library libpulse-simple is not installed there (the package pulseaudio-libs in Fedora, libpulse0 in Ubuntu and Debian)") from None
    p.pa_simple_new.restype, names.pa_strerror.restype = ctypes.c_void_p, ctypes.c_char_p
    p.pa_simple_new.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int] + [ctypes.c_char_p] * 2 + [ctypes.c_void_p] * 4
    p.pa_simple_read.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    piece, error, out = ctypes.create_string_buffer(3840), ctypes.c_int(), sys.stdout.buffer
    spec, sizes = Spec(3, 48000, 2), (ctypes.c_uint32 * 5)(*[0xFFFFFFFF] * 4, len(piece))
    # 2: record. The monitor of the speakers is what they play; a microphone is another source and is never opened.
    link = p.pa_simple_new(None, b"xlab", 2, b"@DEFAULT_MONITOR@", b"for the control desk", ctypes.byref(spec), None, sizes, ctypes.byref(error))
    if not link:
        raise SystemExit(f"no sound server of yours answers there ({(names.pa_strerror(error) or b'unknown').decode()}). Is somebody logged in at its screen as you?")

    pack, flow = None, Flow()
    if how == "opus":
        try:
            pack = Opus()
        except (OSError, AttributeError):
            how = "raw"  # and the page says so

    def write(blob):
        out.write(blob)
        out.flush()
    air = packets.Out(write, lambda: flow.told(air.told), twice=True)  # as the picture does: one lost packet in an ssh connection holds up all that comes after it

    def until_gone():
        for line in sys.stdin.buffer:
            with contextlib.suppress(ValueError, TypeError, AttributeError):
                want = json.loads(line)
                flow.told(want)
                if want.get("port"):
                    air.answer(int(want["port"]), float(want.get("flow", 0)))
        os._exit(0)
    threading.Thread(target=until_gone, daemon=True).start()
    write(json.dumps({"ready": 1, **({"as": how, "packets": air.offer()} if how else {})}).encode() + b"\n")
    silent, nothing = 0, bytes(len(piece))
    while p.pa_simple_read(link, piece, len(piece), ctypes.byref(error)) == 0:
        silent = silent + 1 if piece.raw == nothing else 0
        if silent < 25 or silent % 500 == 0:  # silence is not sent, except once in 10 s to notice when nobody listens
            if how and not flow.may():
                continue
            data = pack.pack(piece) if pack else piece.raw
            if how:
                air.send(len(data).to_bytes(2, "big") + data)
            else:
                write(data)
    raise SystemExit("the sound ended: " + (names.pa_strerror(error) or b"unknown").decode())
# END screen.py
