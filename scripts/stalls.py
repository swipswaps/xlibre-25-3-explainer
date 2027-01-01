#!/usr/bin/env python3
"""What holds this computer up, who does it, and the proof. node_agent.py runs this on another node through ssh; nothing is
installed there and nothing listens.

  why [SECONDS]               for each thing that programs waited for: how much of the time, who used it most, who waited longest
  prove PID:START ...         pause these processes for some seconds, and measure before, meanwhile and after. Then they go on
  about PID:START             where a program comes from: its package, files that were changed, its service, its limits

The kernel says in how much of the time something had to wait for a processor, for memory or for the disk, but on purpose not
who is to blame. So this looks at every process in the same seconds: what it used, and how long it was ready to run and had to wait,
or stood still for a disk. The first is the suspect, the second the victim. "Used most" is still no proof. The proof is an
experiment: without the suspect, does the waiting stop, and does it come back with it?
Ref: https://docs.kernel.org/accounting/psi.html and https://docs.kernel.org/scheduler/sched-stats.html (who waited for a processor)
Ref: https://man7.org/linux/man-pages/man5/proc_pid_io.5.html (what was really read and written; only your own programs show it)
Ref: https://lkml.iu.edu/2607.0/04766.html ("PSI intentionally does not attribute pressure to individual tasks")
Ref: https://www.brendangregg.com/usemethod.html (for every resource: how much is used, what waits, what fails)
Ref: https://arxiv.org/abs/1608.03676 (Coz: find out what matters by experiments, not by who is busiest)
"""
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

import films
import messages
import tasks

WAITS = {"cpu": "a processor", "io": "the disk", "memory": "memory"}
SHORT = {"cpu": 25, "io": 25, "memory": 8}  # percent of the time from which on it is worth a word
LOOKS = 0.25  # seconds between two looks at who stands still
# What a program that stands still waits for, in the words of the kernel, and in plain ones.
CALLS = (("folio_wait|wait_on_page|io_schedule|filemap", "a piece of a file from the disk"), ("jbd2|log_wait|fsync|sync_|btrfs_wait|wait_current_trans|xlog", "the file system, until it has written everything down"),
         ("blk_|rq_qos|bio_|submit_bio", "its turn at the disk"), ("swap", "memory that was moved to the disk"), ("mmap|rwsem|down_", "another part of the same program"), ("i915|amdgpu|drm|dma_fence", "the graphics card"), ("nfs|rpc", "a disk on the network"))


# What the threads of a program that read and write are for. The names of Firefox are in its source:
# Ref: https://github.com/mozilla-firefox/firefox/blob/main/netwerk/cache2/CacheIOThread.cpp and
# https://github.com/mozilla-firefox/firefox/blob/main/storage/mozStorageConnection.cpp ("sqldb:"), and MediaCache.cpp, dom/indexedDB, dom/localstorage
TELLS = ("journalctl", "updatedb", "dnf", "dnf5", "dnf5daemon-serve", "packagekitd", "rpm", "fstrim")  # their words say what they do, and hold nothing private
THREADS = (("Cache2 I/O", "its cache of web pages"), ("MediaCache", "video and sound that it keeps for a while"), ("sqldb:|mozStorage", "its databases"), ("IndexedDB|LS Thread|QuotaManager", "what web sites have stored"), ("StreamTrans", "files that it loads"))
# And what those do that use a processor. Seen on 31 Dec 2026 in Firefox while it played VP8, VP9, AV1 and H.264 (the kernel keeps 15 letters: MediaPD~oder #2).
# SwComposite works only where the graphics card does not put the windows together. Ref: https://fedoraproject.org/wiki/Firefox_Hardware_acceleration
WORKS = (("^MediaPD|^av:|^dav1d|^VPX|^vd-lavc", "unpacking video"), ("^SwComposite", "putting windows together without the graphics card"), ("^Renderer|^WRRend|^WRWork|^WRScene|^Compositor", "drawing windows"),
         ("^JS Helper|^DOM Worker|^Web Content|^Isolated |^WebExt", "the web pages themselves"))


def text(path, most=65536):
    try:
        with open(path, "rb") as f:
            return f.read(most).decode("utf-8", "replace")
    except OSError:
        return ""


def waited(folder="/proc/pressure"):
    """Seconds since the start of this computer in which something waited for each of these."""
    out = {}
    for kind in WAITS:
        found = re.search(r"^some .*total=(\d+)", text(f"{folder}/{kind}"), re.M)
        if found:
            out[kind] = int(found[1]) / 1e6
    return out


def pressed(span=60):
    """In how much of the last minute (or 10 s) something waited for each. A short moment is no news."""
    out = {}
    for kind in WAITS:
        found = re.search(rf"^some .*avg{span}=([\d.]+)", text(f"/proc/pressure/{kind}"), re.M)
        if found:
            out[kind] = round(float(found[1]))
    return out


def shares(before, after, took):
    return {k: min(100, round(100 * (after[k] - before[k]) / took)) for k in before if k in after}


def group_of(pid):
    """The place of a process among the services and programs, as systemd sorts them."""
    return next((line.split("::", 1)[1] for line in text(f"/proc/{pid}/cgroup").splitlines() if line.startswith("0::")), "")


def unit_of(place):
    """("user" or "system", the unit) of such a place. A session holds all kinds of programs, so that is no unit of one."""
    name = next((p for p in reversed(place.split("/")) if p.endswith((".service", ".scope"))), "")
    if not name or name.startswith(("session-", "user@", "init.scope")):
        return "", ""
    return ("user" if "/user@" in place else "system"), name.replace("\\x2d", "-") if name.endswith(".scope") else name


