#!/usr/bin/env python3
"""Ask windows to close, like the X in their title bar, so that programs can save and clean up first.

  DISPLAY=:90 XAUTHORITY=FILE close_windows.py ID...

Cutting a program's connection instead (xkill) gives it no chance to do so. Uses libX11, which every
graphical program needs; no packages.
Ref: https://specifications.freedesktop.org/wm-spec/latest/ (_NET_CLOSE_WINDOW)
Ref: https://www.x.org/releases/current/doc/libX11/libX11/libX11.html (XSendEvent)
"""
import ctypes
import ctypes.util
import sys

CLIENT_MESSAGE, REDIRECT_AND_NOTIFY = 33, (1 << 20) | (1 << 19)


class ClientMessage(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong),
                ("format", ctypes.c_int), ("data", ctypes.c_long * 5)]


class Event(ctypes.Union):
    _fields_ = [("client", ClientMessage), ("pad", ctypes.c_long * 24)]


def main(ids):
    x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XDefaultRootWindow.restype = x.XInternAtom.restype = ctypes.c_ulong
    x.XDefaultRootWindow.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
    display = x.XOpenDisplay(None)
    if not display:
        raise SystemExit("cannot open this display")
    root, close = x.XDefaultRootWindow(display), x.XInternAtom(display, b"_NET_CLOSE_WINDOW", 0)
    for window in ids:
        event = Event()
        event.client.type, event.client.window, event.client.message_type = CLIENT_MESSAGE, int(window, 16), close
        event.client.format = 32
        event.client.data[1] = 2  # asked by a tool that acts for the user
        x.XSendEvent(display, root, 0, REDIRECT_AND_NOTIFY, ctypes.byref(event))
    x.XCloseDisplay(display)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
# END close_windows.py
