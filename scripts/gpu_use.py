#!/usr/bin/env python3
"""How much each process uses the graphics card, from what the kernel says about open cards in /proc/PID/fdinfo.

Adapted from gputaskman by Scott Hanselman, src/gputaskman/drm.py, commit 5bd6d4c463e0ed663ad4cedc5308a23f1144da83:
how fdinfo is read for each driver, the names of the engines, the highest count seen so far for each client, the time
limit for listing files, the name of a card from pci.ids, its clock and temperature, and the rule that a value which is
not known is never shown as 0. From growth.py there: when a program counts as growing. Shortened and changed here.
Ref: https://github.com/shanselman/gputaskman and https://docs.kernel.org/gpu/drm-usage-stats.html

  MIT License

  Copyright (c) 2026 Scott Hanselman

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files (the "Software"), to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in all
  copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
  SOFTWARE.
"""
import glob
import os
import re
import statistics
import time

UNITS = {"": 1, "b": 1, "kb": 1000, "kib": 1024, "mb": 1000**2, "mib": 1024**2, "gb": 1000**3, "gib": 1024**3}
# These only pass on the picture that the firmware set up at the start; the processor draws everything itself.
# (general knowledge -- not retrieved)
PLAIN = {"simple-framebuffer", "simpledrm", "efi-framebuffer", "vesa-framebuffer", "efidrm", "vesadrm"}
BUDGET = 0.05  # seconds for listing the open files of processes each time; the rest has its turn next time


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def number(path):
    try:
        return int(read(path) or "")
    except ValueError:
        return None


def size_of(value):
    """'2060 KiB' in bytes. What cannot be read is unknown, not 0."""
    parts = (value or "").split()
    unit = UNITS.get(parts[1].lower() if len(parts) > 1 else "") if parts else None
    try:
        return int(parts[0]) * unit if unit else None
    except ValueError:
        return None


def parse(text):
    """One file of fdinfo, or nothing when it is not a graphics card: driver, client, card, bytes, whether some of them
    are shared, engines as nanoseconds, or for xe as pairs of busy and total ticks."""
    fields = {k.strip(): v.strip() for k, sep, v in (line.partition(":") for line in text.splitlines()) if sep}
    driver = fields.get("drm-driver")
    if not driver:
        return None
    try:
        client = int(fields["drm-client-id"])
    except (KeyError, ValueError):
        client = None

    def total(*patterns):
        found = [size_of(v) for k, v in fields.items() if any(re.fullmatch(p, k) for p in patterns)]
        return None if not found or None in found else sum(found)
    held = total(r"drm-resident-.+")
    if held is None:  # the older names of amdgpu
        held = total(r"drm-memory-.+")
    engines, ticks = {}, {}
    try:
        for key, value in fields.items():
            if key.startswith("drm-engine-") and not key.startswith("drm-engine-capacity-"):
                engines[key[11:]] = int(value.split()[0])
            elif key.startswith("drm-cycles-"):
                ticks[key[11:]] = int(value.split()[0]), int(fields["drm-total-cycles-" + key[11:]].split()[0])
    except (KeyError, ValueError, IndexError):
        engines, ticks = {}, {}  # a torn or broken count: unknown
    # amdgpu names an engine only after its first use. i915 names all of them, or none on cards before generation 8.
    known = bool(engines) or driver == "amdgpu"
    return {"driver": driver, "client": client, "card": fields.get("drm-pdev", ""), "bytes": held, "shared": total(r"drm-shared-.+"),
            "engines": engines if known and not ticks else None, "ticks": ticks or None}


def engine(name):
    """One word for the same kind of work on different cards."""
    name = name.lower()
    for word, starts in {"3d": ("render", "rcs", "gfx"), "compute": ("compute", "ccs"), "copy": ("copy", "bcs", "dma"), "video": ("video", "vcs", "vecs", "enc", "dec", "jpeg", "vcn")}.items():
        if name.startswith(starts):
            return word
    return "other"