def moved(path):
    """Bytes that really came from the disk and went to it, of a process or of one of its threads. Nothing when it is not yours."""
    found = dict(re.findall(r"^(read_bytes|write_bytes): (\d+)$", text(path), re.M))
    return (int(found["read_bytes"]), int(found["write_bytes"])) if len(found) == 2 else ()


class Look:
    """Everything that the kernel counts for each process, added up over its threads."""

    def __init__(self):
        self.at, self.waits, self.rows = time.monotonic(), waited(), {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            row, start = {"late": 0, "faults": 0, "read": None, "wrote": None, "runs": {}}, None
            try:
                fields = tasks.stat_of(pid)[0]
                start, row["faults"] = int(fields[19]), int(fields[9])
                for thread in os.listdir(f"/proc/{pid}/task"):
                    ran, waits = tasks.small(f"/proc/{pid}/task/{thread}/schedstat").split()[:2]
                    row["late"], row["runs"][thread] = row["late"] + int(waits), int(ran)
            except (OSError, ValueError, IndexError):
                if start is None:
                    continue
            io = moved(f"/proc/{pid}/io")
            if io:
                row["read"], row["wrote"] = io
                row["threads"] = {}
                with contextlib.suppress(OSError):
                    for thread in os.listdir(f"/proc/{pid}/task") if sum(io) else ():
                        row["threads"][thread] = moved(f"/proc/{pid}/task/{thread}/io") or (0, 0)
            self.rows[int(pid), start] = row


def standing(seen):
    """Which threads stand still for a disk or the like now, and what they wait for if the kernel tells."""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            for thread in os.listdir(f"/proc/{pid}/task"):
                line = tasks.small(f"/proc/{pid}/task/{thread}/stat").decode("utf-8", "replace")
                if line[line.rindex(")") + 2] == "D":
                    at = text(f"/proc/{pid}/task/{thread}/wchan", 100).strip()
                    seen.setdefault(int(pid), []).append(at if at != "0" else "")
        except (OSError, ValueError):
            continue


def purposes(pids, first, second, took):
    """Which threads of a program read and wrote: [(what for, MB/s)]. A thread is named after its work, and that says more than the program."""
    sums = {}
    for key, b in second.items():
        a = first.get(key)
        for thread, now in (b.get("threads") or {}).items() if a and key[0] in pids else ():
            old = (a.get("threads") or {}).get(thread, (0, 0))
            if sum(now) > sum(old):
                name = re.sub(r"[\s#~]*\d*$", "", text(f"/proc/{key[0]}/task/{thread}/comm", 100).strip()) or "a thread that has ended"
                name = next((f"{words} ({name})" for form, words in THREADS if re.search(form, name)), name)
                sums[name] = sums.get(name, 0) + sum(now) - sum(old)
    return [(k, round(v / 1e6 / took, 1)) for k, v in sorted(sums.items(), key=lambda s: -s[1]) if v / 1e6 / took >= 0.05][:4]


def works(pids, first, second, took):
    """What the threads of a program used the processor for: [(what for, % of one processor)]."""
    sums = {}
    for key, b in second.items():
        a = first.get(key)
        for thread, now in (b.get("runs") or {}).items() if a and key[0] in pids else ():
            used = now - (a.get("runs") or {}).get(thread, 0)
            if used > 0:
                name = text(f"/proc/{key[0]}/task/{thread}/comm", 100).strip()
                name = next((words for form, words in WORKS if re.search(form, name)), "other things")
                sums[name] = sums.get(name, 0) + used / 1e7 / took
    return [(k, round(v)) for k, v in sorted(sums.items(), key=lambda s: -s[1]) if v >= 5][:4]


def engines(pids, seconds=1.0):
    """For how much of the time each part of the graphics card worked for these processes: {"gfx": %, "dec": %}, and {} if its driver does not tell. "dec" of an AMD
    card and "video" of an Intel one unpack films. AMD leaves out what was never used.
    Ref: https://docs.kernel.org/gpu/drm-usage-stats.html and https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/amd/amdgpu/amdgpu_fdinfo.c"""
    def read():
        out = {}
        for pid in pids:
            with contextlib.suppress(OSError):
                for handle in os.listdir(f"/proc/{pid}/fd"):
                    with contextlib.suppress(OSError):
                        if os.readlink(f"/proc/{pid}/fd/{handle}").startswith("/dev/dri/"):
                            said = text(f"/proc/{pid}/fdinfo/{handle}", 4000)
                            client = re.search(r"^drm-client-id:\s+(\d+)", said, re.M)
                            out.setdefault(client[1] if client else (pid, handle), dict(re.findall(r"^drm-engine-(?!capacity)([\w-]+):\s+(\d+) ns", said, re.M)))
        return out
    a, begun = read(), time.monotonic()
    time.sleep(seconds)
    b, took, sums = read(), time.monotonic() - begun, {}
    for client, parts in b.items():
        for part, now in parts.items():
            sums[part] = sums.get(part, 0) + max(0, int(now) - int(a.get(client, {}).get(part, now))) / 1e7 / took
    return {k: round(v) for k, v in sums.items()}


def by_hand(program):
    """Does it unpack a film with the processor, although it could have the graphics card do that? Only where the driver tells what the card does."""
    share, card = dict(program.get("does") or []).get("unpacking video", 0), program.get("card") or {}
    return share >= 30 and bool(card) and not card.get("dec") and not card.get("video")


def origin(one, rows):
    """More about who started a program: the address of the other computer when that came in through ssh, how many of it run at once, and for how many seconds this
    one has. A program that starts itself again, or is about to start something else, counts once. On 31 Dec 2026 two searches in the journal kept the disk of
    Darkhouse busy, and "started by bash" was all that this said. A program on ws24 had asked for them every 30 s and waited 12 s for the answer. The searches took
    longer, went on without it, and the next ones came on top."""
    asked = re.search(r"(?:^|\0)SSH_CONNECTION=([^\s\0]+) ", text(f"/proc/{one['pid']}/environ", 1 << 17))
    return {"from": asked[1] if asked else "", "runs": sum(r["command"] == one["command"] != rows.get(r["parent"], {}).get("command") and r["mine"] for r in rows.values()),
            "since": round(max(0.0, float((text("/proc/uptime") or "0").split()[0]) - one["start"] / os.sysconf("SC_CLK_TCK")))}


# Services of the system that should have nothing to do most of the time, and what helps when they do.
# Ref: https://bugzilla.redhat.com/show_bug.cgi?id=1648697 (cups-browsed adds a printer again and again, and cupsd is busy with that)
IDLE = {"cupsd": "It is there for printers and should do nothing while nothing is printed. To begin again, typed there: sudo systemctl restart cups. If it comes back: cups-browsed, which looks for printers in the network, is known to "
                 "keep it busy, and without such printers you can do without it: sudo systemctl disable --now cups-browsed"}


PORTS = {"cupsd": 631}  # some programs ask it over the network, on this computer as well


def askers(name, rows, looks=12, apart=0.1, ask=None):
    """A service works because somebody asks it. Who is connected to it? [(program, in how many of the looks)]. Only an administrator sees the names of
    programs of the system, so those come without a name. Nothing, if nobody can say. Ref: https://man7.org/linux/man-pages/man8/ss.8.html"""
    stem, seen, answers = name.removesuffix("d"), {}, 0
    for _ in range(looks):
        said = (ask or (lambda: run("ss", "-xtpnH", seconds=5)[1]))()
        answers += "ESTAB" in said
        ends = [m.groups() for m in re.finditer(r"ESTAB\s+\d+\s+\d+\s+(\S+)\s+(\d+)\s+\S+\s+(\d+)[^\S\n]*(?:users:\(\(\"([^\"]+)\",pid=(\d+))?", said)]
        whose = {mine: rows.get(int(pid or 0), {}).get("name") or who for _, mine, _, who, pid in ends}
        far = [m[1] or "" for m in re.finditer(rf"ESTAB\s+\d+\s+\d+\s+\S+\s+\S+:{PORTS[name]}\b[^\S\n]*(?:users:\(\(\"([^\"]+)\")?", said)] if name in PORTS else []
        for who in {*far, *(whose.get(other) or "" for path, _, other, *_ in ends if f"/{stem}" in path)}:
            seen[who] = seen.get(who, 0) + 1
        time.sleep(apart)
    if not answers:
        return None  # ss is missing or says nothing, so nobody knows
    return sorted(((who or "a program of the system", n) for who, n in seen.items()), key=lambda s: (-s[1], s[0]))[:4]  # as often: by name, or the order would change from one answer to the next


def calls(what, seconds=40):
    """Which program here has other computers run WHAT, through ssh? It may do so only now and then, so this looks for a while. It gives its name, its service, and
    after how many seconds it was seen."""
    begun = time.monotonic()
    while (gone := time.monotonic() - begun) < seconds:
        rows = tasks.Table().read()
        for row in rows.values():
            if row["comm"] == "ssh" and what in text(f"/proc/{row['pid']}/cmdline", 1 << 17).split("\0", 1)[-1]:
                one = row
                while one["comm"] in ("ssh", "bash", "sh", "timeout") and rows.get(one["parent"]):
                    one = rows[one["parent"]]
                return {"name": one["name"], "unit": unit_of(group_of(one["pid"]))[1], "after": round(gone)}
        time.sleep(0.5)
    return {}


def files(pids, seconds=1.0):
    """Which files these processes read or write now, as far as they do it from one end to the other: the place in an open file moves then.
    [(file, MB/s)]. Ref: https://docs.kernel.org/filesystems/proc.html (fdinfo, pos)"""
    def places():
        out = {}
        for pid in pids:
            with contextlib.suppress(OSError):
                for handle in os.listdir(f"/proc/{pid}/fd"):
                    with contextlib.suppress(OSError):
                        path = os.readlink(f"/proc/{pid}/fd/{handle}")
                        if path.startswith("/") and not path.startswith(("/dev/", "/proc/", "/sys/", "/memfd:")):
                            found = re.search(r"^pos:\s+(\d+)", text(f"/proc/{pid}/fdinfo/{handle}", 200), re.M)
                            out[pid, handle, path] = int(found[1]) if found else 0
        return out
    a, begun = places(), time.monotonic()
    time.sleep(seconds)
    b, took, sums = places(), time.monotonic() - begun, {}
    for key, now in b.items():
        if now > a.get(key, now):
            sums[key[2]] = sums.get(key[2], 0) + now - a[key]
    home = os.path.expanduser("~")
    return [(("~" + k[len(home):]) if k.startswith(home + "/") else k, round(v / 1e6 / took, 1)) for k, v in sorted(sums.items(), key=lambda s: -s[1]) if v / 1e6 / took >= 0.05][:3]


def groups_io(folder="/sys/fs/cgroup"):
    """What each service or session read and wrote since it began, in bytes. Everybody may read this, also about programs of others."""
    out = {}
    for place, folders, files in os.walk(folder):
        if "io.stat" in files and not any(os.path.exists(os.path.join(place, f, "io.stat")) for f in folders):
            read = wrote = 0
            for line in text(place + "/io.stat").splitlines():
                read += sum(map(int, re.findall(r"rbytes=(\d+)", line)))
                wrote += sum(map(int, re.findall(r"wbytes=(\d+)", line)))
            out[place[len(folder):] or "/"] = read, wrote
    return out


def counted(path="/proc/diskstats"):
    """For each whole disk since the start: requests done, sectors of 512 bytes moved, ms that the requests took, ms that it was busy.
    Ref: https://docs.kernel.org/admin-guide/iostats.html"""
    out = {}
    for w in map(str.split, text(path).splitlines()):
        if len(w) > 12 and re.fullmatch(r"[sv]d[a-z]+|nvme\d+n\d+|mmcblk\d+", w[2]):
            out[w[2]] = int(w[3]) + int(w[7]), int(w[5]) + int(w[9]), int(w[6]) + int(w[10]), int(w[12])
    return out


def failed(said):
    """From the messages of the kernel: how often each disk could not do what it was asked for."""
    out = {}
    for name in re.findall(r"(?:I/O error|critical \w+ error), dev (\w+)", said):
        out[name] = out.get(name, 0) + 1
    return out


def disks_between(a, b, took, bad=None, folder="/sys/block"):
    """How each disk did meanwhile. Few MB/s with much time for each request means that the disk is slow or that its head has to jump."""
    out = []
    for name in b:
        if name in a:
            done, sectors, spent, busy = (y - x for x, y in zip(a[name], b[name]))
            if done > 0:
                kind = text(f"{folder}/{name}/queue/rotational").strip() if name[:2] != "vd" else ""  # nobody knows what is behind a made-up one
                out.append({"name": name, "model": text(f"{folder}/{name}/device/model").strip(), "kind": "hard disk" if kind == "1" else "SSD" if kind == "0" and not name.startswith("mmc") else "memory card" if kind == "0" else "",
                            "busy": min(100, round(busy / took / 10)), "each": round(spent / done, 1), "times": round(done / took), "size": round(sectors / 2 / done), "moved": round(sectors * 512 / 1e6 / took, 1), "failed": (bad or {}).get(name, 0)})
    return sorted(out, key=lambda d: -d["busy"])[:3]


def monitor():
    """Is the monitor of your desktop here in standby? And is another screen in front of it, such as the login window of a lock?"""
    import node_agent
    env = node_agent.desktop()
    if not env:
        return {}
    out, front = {"desktop": env["DISPLAY"]}, text("/sys/class/tty/tty0/active").strip()
    done = subprocess.run([sys.executable, "-c", "import ctypes as c;x,e=c.CDLL('libX11.so.6'),c.CDLL('libXext.so.6');x.XOpenDisplay.restype=c.c_void_p;d=c.c_void_p(x.XOpenDisplay(None));l,s,a,b=c.c_ushort(),c.c_ubyte(),c.c_int(),c.c_int();"
                           "print(l.value if d and e.DPMSQueryExtension(d,c.byref(a),c.byref(b)) and e.DPMSCapable(d) and e.DPMSInfo(d,c.byref(l),c.byref(s)) and s.value else 0)"],
                          env={**os.environ, **env}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10, check=False)
    out["standby"] = done.stdout.strip() in (b"1", b"2", b"3")
    said = dict(line.split("=", 1) for line in run("loginctl", "show-user", str(os.getuid()), "--property=Display")[1].splitlines() if "=" in line)
    if said.get("Display"):
        about = dict(line.split("=", 1) for line in run("loginctl", "show-session", said["Display"], "--property=VTNr", "--property=LockedHint", "--property=Active")[1].splitlines() if "=" in line)
        out["locked"] = about.get("LockedHint") == "yes"
        if front and about.get("VTNr", "0") != "0" and front != "tty" + about["VTNr"]:
            out["front"] = front
    return out


def run(*argv, seconds=15):
    if not shutil.which(argv[0]):
        return 127, f"{argv[0]} is not installed here"
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=seconds, check=False,
                              env={**os.environ, "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"})
        return done.returncode, done.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]} gave no answer in {seconds} s"


