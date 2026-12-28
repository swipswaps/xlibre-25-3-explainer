#!/usr/bin/env python3
"""List and arrange the program windows on one display.

  DISPLAY=:90 XAUTHORITY=FILE windows.py list               one JSON list, the front window first
  DISPLAY=:90 XAUTHORITY=FILE windows.py hosts              the same, with the computer that each window runs on
  DISPLAY=:90 XAUTHORITY=FILE windows.py watch [END]        the same, and again after every change; only titles with this END
  DISPLAY=:90 XAUTHORITY=FILE windows.py ACTION ID...       ACTION: front, back, hide, zoom, close

Every action is a request to the window manager, as a taskbar makes it, so programs notice nothing unusual.
It is a process of its own, because Xlib ends the whole process when a display goes away.
Ref: https://specifications.freedesktop.org/wm-spec/latest/
Ref: https://www.x.org/releases/current/doc/libX11/libX11/libX11.html
"""
import ctypes
import json
import signal
import socket
import sys
import time

import close_windows as cw

PROPERTY_CHANGE = 1 << 22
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
        x.XSelectInput.argtypes, x.XNextEvent.argtypes, x.XPending.argtypes = [ptr, num, ctypes.c_long], [ptr, ptr], [ptr]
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
        parts = {self.atom("_NET_WM_WINDOW_TYPE_" + n) for n in ("DOCK", "DESKTOP")}  # a panel and the background are no windows to manage
        rows = []
        for w in reversed(self.prop(self.root, "_NET_CLIENT_LIST_STACKING")):
            if parts & set(self.prop(w, "_NET_WM_WINDOW_TYPE") or ()):
                continue
            state = self.prop(w, "_NET_WM_STATE")
            title = self.prop(w, "_NET_WM_NAME") or self.prop(w, "WM_NAME") or b""
            # Its process, unless it runs on another computer: there the number would mean something else.
            near = (self.prop(w, "WM_CLIENT_MACHINE") or b"").decode(errors="replace") in ("", "localhost", socket.gethostname())
            rows.append({"id": hex(w), "pid": (self.prop(w, "_NET_WM_PID") or [0])[0] if near else 0, "title": title.decode(errors="replace")[:200] or "no title", "active": w == active,
                         "hidden": hidden in state, "zoomed": tall in state and wide in state})
        return rows

    def hosts(self):
        """The same windows, and the name of the computer that each one says it runs on."""
        return [{**row, "host": (self.prop(int(row["id"], 16), "WM_CLIENT_MACHINE") or b"").decode(errors="replace")} for row in self.list()]

    def watch(self, end):
        """The X server announces each change of a window list, title or state, so this sleeps in between."""
        ctypes.CDLL(None).prctl(1, signal.SIGTERM)  # end with the helper. Ref: man 2 PR_SET_PDEATHSIG
        self.x.XSelectInput(self.d, self.root, PROPERTY_CHANGE)
        event, known, last = (ctypes.c_long * 24)(), set(), None
        while True:
            now = self.list()
            new = {int(r["id"], 16) for r in now} - known
            if new:
                for w in new:
                    self.x.XSelectInput(self.d, w, PROPERTY_CHANGE)
                known |= new
                continue  # a title may have changed before we listened
            now = [r for r in now if r["title"].endswith(end)]
            if now != last:
                print(json.dumps(now), flush=True)
                last = now
            self.x.XNextEvent(self.d, event)
            time.sleep(0.05)  # one action causes several events
            while self.x.XPending(self.d):
                self.x.XNextEvent(self.d, event)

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
    elif sys.argv[1:] == ["hosts"]:
        print(json.dumps(Desk().hosts()))
    elif sys.argv[1:2] == ["watch"] and len(sys.argv) < 4:
        Desk().watch("".join(sys.argv[2:]))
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