class Use:
    def __init__(self, proc="/proc", clock=time.monotonic_ns, timer=time.perf_counter):
        self.proc, self.clock, self.timer = proc, clock, timer
        self.files, self.before, self.turn = {}, {}, 0
        self.sockets = {}  # process: the sockets that it holds, found on the same way

    def open_cards(self, pid, start):
        """The files of this process that are a graphics card, or nothing if they are not yours to see."""
        found, sockets = [], set()
        try:
            for name in os.listdir(f"{self.proc}/{pid}/fd"):
                try:
                    goal = os.readlink(f"{self.proc}/{pid}/fd/{name}")
                    if goal.startswith("/dev/dri/"):
                        found.append(name)
                    elif goal.startswith("socket:["):
                        sockets.add(int(goal[8:-1]))
                except OSError:
                    continue  # closed since
        except OSError:
            self.sockets.pop(pid, None)
            return start, None
        self.sockets[pid] = sockets
        return start, found

    def owners(self):
        """Which process holds a socket. If several do, the one that began last: it got it from the others."""
        return {n: pid for pid, held in sorted(self.sockets.items()) for n in held}

    def sample(self, starts, group, quiet=()):
        """For each process that has a card open: load of each engine in %, bytes, and whether others may hold them too.
        STARTS says when each process began, so that a number that is used again is not mistaken; GROUP says to which program it belongs.
        QUIET are those that did nothing since the last time, so that they hold the same files; gputaskman reads all of them again."""
        end = self.timer() + BUDGET
        order = sorted((p for p in starts if p not in quiet or p not in self.files or self.files[p][0] != starts[p]), key=lambda p: (p in self.files and self.files[p][0] == starts[p], p <= self.turn, p))
        complete = True
        for n, pid in enumerate(order):
            if n and self.timer() > end and self.before:  # the first time everything is read
                complete = n > 0 and all(p in self.files and self.files[p][0] == starts[p] for p in order[n:])
                break
            self.files[pid], self.turn = self.open_cards(pid, starts[pid]), pid
        else:
            self.turn = 0
        self.files = {p: v for p, v in self.files.items() if starts.get(p) == v[0]}
        self.sockets = {p: v for p, v in self.sockets.items() if p in self.files}
        clients = {}
        for pid, (_, names) in self.files.items():
            for name in sorted(names or (), key=int):
                info = parse(read(f"{self.proc}/{pid}/fdinfo/{name}") or "")
                if info:
                    key = (info["card"], info["client"]) if info["client"] is not None else (info["card"], pid, name)
                    client = clients.setdefault(key, [set(), info, self.clock()])
                    client[0].add(pid)
                    # The same client through another file. If the first one was cut short, take what this one knows.
                    client[1].update({k: v for k, v in info.items() if client[1][k] is None})
        out, now = {}, {}
        for key, (holders, info, when) in clients.items():
            old, load = self.before.get(key), None
            if info["engines"] is not None:
                high = {k: max(v, old[0].get(k, 0) if old else 0) for k, v in info["engines"].items()}  # a count may step back for a moment
                now[key] = high, when
                if old and when > old[1]:
                    load = {k: min(100.0, 100 * (v - old[0].get(k, 0)) / (when - old[1])) for k, v in high.items()}
            elif info["ticks"]:
                now[key] = info["ticks"], when
                pairs = {k: (v, old[0][k]) for k, v in info["ticks"].items() if old and k in old[0] and v[1] > old[0][k][1]}
                load = {k: max(0.0, min(100.0, 100 * (v[0] - o[0]) / (v[1] - o[1]))) for k, (v, o) in pairs.items()} or None
            # One client that several processes hold counts once, if they are one program. Otherwise nobody can say whose it is.
            one = min(holders) if len({group.get(p, p) for p in holders}) == 1 else None
            for pid in [one] if one else holders:
                row = out.setdefault(pid, {"load": {}, "bytes": 0, "exact": True})
                if load is None or not one or info["client"] is None:
                    row["load"] = None
                elif row["load"] is not None:
                    for k, v in load.items():
                        row["load"][engine(k)] = min(100.0, row["load"].get(engine(k), 0.0) + v)
                row["bytes"] = None if row["bytes"] is None or info["bytes"] is None else row["bytes"] + info["bytes"]
                row["exact"] &= bool(one) and info["shared"] == 0 and complete
        self.before = now
        return out

    def hidden(self):
        """Processes whose files are not yours to see: their use is unknown."""
        return {p for p, (_, names) in self.files.items() if names is None}