def plain(calls):
    """What they waited for most, in words."""
    known = [next((words for form, words in CALLS if re.search(form, c)), "") for c in calls if c]
    known = [k for k in known if k]
    return max(set(known), key=known.count) if known else ""


def judge(took, waits, rows, first, second, still, looks, disks, places, drives=(), kernel=()):
    """From what was counted to what holds this computer up. ROWS: the table of the task manager."""
    programs = {}
    for pid, row in rows.items():
        key = pid, row["start"]
        a, b = first.get(key), second.get(key)
        top = rows.get(row["group"]) or row
        p = programs.setdefault(top["pid"], {"name": top["name"], "pid": top["pid"], "start": top["start"], "user": top["user"], "mine": True, "needed": False, "cpu": 0.0, "mem": 0, "late": 0.0, "stood": 0.0, "calls": [],
                                             "disk": 0.0, "hidden": False, "faults": 0, "items": [], "unit": places.get(top["pid"], ("", ""))[1], "scope": places.get(top["pid"], ("", ""))[0], "tool": row["name"] == "this task manager"})
        p["mine"], p["needed"], p["cpu"], p["mem"] = p["mine"] and row["mine"], p["needed"] or row["needed"], p["cpu"] + row["cpu"], p["mem"] + row["mem"]
        p["items"].append(f"{pid}:{row['start']}")
        p["stood"], p["calls"] = max(p["stood"], 100 * min(looks, len(still.get(pid, []))) / max(1, looks)), p["calls"] + still.get(pid, [])
        if a and b:
            p["late"], p["faults"] = p["late"] + (b["late"] - a["late"]) / 1e7 / took, p["faults"] + b["faults"] - a["faults"]
            if b["read"] is None or a["read"] is None:
                p["hidden"] = True
            else:
                p["disk"] += (b["read"] - a["read"] + b["wrote"] - a["wrote"]) / 1e6 / took
    everyone, found = [p for p in programs.values() if not p["tool"]], []

    def few(key, least, most=4):
        return [{**{k: p[k] for k in ("name", "pid", "start", "user", "mine", "needed", "unit", "scope")}, "items": p["items"][:300], "n": round(p[key], 1), "calls": plain(p["calls"]) if key == "stood" else ""}
                for p in sorted(everyone, key=lambda p: -p[key]) if p[key] >= least][:most]
    for kind, share in sorted(waits.items(), key=lambda w: -w[1]):
        if share < SHORT[kind]:
            continue
        row = {"what": kind, "share": share}
        if kind == "cpu":
            row.update(who=few("cpu", 5), hurt=few("late", 5), unit="% of one processor", hurts="% of the time ready, but not its turn")
        elif kind == "io":
            row.update(who=few("disk", 0.05), hurt=few("stood", 10), unit="MB/s", hurts="% of the time standing still")
            services = [(name, read, wrote) for name, read, wrote in disks if read + wrote >= 0.05]
            row.update(words=[drive(d) for d in drives if d["busy"] >= 10 or d["failed"]], kernel=[{"name": n, "n": min(100, round(100 * k / max(1, looks)))} for n, k in kernel if 10 * k >= looks][:3])
            row["services"] = [{"name": unit_of(name)[1] or name.rsplit("/", 1)[-1] or name, "read": round(r, 1), "wrote": round(w, 1)} for name, r, w in services[:4]]
        else:
            row.update(who=few("mem", 100), hurt=[{**h, "n": round(h["n"])} for h in few("faults", 20)], unit="MB", hurts="times it had to read a piece of itself from the disk")
        found.append(row)
    return found


