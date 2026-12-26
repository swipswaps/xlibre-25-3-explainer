#!/usr/bin/env python3
"""Probe the host's DRM cards and X server; write data/host_probe.json for the backend.

Read-only: it opens /dev/dri nodes, asks the kernel and the X server what they support, changes nothing.
Ref: the tests in glamor_egl_syncobj_supported(), glamor/glamor_egl.c, tag
     xlibre-xserver-25.3.0: "An invalid handle gives ENOENT only if eventfd is supported."
Ref: ioctl numbers and struct layouts: include/uapi/drm/drm.h (Linux UAPI header).
"""
import ctypes
import ctypes.util
import datetime
import errno
import fcntl
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys

GET_CAP = 0xC010640C          # DRM_IOWR(0x0c, struct drm_get_cap), 16 bytes
SYNCOBJ_EVENTFD = 0xC01864CF  # DRM_IOWR(0xCF, struct drm_syncobj_eventfd), 24 bytes
CAP_DUMB, CAP_TIMELINE = 0x1, 0x14


def capability(fd, cap):
    try:
        return struct.unpack("QQ", fcntl.ioctl(fd, GET_CAP, struct.pack("QQ", cap, 0)))[1] != 0
    except OSError:
        return False


def eventfd_supported(fd):
    try:
        fcntl.ioctl(fd, SYNCOBJ_EVENTFD, struct.pack("IIQiI", 0, 0, 0, -1, 0))
    except OSError as exc:
        return exc.errno == errno.ENOENT
    return False


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def probe_card(card):
    node = "/dev/dri/" + card.name
    driver = card / "device" / "driver"
    info = {"node": node, "driver": driver.resolve().name if driver.exists() else "unknown",
            "pci": f"{read(card / 'device/vendor')}:{read(card / 'device/device')}",
            "outputs": [], "opened": False}
    for out in sorted(card.parent.glob(card.name + "-*")):
        if read(out / "status") == "connected":
            modes = read(out / "modes").splitlines()
            info["outputs"].append({"name": out.name.split("-", 1)[1], "mode": modes[0] if modes else ""})
    try:
        fd = os.open(node, os.O_RDWR | os.O_CLOEXEC)
    except OSError as exc:
        info["error"] = exc.strerror
        return info
    try:
        info.update(opened=True, dumb=capability(fd, CAP_DUMB),
                    timeline=capability(fd, CAP_TIMELINE), eventfd=eventfd_supported(fd))
    finally:
        os.close(fd)
    return info


def command_lines(argv):
    if not shutil.which(argv[0]):
        return []
    lines = []
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
        for line in proc.stdout:
            lines.append(line.strip())
    return lines


class Cookie(ctypes.Structure):
    _fields_ = [("sequence", ctypes.c_uint)]


class ScreenIterator(ctypes.Structure):  # its data points at xcb_screen_t, which starts with the root window id
    _fields_ = [("data", ctypes.POINTER(ctypes.c_uint32)), ("rem", ctypes.c_int), ("index", ctypes.c_int)]


def probe_present():
    """Ask the running X server whether it offers explicit sync to programs.

    Ref: PresentCapabilitySyncobj = 16, X11/extensions/presenttokens.h (xorgproto 2024.1).
    Ref: replies are 32 bytes, X11/extensions/presentproto.h: version at 8 and 12, capabilities at 8.
    """
    names = [ctypes.util.find_library("xcb") or "libxcb.so.1",
             ctypes.util.find_library("xcb-present") or "libxcb-present.so.0"]
    try:
        xcb, present = (ctypes.CDLL(n) for n in names)
    except OSError as exc:
        print("explicit sync not checked:", exc, file=sys.stderr)
        return None
    xcb.xcb_connect.restype = xcb.xcb_get_setup.restype = ctypes.c_void_p
    for name in ("xcb_get_setup", "xcb_disconnect", "xcb_connection_has_error", "xcb_setup_roots_iterator"):
        getattr(xcb, name).argtypes = [ctypes.c_void_p]
    xcb.xcb_setup_roots_iterator.restype = ScreenIterator

    def ask(name, *args):
        send, reply = getattr(present, name), getattr(present, name + "_reply")
        send.argtypes, send.restype = [ctypes.c_void_p] + [ctypes.c_uint32] * len(args), Cookie
        reply.argtypes, reply.restype = [ctypes.c_void_p, Cookie, ctypes.c_void_p], ctypes.c_void_p
        answer = reply(conn, send(conn, *args), None)
        return struct.unpack("8xII16x", ctypes.string_at(answer, 32)) if answer else None

    conn = xcb.xcb_connect(None, None)
    try:
        if xcb.xcb_connection_has_error(conn):
            return None
        version = ask("xcb_present_query_version", 1, 4)
        root = xcb.xcb_setup_roots_iterator(xcb.xcb_get_setup(conn)).data[0]
        caps = ask("xcb_present_query_capabilities", root) if version else None
    finally:
        xcb.xcb_disconnect(conn)
    return {"version": "%d.%d" % version, "capabilities": caps[0], "syncobj": bool(caps[0] & 16)} if caps else None


def probe_x():
    info = {"display": os.environ.get("DISPLAY", ""), "session": os.environ.get("XDG_SESSION_TYPE", ""),
            "vendor": "", "release": "", "extensions": []}
    if info["display"]:
        for line in command_lines(["xdpyinfo"]):
            if line.startswith("vendor string:"):
                info["vendor"] = line.split(":", 1)[1].strip()
            elif line.startswith(("X.Org version:", "XLibre version:", "vendor release number:")):
                info["release"] = info["release"] or line.split(":", 1)[1].strip()
            elif line in ("Present", "DRI3", "X-NAMESPACE"):
                info["extensions"].append(line)
    info["present"] = probe_present() if info["vendor"] else None
    info["binaries"] = {n: shutil.which(n) or "" for n in ("Xorg", "Xvfb", "Xsixel", "Xmodesetting")}
    return info


def main():
    target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data/host_probe.json")
    cards = [c for c in sorted(pathlib.Path("/sys/class/drm").glob("card*")) if c.name[4:].isdigit()]
    result = {"probed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "kernel": os.uname().release, "cards": [probe_card(c) for c in cards], "x": probe_x()}
    body = json.dumps(result, indent=2) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body)
    if target.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(target))
    print(body, end="")


if __name__ == "__main__":
    main()
