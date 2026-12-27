#!/usr/bin/env python3
"""List and arrange the program windows on one display.

  DISPLAY=:90 XAUTHORITY=FILE windows.py list               one JSON list, the front window first
  DISPLAY=:90 XAUTHORITY=FILE windows.py ACTION ID...       ACTION: front, back, hide, zoom, close

Every action is a request to the window manager, as a taskbar makes it, so programs notice nothing unusual.
It runs once and ends: Xlib ends the whole process when a display goes away, so the helper must not do this itself.
Ref: https://specifications.freedesktop.org/wm-spec/latest/
Ref: https://www.x.org/releases/current/doc/libX11/libX11/libX11.html
"""
import ctypes
import json
import sys

import close_windows as cw

BELOW, TOGGLE, TOOL = 1, 2, 2  # stacking mode, _NET_WM_STATE_TOGGLE, "asked by a tool that acts for the user"


class Desk:
    def __init__(self):
        x = self.x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        ptr, num = ctypes.c_void_p, ctypes.c_ulong
        x.XOpenDisplay.restype = ptr
        x.XDefaultRootWindow.restype = x.XInternAtom.restype = num
        x.XDefaultRootWindow.argtypes = x.XCloseDisplay.argtypes = x.XFree.argtypes = [ptr]
        x.XInternAtom.argtypes = [ptr, ctypes.c_char_p, ctypes.c_int]
        x.XSendEvent.argtypes = [ptr, num, ctypes.c_int, ctypes.c_long, ptr]
        x.XIconifyWindow.argtypes = [ptr, num, ctypes.c_int]
        x.XLowerWindow.argtypes = [ptr, num]
        x.XGetWindowProperty.argtypes = [ptr, num, num, ctypes.c_long, ctypes.c_long, ctypes.c_int, num] + [ptr] * 5
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise SystemExit("cannot open this display")
        self.quiet = ctypes.CFUNCTYPE(ctypes.c_int, ptr, ptr)(lambda *_: 0)  # a window may close while we ask
        x.XSetErrorHandler(self.quiet)
        self.root = x.XDefaultRootWindow(self.d)

    def atom(self, name):
        return self.x.XInternAtom(self.d, name.encode(), 0)

    def prop(self, window, name):
        """Numbers for 32-bit properties, bytes for text, nothing when it is not set."""
        kind, form = ctypes.c_ulong(), ctypes.c_int()
        count, rest, data = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
        self.x.XGetWindowProperty(self.d, window, self.atom(name), 0, 4096, 0, 0, *(ctypes.byref(v) for v in (kind, form, count, rest, data)))
        if not data.value:
            return []
        if form.value == 32:
            out = list(ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[:count.value])
        else:
            out = ctypes.string_at(data, count.value)
        self.x.XFree(data)
        return out

    def list(self):
        active = (self.prop(self.root, "_NET_ACTIVE_WINDOW") or [0])[0]
        hidden, tall, wide = (self.atom("_NET_WM_STATE_" + n) for n in ("HIDDEN", "MAXIMIZED_VERT", "MAXIMIZED_HORZ"))
        rows = []
        for w in reversed(self.prop(self.root, "_NET_CLIENT_LIST_STACKING")):
            state = self.prop(w, "_NET_WM_STATE")
            title = self.prop(w, "_NET_WM_NAME") or self.prop(w, "WM_NAME") or b""
            rows.append({"id": hex(w), "title": title.decode(errors="replace")[:200] or "no title", "active": w == active,
                         "hidden": hidden in state, "zoomed": tall in state and wide in state})
        return rows

    def ask(self, window, message, *data):
        event = cw.Event()
        event.client.type, event.client.window, event.client.format = cw.CLIENT_MESSAGE, window, 32
        event.client.message_type = self.atom(message)
        for i, value in enumerate(data):
            event.client.data[i] = value
        self.x.XSendEvent(self.d, self.root, 0, cw.REDIRECT_AND_NOTIFY, ctypes.byref(event))

    def front(self, w):
        self.ask(w, "_NET_ACTIVE_WINDOW", TOOL, 0, 0)

    def back(self, w):
        if self.atom("_NET_RESTACK_WINDOW") in self.prop(self.root, "_NET_SUPPORTED"):
            self.ask(w, "_NET_RESTACK_WINDOW", TOOL, 0, BELOW)
        else:
            self.x.XLowerWindow(self.d, w)

    def hide(self, w):
        self.x.XIconifyWindow(self.d, w, 0)

    def zoom(self, w):
        self.ask(w, "_NET_WM_STATE", TOGGLE, self.atom("_NET_WM_STATE_MAXIMIZED_VERT"), self.atom("_NET_WM_STATE_MAXIMIZED_HORZ"), TOOL)

    def close(self, w):
        self.ask(w, "_NET_CLOSE_WINDOW", 0, TOOL)


ACTIONS = ("front", "back", "hide", "zoom", "close")

if __name__ == "__main__":
    if sys.argv[1:] == ["list"]:
        print(json.dumps(Desk().list()))
    elif len(sys.argv) > 2 and sys.argv[1] in ACTIONS:
        desk = Desk()
        known = {row["id"] for row in desk.list()}
        for window in sys.argv[2:]:
            if window not in known:
                raise SystemExit("no such window: " + window)
            getattr(desk, sys.argv[1])(int(window, 16))
        desk.x.XCloseDisplay(desk.d)  # sends what is waiting
    else:
        raise SystemExit(__doc__)
# END windows.py