def why(seconds=6):
    table = tasks.Table()
    table.read()
    first, disks, still, looks, drives = Look(), groups_io(), {}, 0, counted()
    until = first.at + seconds
    while time.monotonic() < until:
        begun = time.monotonic()
        standing(still)
        looks += 1
        time.sleep(max(0.02, min(max(LOOKS, 9 * (time.monotonic() - begun)), until - time.monotonic())))  # at most a tenth of one processor
    second, rows, after = Look(), table.read(), groups_io()
    took = second.at - first.at
    changed = sorted(((k, (after[k][0] - disks[k][0]) / 1e6 / took, (after[k][1] - disks[k][1]) / 1e6 / took) for k in after if k in disks), key=lambda m: -m[1] - m[2])
    now, kernel, bad = counted(), {}, {}
    waits = shares(first.waits, second.waits, took)
    if waits.get("io", 0) >= SHORT["io"]:
        bad = failed(messages.kernel(run, "error, dev "))
    drives = disks_between(drives, now, took, bad)
    for pid in still.keys() - rows.keys():  # parts of the kernel, or gone meanwhile
        try:
            fields, name = tasks.stat_of(pid)
        except (OSError, ValueError):
            continue
        if fields[1] == "2":
            kernel[name] = max(kernel.get(name, 0), len(still[pid]))
    places = {row["group"]: unit_of(group_of(row["group"])) for row in rows.values()}
    try:
        screen = monitor()
    except (OSError, subprocess.SubprocessError, KeyError) as exc:
        screen = {"why": str(exc)[:200]}
    found, groups = judge(took, waits, rows, first.rows, second.rows, still, looks, changed, places, drives, sorted(kernel.items(), key=lambda k: -k[1])), held()
    for p in next((f["who"] for f in found if f["what"] == "io"), []):
        pids = {int(i.split(":")[0]) for i in p["items"]}
        p["for"], p["files"] = purposes(pids, first.rows, second.rows, took), files(pids) if p["mine"] else []
        one = rows.get(min(pids), {})  # the same program may work for anybody, so who started it?
        p["as"] = one["command"][:200] if one.get("comm") in TELLS else ""
        p["by"] = rows.get(one.get("parent"), {}).get("name", "")
        p.update(origin(one, rows) if one else {})
    for p in next((f["who"] for f in found if f["what"] == "cpu"), []):
        pids = {int(i.split(":")[0]) for i in p["items"]}
        if p["n"] >= 15 and p["mine"] and (does := works(pids, first.rows, second.rows, took)) and does[0][0] != "other things":
            p["does"], p["card"] = does, engines(pids)
            p["hand"] = by_hand(p)
        if p["n"] >= 10 and not p["mine"] and not p["needed"]:
            p["asked"], p["about"] = askers(p["name"], rows), IDLE.get(p["name"], "")
    card = {"card": films.look()} if any(p.get("hand") for f in found for p in f["who"]) else {}  # what would it take to have the graphics card do that?
    return {**card, "took": round(took, 1), "waits": waits, "cores": os.cpu_count(), "found": found, "screen": screen,
            "limited": [{"name": name, **now} for name, now in groups.items() if now["most"]], "paused": paused(rows) + [holding(rows, now) for now in groups.values() if now["held"]]}