def growth(readings):
    """Has it grown all the time, and not in one jump? READINGS are (seconds, amount). The middle values of the first, second and
    last third are compared: both steps must be at least a fifth of the whole. Returns (amount, seconds) or nothing."""
    first, last = readings[0][0], readings[-1][0]
    if last - first < 60:
        return None
    thirds = [[], [], []]
    for when, amount in readings:
        thirds[min(2, int(3 * (when - first) / (last - first)))].append((when, amount))
    if min(map(len, thirds)) < 3:
        return None
    (began, low), (_, middle), (ended, high) = ((statistics.median_low(w for w, _ in t), statistics.median_low(a for _, a in t)) for t in thirds)
    whole = high - low
    return (whole, ended - began) if whole > 0 and min(middle - low, high - middle) * 5 >= whole else None


def product(vendor, device, lists=("/usr/share/hwdata/pci.ids", "/usr/share/misc/pci.ids")):
    """The name of a PCI device, or its numbers when no list has it."""
    for path in lists:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                ours = ""
                for line in f:
                    if line[:1] not in "\t#\n":
                        ours = line[4:].strip() if line.startswith(vendor) else ""
                    elif ours and line.startswith("\t" + device):
                        name = line[5:].strip()
                        return f"{ours} {name[name.index('[') + 1:name.rindex(']')] if '[' in name and ']' in name else name}"
        except OSError:
            continue
    return f"card {vendor}:{device}"


def undriven(root="/sys/bus/pci/devices", options="/proc/cmdline"):
    """Why the processors draw: which cards have no driver, and what the start of the computer forbids."""
    said = []
    for path in sorted(glob.glob(root + "/*")):
        if (read(path + "/class") or "").startswith("0x03") and not os.path.exists(path + "/driver"):
            vendor, device = ((read(f"{path}/{k}") or "0x0000")[2:] for k in ("vendor", "device"))
            said.append(product(vendor, device) + " has no driver")
    words = [w for w in (read(options) or "").split() if w == "nomodeset" or re.search(r"\bmodeset=0|blacklist=", w)]
    if words:
        said.append("the computer was started with " + " ".join(words))
    return "; ".join(said)


class Card:
    """The first graphics card as a whole, as far as its driver tells everybody."""

    def __init__(self, root="/sys/class/drm"):
        found = [(self.driver(p) in PLAIN, p) for p in glob.glob(root + "/card[0-9]*") if re.search(r"card\d+$", p) and os.path.exists(p + "/device")]
        self.path = min(found, default=(True, ""))[1]  # one with a real driver comes first
        self.before = None
        self.reason = undriven() if self.path and self.driver(self.path) in PLAIN else ""
        self.name = "" if not self.path or self.reason else product(*((read(f"{self.path}/device/{k}") or "0x0000")[2:] for k in ("vendor", "device")))

    @staticmethod
    def driver(path):
        return os.path.basename(os.path.realpath(path + "/device/driver"))

    def now(self):
        if not self.path:
            return None
        busy, clock = number(self.path + "/device/gpu_busy_percent"), None
        for name in ("gt/gt0/rps_act_freq_mhz", "gt_act_freq_mhz", "device/tile0/gt0/freq0/act_freq"):
            clock = number(f"{self.path}/{name}") if clock is None else clock
        if clock is None:  # amdgpu: the line with a star is the present one, "1: 720Mhz *"
            star = re.search(r"(\d+)Mhz \*", read(self.path + "/device/pp_dpm_sclk") or "", re.I)
            clock = int(star[1]) if star else None
        warm = next((v // 1000 for v in map(number, sorted(glob.glob(self.path + "/device/hwmon/hwmon*/temp1_input"))) if v), None)
        asleep = next((v for v in (number(f"{self.path}/{n}") for n in ("gt/gt0/rc6_residency_ms", "power/rc6_residency_ms")) if v is not None), None)
        awake, when = None, time.monotonic() * 1000
        if asleep is not None:  # Intel: how much of the time it was not asleep. That is more than it was busy
            if self.before and when > self.before[1]:
                awake = round(max(0, min(100, 100 - 100 * (asleep - self.before[0]) / (when - self.before[1]))))
            self.before = asleep, when
        driver = self.driver(self.path)
        return {"driver": driver, "plain": driver in PLAIN, "busy": busy, "awake": awake, "mhz": clock, "warm": warm, "name": self.name, "why": self.reason}
# END gpu_use.py
