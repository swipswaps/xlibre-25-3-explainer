#!/usr/bin/env python3
"""Probe the host's DRM cards and X server; write data/host_probe.json for the backend.

Read-only: it opens /dev/dri nodes, asks the kernel and the X server what they support, changes nothing.
Ref: the tests in glamor_egl_syncobj_supported(), glamor/glamor_egl.c, tag
     xlibre-xserver-25.3.0: "An invalid handle gives ENOENT only if eventfd is supported."
Ref: ioctl numbers and struct layouts: include/uapi/drm/drm.h (Linux UAPI header).
"""
import ctypes
import ctypes.util
import configparser
import datetime
import errno
import fcntl
import getpass
import json
import os
import pathlib
import shlex
import shutil
import socket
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


REPO = pathlib.Path(__file__).resolve().parent.parent
# Small programs with one window come first: they are the easiest to try.
# The groups of the page, named as desktops name them in their menus. A program can be in several.
# Ref: https://specifications.freedesktop.org/menu/latest/category-registry.html
GROUPS = {"TextEditor": "Text editors", "TerminalEmulator": "Terminals", "Office": "Office", "Graphics": "Graphics", "AudioVideo": "Multimedia",
          "Network": "Internet", "Development": "Programming", "Science": "Science", "Education": "Learning", "Game": "Games", "System": "System", "Utility": "Accessories"}
KINDS = ("TextEditor", "Calculator", "Viewer", "FileManager", "Graphics", "TerminalEmulator", "WebBrowser")


# These call themselves settings, but they are programs of their own and work in any window.
DESKTOP = "part of your own desktop"
STANDALONE = ("pavucontrol", "firewall-config", "dnfdragora", "system-config-language", "xfce4-about")


def groups(kinds):
    """"Accessories" and "System" hold what fits nowhere else, so they do not repeat an editor or a terminal."""
    found = [name for key, name in GROUPS.items() if key in kinds]
    return [g for g in found if g not in ("Accessories", "System") or not {"Text editors", "Terminals"} & set(found)] or ["Other"]


def programs(files=False, left_out=None, settings=None):
    """Graphical programs in this computer's menus.

    Ref: https://specifications.freedesktop.org/desktop-entry-spec/latest/
    """
    found = {}
    dirs = [pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")]
    dirs += [pathlib.Path(d) for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    for path in (p for d in dirs for p in sorted((d / "applications").glob("*.desktop"))):
        if path.name.startswith("xlab-"):  # made by scripts/menu_entry.py
            continue
        ini = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            ini.read_string(path.read_text(errors="replace"))
            entry = ini["Desktop Entry"]
            words = [w for w in shlex.split(entry.get("Exec", "")) if not w.startswith("%")]
            why = why_not(entry, words)
        except (OSError, KeyError, ValueError, configparser.Error):
            continue
        if why:
            if left_out is not None and why != "hidden":  # hidden entries are not in your menus either
                left_out.append((why, entry.get("Name", path.stem), shlex.join(words)))
            if settings is not None and why == DESKTOP and "Settings" in entry.get("Categories", "") and shutil.which(words[0]) \
                    and all(path.name != pathlib.Path(s["file"]).name for s in settings):
                settings.append({"name": entry.get("Name", path.stem), "command": shlex.join(words), "file": str(path)})
            continue
        if path.name in found:
            continue
        # Large programs start slowly and often hand over to an open copy, so they are not the first choice.
        kinds = entry.get("Categories", "").split(";")
        rank = next((i for i, k in enumerate(KINDS) if k in kinds), len(KINDS))
        if {"Development", "IDE", "Office", "3DGraphics"} & set(kinds):
            rank += 10
        if entry.get("Terminal", "false").lower() == "true":  # xlab.sh puts a terminal around these
            rank += 15
        if "System" in kinds and rank > 3:
            rank += 20
        command = [os.path.basename(words[0]) if shutil.which(os.path.basename(words[0])) else words[0]] + words[1:]
        found[path.name] = (rank, entry.get("Name", words[0]), shlex.join(command), str(path), entry.get("Terminal", "false").lower() == "true", groups(kinds))
    first = {}  # two entries may start the same program
    for _, name, command, path, terminal, kinds in sorted(found.values()):
        first.setdefault(command, {"name": name, "command": command, "kinds": kinds, **({"file": path, "terminal": terminal} if files else {})})
    return list(first.values())


def why_not(entry, words):
    """Why a menu entry is not in the list, or an empty text."""
    if any(entry.get(k, "false").lower() == "true" for k in ("NoDisplay", "Hidden")) or entry.get("Type") != "Application" or not words:
        return "hidden"
    # Settings, log-out and panel entries act on your own desktop. They mean nothing in another window.
    if (entry.get("OnlyShowIn") or "Settings" in entry.get("Categories", "")) and os.path.basename(words[0]) not in STANDALONE:
        return DESKTOP
    if words[0] in ("env", "flatpak", "sh", "bash"):
        return f"started through {words[0]}, which xlab.sh has not been tested with"
    if not shutil.which(words[0]):
        return "not installed"
    return ""


def label(command):
    """The name that xlab.sh test gives a result: libreoffice --draw is not libreoffice."""
    words = command.split()
    return " ".join([os.path.basename(words[0])] + [w for w in words[1:2] if w.startswith("--")])


def program_for(file):
    """The command that your desktop uses for this file. Ref: https://linux.die.net/man/1/xdg-mime"""
    def ask(*words):
        if not shutil.which(words[0]):
            return ""
        return subprocess.run(words, stdout=subprocess.PIPE, text=True).stdout.strip()
    kind = ask("gio", "info", "-a", "standard::content-type", file).partition("standard::content-type:")[2].strip()
    kind = kind or ask("xdg-mime", "query", "filetype", file)
    entry = ask("xdg-mime", "query", "default", kind) if kind else ""
    for p in programs(files=True):
        if pathlib.Path(p["file"]).name == entry:
            return p["command"]
    print(f"no program in your menus opens this kind of file ({kind or 'unknown'}). Name one: xlab.sh run open PROGRAM FILE")
    raise SystemExit(1)


def in_use(number):
    with socket.socket(socket.AF_UNIX) as s:
        try:
            s.connect(f"/tmp/.X11-unix/X{number}")
        except OSError:
            return False
    return True


def probe_xlab():
    """What scripts/xlab.sh has open, so the page can show it and tick its tasks."""
    base = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or pathlib.Path.home() / ".cache") / "xlab"
    windows = [{"name": p.stem, "display": read(p), "title": read(p.with_suffix(".title")),
                "program": read(p.with_suffix(".program"))}
               for p in sorted(base.glob("*.display")) if in_use(read(p))]
    log = [line.split("\t", 2) for line in read(base / "xlab.log").splitlines()[-30:]]
    try:
        tests = json.loads((REPO / "data/program_tests.json").read_text())
    except (OSError, ValueError):  # no test has been run yet
        tests = []
    data = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")
    menu = [line[5:] for p in sorted((data / "applications").glob("xlab-*.desktop")) for line in read(p).splitlines() if line.startswith("Name=")]
    return {"windows": windows, "menu": menu, "tests": tests, "log": [e for e in log if len(e) == 3], "used": [k for k in ("window", "terminal") if (base / f"used-{k}").exists()]}


def address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:  # picks a route; sends nothing
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return os.uname().nodename


def save(target, result):
    """Replace the file in one step, so the backend never reads half of it."""
    body = json.dumps(result, indent=2) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{target.name}.{os.getpid()}")
    part.write_text(body)
    if part.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(part))
    os.replace(part, target)
    return body