def holding(rows, group):
    """One that is held without a signal looks to the kernel like any other that waits."""
    pid, _, start = (group["items"] or ["0:0"])[0].partition(":")
    top = rows.get(rows[int(pid)]["group"]) if int(pid) in rows else None
    return {"name": top["name"] if top else group["about"].split(",")[0], "pid": int(pid), "start": int(start or 0), "items": group["items"]}


def paused(rows):
    "Your paused programs, each once with all its processes."
    found = {}
    for r in rows.values():
        if r["state"] == "T" and r["mine"]:
            found.setdefault(r["name"], {"name": r["name"], "pid": r["pid"], "start": r["start"], "items": []})["items"].append(f"{r['pid']}:{r['start']}")
    return [{**f, **({"typed": True} if at_terminal(f["pid"]) else {})} for f in list(found.values())[:5]]


def at_terminal(pid):
    """Was it started in a terminal? After Ctrl+Z it is stopped and no longer in front, so this does not ask for that. This desk pauses such programs in another way."""
    try:
        return tasks.stat_of(pid)[0][4] != "0"
    except (OSError, ValueError, IndexError):
        return False


def drive(d):
    """One disk in words. A hard disk needs about 5 to 15 ms for a request, an SSD less than 1 (general knowledge -- not retrieved)."""
    about = [w for w in (d["model"], d["kind"]) if w]
    slow, full = d["each"] >= (30 if d["kind"] == "hard disk" else 10), d["kind"] == "hard disk" and d["busy"] >= 80 and d["size"] <= 64
    return (f"The disk {d['name']}{' (' + ', '.join(about) + ')' if about else ''} was busy {d['busy']} % of the time with {d['times']} requests a second of {d['size']} kB, {d['moved']:g} MB/s; each took {d['each']:g} ms"
            + (", which is long: they stand in a queue, or the disk is failing" if slow else ", and that is about the most that a hard disk can do with small pieces all over it" if full else "") + (f". The kernel says that {d['failed']} requests failed in the last 24 hours: save what matters, and look with sudo smartctl -a /dev/{d['name']}" if d["failed"] else ""))


