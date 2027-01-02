"""Which films can the graphics card of this computer unpack, and what keeps it from doing that?

A browser that unpacks a film with the processor uses most of what a small computer has. On 31 Dec 2026 Firefox used 178 % of one processor on Darkhouse
that way, and everything there stuttered. The card may be able to do it, but two have to agree: what the card can, which the kernel knows for AMD, and what
its driver can, which libva knows. Fedora leaves H.264 and HEVC out of the driver.
Ref: https://fedoraproject.org/wiki/Hardware_Video_Acceleration
Ref: https://github.com/torvalds/linux/blob/master/include/uapi/drm/amdgpu_drm.h (AMDGPU_INFO_VIDEO_CAPS)
Ref: https://github.com/intel/libva/blob/master/va/va.h (vaQueryConfigProfiles)
Nothing is changed by that, and everybody may ask a card this. The one thing that changes something is switch(): it tells Firefox to ask for films in H.264.
"""
import contextlib
import ctypes
import fcntl
import glob
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import time

KINDS = ("H.264", "HEVC", "VP8", "VP9", "AV1")
CHIP = {3: "H.264", 4: "HEVC", 6: "VP9", 7: "AV1"}  # the kernel's numbers. It has none for VP8
DRIVER = {**dict.fromkeys((5, 6, 7, 13), "H.264"), **dict.fromkeys((12, 17, 18), "HEVC"), 14: "VP8", **dict.fromkeys((19, 21), "VP9"), 32: "AV1"}  # libva's
WANTED = ("mesa-va-drivers-freeworld", "libavcodec-freeworld")
FUSION = "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"  # Ref: https://rpmfusion.org/Configuration
LATE = "no answer within 25 s"
# The extension enhanced-h264ify is not enough: it loads its own script only after the page has begun, so the page may have asked before, and it leaves navigator.mediaCapabilities
# as it is. In a test on 1 Jan 2027 VP9 was still on in 3 of 3 pages when they asked. Firefox's own setting is there from the start. It counts only where a card can unpack H.264.
# Ref: https://github.com/alextrv/enhanced-h264ify/blob/master/src/content_script.js
# Ref: https://github.com/mozilla-firefox/firefox/blob/main/dom/media/mediasource/MediaSource.cpp (IsVP9Forced)
SETTINGS = ("media.mediasource.vp9.enabled", "media.av1.enabled")
MARK = "// written by: xlab.sh node film"
# Asked in a program of its own, since a driver that crashes would take this one with it.
ASK = r"""
import ctypes, json, os, sys
va, drm = ctypes.CDLL("libva.so.2"), ctypes.CDLL("libva-drm.so.2")
ptr, num, ref = ctypes.c_void_p, ctypes.c_int, ctypes.byref
drm.vaGetDisplayDRM.restype, drm.vaGetDisplayDRM.argtypes = ptr, [num]
va.vaErrorStr.restype = va.vaQueryVendorString.restype = ctypes.c_char_p
d, a, b = ptr(drm.vaGetDisplayDRM(os.open(sys.argv[1], os.O_RDWR | os.O_CLOEXEC))), num(), num()
code = va.vaInitialize(d, ref(a), ref(b))
if code:
    sys.exit("libva says: " + va.vaErrorStr(code).decode())
kinds, n, can = (num * va.vaMaxNumProfiles(d))(), num(), []
va.vaQueryConfigProfiles(d, kinds, ref(n))
for kind in kinds[:n.value]:
    ways, m = (num * max(1, va.vaMaxNumEntrypoints(d)))(), num()
    va.vaQueryConfigEntrypoints(d, kind, ways, ref(m))
    if 1 in ways[:m.value]:  # VAEntrypointVLD: it unpacks this kind completely
        can.append(kind)
print(json.dumps([can, (va.vaQueryVendorString(d) or b"").decode()]))
va.vaTerminate(d)
"""


def words_of(path):
    with contextlib.suppress(OSError), open(path, encoding="utf-8", errors="replace") as f:
        return f.read(4096).strip()
    return ""


def caps(answer):
    """struct drm_amdgpu_info_video_caps: for each of 8 kinds six numbers, the first says whether it can, the second how wide the picture may be."""
    return {name: struct.unpack_from("=2I", answer, 24 * n)[1] for n, name in CHIP.items() if struct.unpack_from("=I", answer, 24 * n)[0]}


def chip(path):
    """What the card itself can unpack: {kind: greatest width}. None if the driver in the kernel has no such question."""
    room = ctypes.create_string_buffer(8 * 24)
    ask = struct.pack("=QIII12x", ctypes.addressof(room), len(room), 0x21, 0)  # AMDGPU_INFO_VIDEO_CAPS, and 0: unpacking
    try:
        card = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        fcntl.ioctl(card, 1 << 30 | len(ask) << 16 | ord("d") << 8 | 0x45, ask)  # DRM_IOCTL_AMDGPU_INFO
        return caps(room.raw)
    except OSError:
        return None
    finally:
        os.close(card)


