#!/usr/bin/env python3
"""Press and release keys on a display, one after another, as the keyboard would.

  DISPLAY=:90 XAUTHORITY=FILE press_keys.py F10 Shift+Tab Escape

The key events come from the X server itself (XTEST), so a program cannot tell them from typing.
Only for the windows of xlab.sh: use the display of the window, never your desktop's.
Ref: https://www.x.org/releases/current/doc/libXtst/xtestlib.html
"""
import ctypes
import ctypes.util
import sys

NAMES = {"Shift": "Shift_L"}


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
    for name in names:
        codes = [x.XKeysymToKeycode(display, x.XStringToKeysym(NAMES.get(k, k).encode())) for k in name.split("+")]
        if not all(codes):
            raise SystemExit("no such key: " + name)
        for code in codes:
            test.XTestFakeKeyEvent(display, code, 1, 0)
        for code in reversed(codes):
            test.XTestFakeKeyEvent(display, code, 0, 0)
    x.XCloseDisplay(display)  # sends what is waiting


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
# END press_keys.py