def spent(p):
    """What a program used the processor for, and what the graphics card did for it meanwhile."""
    names = {"gfx": "drawing", "render": "drawing", "dec": "unpacking films", "video": "unpacking films"}
    card = ", ".join(f"{names[k]} {v} %" for k, v in sorted(p["card"].items()) if k in names)
    return (f"{p['name']} used it for: " + ", ".join(f"{what} {n} %" for what, n in p["does"]) + (f". The graphics card worked for it meanwhile: {card}" if card else "")
            + (". So it unpacks the film with the processor, and the graphics card, which may be able to do that, does not help" if p.get("hand") else ""))


def begun(p):
    """Who started it. "from" is the name of a node here: named() has put that in the place of the address."""
    return (f"{p['name']} [{p['pid']}] was started by {p['by']}" + (f", which came from {p['from']} through ssh" if p.get("from") else "") + (f", as: {p['as']}" if p.get("as") else "")
            + (f". {p['runs']} of it run at the same time" if p.get("runs", 0) > 1 else "") + (f". It has run for {p['since']} s" if p.get("from") and p.get("since") else ""))


def named(found, names):
    """The answer of a node with the names of computers for their addresses, since what is said here is also published. NAMES: {address: name}"""
    for row in found["found"]:
        for p in row["who"]:
            if p.get("from"):
                p["from"] = names.get(p["from"].split("%")[0], "another computer")
    return found


def in_words(row):
    """One thing that was waited for, in one sentence after the other."""
    many = lambda rows, unit: ", ".join(f"{r['name']}{'' if unit else '[' + str(r['pid']) + ']'} {r['n']:g}{unit}" for r in rows)  # noqa: E731
    said = [f"Programs waited for {WAITS[row['what']]} in {row['share']} % of the time"]
    if row["what"] == "cpu":
        said += [f"Used most, in % of one processor: {many(row['who'], '')}"] if row["who"] else ["No single program used much"]
        said += [spent(r) for r in row["who"] if r.get("does")]
        said += [f"Connected to {r['name']} meanwhile, so perhaps it works for them: " + ", ".join(f"{who} ({n} of 12 looks)" for who, n in r["asked"]) for r in row["who"] if r.get("asked")]
        said += [f"Nobody was connected to {r['name']} in 12 looks, so it keeps itself busy, or is asked only for moments" for r in row["who"] if r.get("asked") == []]
        said += [f"{r['name']}: {r['about']}" for r in row["who"] if r.get("about")]
        said += [f"Ready to go on, but not their turn, all their threads together: {many(row['hurt'], ' %')}"] if row["hurt"] else []
    elif row["what"] == "io":
        said += [f"Read and written, in MB/s: {many(row['who'], '')}"] if row["who"] else []
        said += [f"{r['name']} used it for: " + ", ".join(f"{what} {n:g} MB/s" for what, n in r["for"]) for r in row["who"] if [what for what, _ in r.get("for", [])] not in ([], [r["name"]])]
        said += [begun(r) for r in {(r.get("as") or r["pid"]): r for r in reversed(row["who"]) if r.get("by")}.values()][::-1]  # the same one, twice at once, is told once
        said += ["Files that " + r["name"] + " went through meanwhile: " + ", ".join(f"{path} {n:g} MB/s" for path, n in r["files"]) for r in row["who"] if r.get("files")]
        said += ["By service, in MB/s: " + ", ".join(f"{s['name']} {s['read']:g} read, {s['wrote']:g} written" for s in row["services"])] if row["services"] else []
        said += row["words"]
        said += ["Stood still for it: " + ", ".join(f"{r['name']} {r['n']:g} % of the time" + (f", waiting for {r['calls']}" if r["calls"] else "") for r in row["hurt"])] if row["hurt"] else []
        said += ["Parts of the kernel that stood still for it: " + ", ".join(f"{k['name']} {k['n']} % of the time" for k in row["kernel"])] if row["kernel"] else []
        said += [] if row["who"] or row["services"] else ["No program of yours read or wrote much. What others do is hidden from you: as an administrator, sudo iotop -oPa shows it"]
    else:
        said += [f"Hold most, in MB: {many(row['who'], '')}"] if row["who"] else []
        said += ["Had to read pieces of themselves from the disk again: " + ", ".join(f"{r['name']} {r['n']:g} times" for r in row["hurt"])] if row["hurt"] else []
    return ". ".join(said) + "."


