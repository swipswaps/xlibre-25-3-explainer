#!/usr/bin/env python3
"""Press and release keys on a display, one after another, as the keyboard would.

  DISPLAY=:90 XAUTHORITY=FILE press_keys.py F10 Shift+Tab Escape
  DISPLAY=:90 XAUTHORITY=FILE press_keys.py "type=Some words" Control+s

The key events come from the X server itself (XTEST), so a program cannot tell them from typing.
Only for the windows of xlab.sh: use the display of the window, never your desktop's.
Ref: https://www.x.org/releases/current/doc/libXtst/xtestlib.html
"""
import ctypes
import ctypes.util
import sys

NAMES = {"Shift": "Shift_L", "Control": "Control_L", " ": "space"}


def main(names):
    x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    test = ctypes.CDLL(ctypes.util.find_library("Xtst") or "libXtst.so.6")
    x.XOpenDisplay.restype, x.XStringToKeysym.restype = ctypes.c_void_p, ctypes.c_ulong
    x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_ubyte
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    test.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    display = x.XOpenDisplay(None)
    if not display:
        raise SystemExit("cannot open this display")
    x.XkbKeycodeToKeysym.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_int, ctypes.c_int]
    x.XkbKeycodeToKeysym.restype = ctypes.c_ulong

    def one(letter):
        """How this keyboard layout makes a letter: the key alone, or with Shift."""
        sym = x.XStringToKeysym(NAMES.get(letter, letter).encode())
        code = x.XKeysymToKeycode(display, sym)
        for level, how in ((0, letter), (1, "Shift+" + letter)):
            if sym and code and x.XkbKeycodeToKeysym(display, code, 0, level) == sym:
                return how
        raise SystemExit("this keyboard layout cannot type: " + letter)

    steps = []  # worked out completely before the first key, so that nothing is typed by halves
    for name in names:
        steps += [one(letter) for letter in name[5:]] if name.startswith("type=") else [name]
    pause = 15 if len(steps) > len(names) else 0  # milliseconds, kept by the X server itself
    for name in steps:
        codes = [x.XKeysymToKeycode(display, x.XStringToKeysym(NAMES.get(k, k).encode())) for k in name.split("+")]
        if not all(codes):
            raise SystemExit("no such key: " + name)
        for code in codes:
            test.XTestFakeKeyEvent(display, code, 1, pause)
        for code in reversed(codes):
            test.XTestFakeKeyEvent(display, code, 0, 0)
    x.XCloseDisplay(display)  # sends what is waiting


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
# END press_keys.py