def main():
    if sys.argv[1:2] == ["--for"]:
        print("\n".join(shlex.split(program_for(sys.argv[2]))))  # one word per line
        return
    if sys.argv[1:] == ["--left-out"]:
        left = []
        programs(left_out=left)
        for why in sorted({w for w, _, _ in left}):
            print(f"Not in the list, {why}:")
            print("\n".join(f"  {name}: {command}" for w, name, command in sorted(set(left)) if w == why))
        return
    if sys.argv[1:] in (["--programs"], ["--untested"]):
        tested = {t["program"] for t in probe_xlab()["tests"]} if sys.argv[1] == "--untested" else ()
        for p in programs():
            if label(p["command"]) in tested:
                continue
            print(p["command"], p["name"], sep="\t")
        return
    if sys.argv[1:2] == ["--xlab"]:  # only refresh what xlab.sh has open; the rest has not changed
        target = pathlib.Path(sys.argv[2])
        try:
            save(target, {**json.loads(target.read_text()), "xlab": probe_xlab()})
            return
        except (OSError, ValueError) as exc:
            print("no earlier probe, so checking everything:", exc, file=sys.stderr)
        del sys.argv[1]
    target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data/host_probe.json")
    cards = [c for c in sorted(pathlib.Path("/sys/class/drm").glob("card*")) if c.name[4:].isdigit()]
    result = {"probed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "kernel": os.uname().release, "cards": [probe_card(c) for c in cards], "x": probe_x(),
              "programs": programs(), "xlab": probe_xlab(), "repo": str(REPO), "page": f"http://127.0.0.1:{port}/" if (port := read(REPO / "data/page.port")) else "", "login": f"{getpass.getuser()}@{address()}"}
    # Over ssh there is no DISPLAY. Keep what is known about the desktop instead of erasing it.
    if not result["x"]["display"] and target.exists():
        try:
            result["x"] = json.loads(target.read_text())["x"]
        except (ValueError, KeyError) as exc:
            print("previous probe not usable:", exc, file=sys.stderr)
    print(save(target, result), end="")


if __name__ == "__main__":
    main()