def told(found, name):
    """The whole answer as text, for a terminal and for the history."""
    screen, lines = found["screen"], [in_words(row) for row in found["found"]]
    lines += ["Its monitor is in standby. Until it is on, programs that wait for it draw about once a second."] if screen.get("standby") else []
    lines += [f"Another screen ({screen['front']}) is in front of your desktop there, perhaps the login window of a lock."] if screen.get("front") else ["Its screen is locked."] if screen.get("locked") else []
    lines += [f"{row['about']}: at most {row['most']} % of one processor." for row in found["limited"]] + [f"{row['name']} is paused." + (" It runs in a terminal, so perhaps Ctrl+Z was typed there: fg, typed there, lets it go on." if row.get("typed") else "") for row in found["paused"]]
    waits = ", ".join(f"{WAITS[k]} {v} %" for k, v in found["waits"].items()) or "this kernel does not count it"
    return [f"{name}, {found['took']} s. Something waited for: {waits}", *(lines or ["Nothing held it up in these seconds."])]


def held(folder="/sys/fs/cgroup"):
    """Programs of yours that were given a limit here before, or are held: {unit: {"most": percent of one processor, "held": ...}}."""
    out = {}
    code, said = run("systemctl", "--user", "--no-pager", "--no-legend", "--plain", "list-units", "xlab-limit-*.scope")
    for name in re.findall(r"^(xlab-limit-\S+\.scope)", said, re.M) if not code else ():
        place = run("systemctl", "--user", "show", "--property=ControlGroup", "--value", name)[1]
        found = re.match(r"(\d+) (\d+)", text(f"{folder}{place}/cpu.max"))
        about = run("systemctl", "--user", "show", "--property=Description", "--value", name)[1]
        out[name] = {"most": round(100 * int(found[1]) / int(found[2])) if found else 0, "held": text(f"{folder}{place}/cgroup.freeze").strip() == "1", "about": about.replace("held by", "limited by"), "items": [f"{p}:{tasks.begun_at(int(p))}" for p in text(f"{folder}{place}/cgroup.procs").split()][:300]}
    return out


def whole(pids):
    """All your processes of the programs that these belong to. To pause only the first one of a browser would prove nothing."""
    rows = tasks.Table().read()
    groups = [rows[p]["group"] for p in pids if p in rows]
    if not groups:
        raise SystemExit("none of these runs any more")
    return [f"{r['pid']}:{r['start']}" for r in sorted(rows.values(), key=lambda r: r["pid"] not in pids) if r["group"] in groups and r["mine"]]


def suspects(found, most=2):
    """Who to try the experiment with: for each thing that was waited for, the one of yours that used it most, and then the next one if it
    used at least half as much."""
    lists, out = [[p for p in f["who"] if p["mine"] and not p["needed"]] for f in found["found"]], {}
    for p in [*(who[0] for who in lists if who), *(who[1] for who in lists if len(who) > 1 and who[1]["n"] * 2 >= who[0]["n"])]:
        out.setdefault(p["pid"], p)
    return list(out.values())[:most]


def steps(found, node):
    """What can be typed next, ready to be copied."""
    out = [f"To have that proven ({' and '.join(p['name'] for p in who)}: 4 s paused, then on as before): scripts/xlab.sh node prove {node}"] if (who := suspects(found)) else []
    return [line.strip() for line in found.get("film", [])] + out + ([f"To switch its monitor on: scripts/xlab.sh node wake {node}"] if found["screen"].get("standby") else [])


def pairs_of(targets):
    pairs = []
    for target in targets:
        pid, _, start = target.partition(":")
        if tasks.begun_at(int(pid)) != int(start or -1):
            continue  # it has ended
        pairs.append((int(pid), int(start)))
    if not pairs:
        raise SystemExit("it does not run any more")
    return pairs


def prove(targets, seconds=4, measure=None, pause=time.sleep):
    """Before, without them, and with them again. Whatever happens to this program, they are told to go on."""
    table, pairs = tasks.Table(), pairs_of(targets)
    rows = table.read()
    for pid, _ in pairs:
        row = rows.get(pid)
        if not row or not row["mine"]:
            raise SystemExit("it belongs to somebody else, so it cannot be paused here")
        if row["needed"] or pid in table.above:
            raise SystemExit(f"{row['name']} keeps your session or this connection running, so it is not paused")
    name, handles = rows[pairs[0][0]]["name"], [os.pidfd_open(pid) for pid, _ in pairs]
    quiet = tasks.in_terminal([pid for pid, _ in pairs])  # its shell must not notice: see there
    if quiet:  # try it once before anything is measured: here it can still say why it does not work
        tasks.freeze([rows[pid] for pid, _ in pairs])
        tasks.thaw([pairs[0][0]])

    def tell(what):
        if quiet:
            return tasks.freeze([rows[pid] for pid, _ in pairs]) if what == signal.SIGSTOP else tasks.thaw([pid for pid, _ in pairs])
        for handle in handles:
            try:
                signal.pidfd_send_signal(handle, what)
            except OSError:
                pass
        return None
    # A second process wakes them if this one is killed or the connection breaks: it only waits until this one is gone.
    ours, theirs = os.pipe()
    keeper = os.fork()
    if not keeper:
        os.setsid()
        os.close(theirs)
        import select
        select.select([ours], [], [], seconds * 3 + 10)
        tell(signal.SIGCONT)
        os._exit(0)
    os.close(ours)
    for sign in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sign, lambda *_: sys.exit(1))

    def part():
        if measure:
            return measure()
        a, begun = waited(), time.monotonic()
        pause(seconds)
        return shares(a, waited(), time.monotonic() - begun)
    try:
        before = part()
        tell(signal.SIGSTOP)
        without = part()
        tell(signal.SIGCONT)
        after = part()
    finally:
        tell(signal.SIGCONT)
        os.close(theirs)
        os.waitpid(keeper, 0)
        for handle in handles:
            os.close(handle)
    return {"name": name, "seconds": seconds, "before": before, "without": without, "after": after, **verdict(name, before, without, after)}