def driver(path, program=ASK, wait=25):
    """What its driver can unpack: ([kinds], its name, why not)."""
    try:
        done = subprocess.run([sys.executable, "-I", "-c", program, path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, timeout=wait, check=False)
        if done.returncode == 0:
            # libva may write lines of its own, before this one or after it: so on lighthouse, 1 Jan 2027
            can, name = json.loads(next(line for line in done.stdout.decode("utf-8", "replace").splitlines() if line.startswith("[[")))
            return [k for k in KINDS if k in {DRIVER.get(n) for n in can}], name, ""
        said = done.stderr.decode("utf-8", "replace").strip().splitlines()
        return [], "", said[-1][:200] if said else f"asking the driver ended with code {done.returncode}"
    except subprocess.TimeoutExpired:
        return [], "", LATE
    except (OSError, subprocess.SubprocessError, ValueError, StopIteration) as exc:
        return [], "", str(exc)[:200] or "its answer could not be read"


def installed():
    """Which of the packages that matter are there. Nothing where there is no rpm."""
    try:
        said = subprocess.run(["rpm", "-q", "--qf", "%{NAME}\\n", *WANTED, "rpmfusion-free-release"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, check=False).stdout.decode()
    except (OSError, subprocess.SubprocessError):
        return None
    return [p for p in (*WANTED, "rpmfusion-free-release") if p in said.splitlines()]


def look(folder="/sys/class/drm"):
    cards = []
    for place in sorted(glob.glob(f"{folder}/renderD*")):
        path = "/dev/dri/" + os.path.basename(place)
        can, name, why = driver(path)
        cards.append({"id": f"{words_of(place + '/device/vendor')[2:]}:{words_of(place + '/device/device')[2:]}", "in": os.path.basename(os.path.realpath(place + "/device/driver")), "chip": chip(path), "driver": can, "name": name, "why": why})
    return {"cards": cards, "packages": installed(), "firefox": firefox()}


def foxes():
    """{the number of each Firefox of yours: its helpers and itself}. The helpers have a Firefox as parent."""
    mine, parent = set(), {}
    for p in map(int, filter(str.isdigit, os.listdir("/proc"))):
        with contextlib.suppress(OSError, IndexError, ValueError):
            if os.stat(f"/proc/{p}").st_uid == os.getuid():
                parent[p] = int(words_of(f"/proc/{p}/stat").rsplit(")", 1)[1].split()[1])
                if os.path.basename(os.readlink(f"/proc/{p}/exe").removesuffix(" (deleted)")) in ("firefox", "firefox-bin"):
                    mine.add(p)
    out = {p: {p} for p in mine if parent[p] not in mine}
    for p in parent:
        up = p
        while up in parent and up not in out:
            up = parent[up]
        if up in out:
            out[up].add(p)
    return out


def profile(running, home=None):
    """The folder with the settings of Firefox: of the one that runs, else the one that was used last."""
    for p in running:
        with contextlib.suppress(OSError):
            for handle in os.listdir(f"/proc/{p}/fd"):
                with contextlib.suppress(OSError):
                    if (where := os.readlink(f"/proc/{p}/fd/{handle}")).endswith("/.parentlock"):
                        return pathlib.Path(where).parent
    home = pathlib.Path(home or os.path.expanduser("~"))
    found = [f for base in (".mozilla/firefox", ".config/mozilla/firefox") for f in (home / base).glob("*/prefs.js")]
    return max(found, key=lambda f: f.stat().st_mtime).parent if found else None


def told_so(folder, file):
    """Is Firefox told to ask for H.264? By prefs.js the one that runs, by user.js the next one."""
    with contextlib.suppress(OSError):
        said = (folder / file).read_text(encoding="utf-8", errors="replace")
        return all(re.search(rf'^user_pref\("{re.escape(name)}", false\);', said, re.M) for name in SETTINGS)
    return False


def firefox(seconds=3.0):
    """What Firefox does with a film now: {"cpu": % of one processor, "card": % of the time}, and whether it asks for H.264. None: there is none."""
    import stalls
    running = foxes()
    folder = profile(running)
    if not folder:
        return None
    pids = set().union(*running.values())

    def work():
        total = 0
        for p in pids:
            with contextlib.suppress(IndexError, ValueError):
                total += sum(map(int, words_of(f"/proc/{p}/stat").rsplit(")", 1)[1].split()[11:13]))
        return total / os.sysconf("SC_CLK_TCK")
    a, begun = work(), time.monotonic()
    card = stalls.engines(pids, seconds) if pids else {}
    return {"runs": bool(pids), "cpu": round(100 * (work() - a) / (time.monotonic() - begun)), "card": card.get("dec", 0) + card.get("video", 0), "tells": bool(card), "asks": told_so(folder, "prefs.js"), "next": told_so(folder, "user.js")}


def switch(on, folder=None, can=None):
    """Tells Firefox to ask for H.264, or takes that back. It reads user.js when it begins, so an open one goes on as it is, and nothing has to be closed here.
    Ref: https://support.mozilla.org/en-US/kb/profiles-where-firefox-stores-user-data"""
    folder = folder or profile(foxes())
    if not folder:
        raise SystemExit("no Firefox has been used there yet, so there are no settings to change")
    if on:
        can = can if can is not None else [driver("/dev/dri/" + os.path.basename(p)) for p in sorted(glob.glob("/sys/class/drm/renderD*"))]
        if not any("H.264" in kinds for kinds, *_ in can):
            raise SystemExit(f"nothing was changed: {'its driver gave ' + LATE if any(why == LATE for *_, why in can) else 'no graphics card there can unpack H.264, so this would not help'}")
    file = folder / "user.js"
    old = file.read_text(encoding="utf-8") if file.exists() else ""
    kept = "".join(line for line in old.splitlines(True) if MARK not in line and "// film_h264: " not in line)
    new = kept + ("\n" if kept and not kept.endswith("\n") else "") + "".join(f'user_pref("{name}", {"false" if on else "true"}); {MARK}\n' for name in SETTINGS)
    if new != old:
        if old:
            (folder / f"user.js.bak.{time.strftime('%Y%m%d%H%M%S')}").write_text(old, encoding="utf-8")
        part = folder / "user.js.new"
        part.write_text(new, encoding="utf-8")
        part.replace(file)
    if file.read_text(encoding="utf-8") != new:
        raise SystemExit("user.js does not read back as it was written")
    return "Firefox there asks for films in H.264" if on else "Firefox there asks for every kind of film again"


def listed(kinds):
    return " and ".join(", ".join(kinds).rsplit(", ", 1)) or "nothing"


def told(found, name):
    """What the card can, what is missing, and what to do about it, the easiest first. NAME: how this node is called in a command."""
    fox, here = found.get("firefox"), "here" if name == "this computer" else name
    if not found["cards"]:
        return [f"{name}: there is no graphics card with a driver of its own, so every film there is unpacked by the processor. Only smaller films help: 720p has 2.25 times as many dots as 480p"]
    out = []
    for card in found["cards"]:
        chip_, can = card["chip"], card["driver"]
        if card["why"] == LATE:
            out.append(f"{name}: the driver of the graphics card [{card['id']}] gave {LATE}, so what it can is not known. That is no fault of the card: that computer, or its disk, is too busy to answer. scripts/xlab.sh node why {here} says with what")
            continue
        knows = f" can unpack {listed([k + (f' up to {chip_[k]} dots wide' if chip_[k] < 3840 else '') for k in KINDS if k in chip_])}." if chip_ is not None else ":"
        out.append(f"{name}: the graphics card [{card['id']}] ({card['in']}){knows} Its driver{' (' + card['name'][:80] + ')' if card['name'] else ''} {'can unpack ' + listed(can) if can else 'cannot be used: ' + (card['why'] or 'it can unpack nothing')}")
        left = [k for k in KINDS if chip_ and k in chip_ and k not in can]
        have = found["packages"]
        if left and have is not None and not set(WANTED) <= set(have):
            need = [p for p in WANTED if p not in have]
            first = "" if "rpmfusion-free-release" in have else f"sudo dnf install {FUSION}   and then   "
            out.append(f"  1. The driver leaves out {listed(left)}. What puts that in, typed on {name}: {first}sudo dnf install {' '.join(need)}   After that, start the browser there again")
        elif left:
            out.append(f"  1. The card could unpack {listed(left)} as well, but its driver does not" + (", although the packages for that are installed. A restart of that computer loads them" if have is not None else ""))
        ready = [k for k in KINDS if k in can or k in left]
        cannot = [k for k in ("AV1", "VP9") if k not in ready]
        if cannot and "H.264" in ready:
            out.append(f"  {2 if left else 1}. This card cannot unpack {listed(cannot)}, which many web sites send first, and then the processor has to do it. " + ("Firefox there is told to ask for H.264 instead" + ("" if fox["asks"] else " from its next start on: close it and open it again") if fox and fox["next"] else f"Firefox can ask for H.264 instead: scripts/xlab.sh node film {here} h264   To take that back: scripts/xlab.sh node film {here} off"))
        elif ready and not left:
            out.append("  1. Card and driver are fine. Whether Firefox uses them: about:support there, the row HARDWARE_VIDEO_DECODING. A row below it says why not")
        if fox and fox["runs"] and fox["tells"] and "H.264" in can:
            out.append(f"  Right now Firefox there uses {fox['cpu']} % of one processor, and the card unpacks a film in {fox['card']} % of the time. " + ("So it is used" if fox["card"] else "If a film plays there, it came in a kind that the card cannot unpack" if fox["cpu"] >= 30 else "So no film seems to play"))
        if ready:
            out.append("  To see what a film on YouTube is: right-click on it, “Stats for nerds”, Codecs: av01 is AV1, vp09 is VP9, avc1 is H.264")
    return out


def main(way=""):
    print(json.dumps({"text": switch(way == "h264")} if way else look()))
# END films.py