def verdict(name, before, without, after):
    """Proven only when the waiting fell without it AND came back with it: else something else may have changed in those seconds."""
    said, proven, best = [], [], 0
    for kind, word in WAITS.items():
        if kind not in before or max(before[kind], after.get(kind, 0)) < 10:
            continue
        a, b, c = before[kind], without[kind], after[kind]
        line = f"for {word} {a} % of the time, without it {b} %, with it again {c} %"
        if min(a, c) - b >= 8 and b <= 0.67 * min(a, c):
            proven.append((kind, line))
            best = max(best, min(a, c) - b)
        said.append(line)
    if not said:
        return {"proven": False, "text": f"Programs waited for almost nothing in these seconds, with {name} and without it. So there was nothing to prove"}
    if proven:
        return {"proven": True, "kinds": [k for k, _ in proven], "text": f"Proven: {name} is a cause. Programs waited " + "; ".join(line for _, line in proven)}
    moved = any(abs(before[k] - after.get(k, 0)) > 15 for k in before)
    return {"proven": False, "text": f"Not proven: {'the load changed by itself meanwhile, so try again' if moved else f'the waiting did not stop without {name}, so look at the next one'}. Programs waited " + "; ".join(said)}


def package(exe):
    """(kind, name, version) of the package that this file belongs to."""
    if exe.startswith("/snap/") or "/app/bin/" in exe and "flatpak" in exe:
        return "", "", ""
    if shutil.which("rpm"):
        code, said = run("rpm", "-qf", "--qf", "%{NAME}\t%{VERSION}-%{RELEASE}\n", exe)
        if not code and "\t" in said:
            return ("rpm", *said.splitlines()[0].split("\t")[:2])
    if shutil.which("dpkg"):
        code, said = run("dpkg", "-S", exe)
        if not code and ":" in said:
            name = said.splitlines()[0].split(":")[0].split(",")[0]
            return "deb", name, run("dpkg-query", "-W", "-f=${Version}", name)[1]
    return "", "", ""


def damaged(kind, name):
    """Files of the package that are not as they were installed. Settings may differ; that is what they are for."""
    if kind == "rpm":
        said = run("rpm", "-V", "--nomtime", "--nouser", "--nogroup", name, seconds=60)[1]
        return [line for line in said.splitlines() if re.match(r"(?:\S{8,9}|missing)\s+(?![cdg] )\S", line) and ("5" in line[:9] or line.startswith("missing"))][:8]
    if kind == "deb":
        return [line for line in run("dpkg", "--verify", name, seconds=60)[1].splitlines() if " c " not in line][:8]
    return []


def about(target):
    pid = pairs_of([target])[0][0]
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        raise SystemExit("the kernel shows the origin of a program only to its owner") from None
    gone, exe = exe.endswith(" (deleted)"), exe.removesuffix(" (deleted)")
    words = text(f"/proc/{pid}/cmdline").rstrip("\0").split("\0")
    script = next((os.path.join(os.readlink(f"/proc/{pid}/cwd"), w) for w in words[1:3] if not w.startswith("-") and os.path.isfile(os.path.join(os.readlink(f"/proc/{pid}/cwd"), w))), "") if os.path.basename(exe).startswith(tasks.RUNNERS) else ""
    kind, name, version = package(script or exe)
    libraries = sorted({line.split(None, 5)[5].removesuffix(" (deleted)") for line in text(f"/proc/{pid}/maps", 1 << 22).splitlines() if line.endswith(" (deleted)") and re.search(r"\.so[.\d]* ", line)})
    scope, unit = unit_of(group_of(pid))
    fields = tasks.stat_of(pid)[0]
    return {"exe": script or exe, "kind": kind, "package": name, "version": version, "old": gone or bool(libraries), "libraries": [os.path.basename(p) for p in libraries][:6], "damaged": damaged(kind, name) if name else [],
            "unit": unit, "scope": scope, "terminal": fields[4] != "0", "runs": words[:1][0][:200] if words else ""}


def main(words):
    if words[:1] == ["why"] and len(words) < 3 and all(w.isdigit() for w in words[1:]):
        print(json.dumps(why(min(30, int(words[1])) if words[1:] else 6)))
    elif words[:1] == ["prove"] and words[1:]:
        print(json.dumps(prove(words[1:])))
    elif words[:1] == ["about"] and len(words) == 2:
        print(json.dumps(about(words[1])))
    elif words[:1] == ["calls"] and len(words) == 2:
        print(json.dumps(calls(words[1])))
    else:
        raise SystemExit("unknown operation")


if __name__ == "__main__":
    main(sys.argv[1:])
# END stalls.py
