#!/usr/bin/env python3
"""What runs on a computer, and what you can do with it. node_agent.py runs this on another node through ssh; nothing is
installed there and nothing listens. It has exactly the rights of your login: processes of others can be seen, not touched.

  watch [SINCE]               one JSON line every 2 s: the first with everything, then only what changed. "said" holds the
                              messages since then (seconds since 1970): messages.py
  show [COUNT]                the busiest programs as a table, once
  act ACTION PID[:START] ...  end, force, pause, continue, slower, normal, restart, limit25, limit50, limit100 or unlimit

START is the moment when the process began. A number is given to a new process after the old one has ended; with START,
and with a handle of the process instead of its number, never the wrong one is hit.
A table of processes with the graphics card in it, that can be sorted, paused and looked into, is gputaskman's idea.
Ref: https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html and https://man7.org/linux/man-pages/man2/pidfd_open.2.html
"""
import contextlib
import ctypes
import json
import os
import pwd
import re
import select
import shutil
import signal
import subprocess
import sys
import threading
import time

import gpu_use
import links
import messages

EVERY = 2
LOOK = 4  # a process that did not work since the last time is only looked into every so many times
NOISE, PAST = 16, 150  # MB that come and go in every program; how many moments are remembered to see it grow
PAGE, HERTZ = os.sysconf("SC_PAGE_SIZE"), os.sysconf("SC_CLK_TCK")
# A program ends below these: what they start is a program of its own.
STARTERS = {"systemd", "init", "xfce4-session", "xfce4-panel", "xfdesktop", "xfwm4", "gnome-shell", "gnome-session-b", "plasmashell", "kwin_x11", "mate-session", "mate-panel",
            "cinnamon-sessio", "lxqt-session", "lxqt-panel", "openbox", "i3", "lightdm", "gdm-session-wor", "sddm-helper", "sshd", "sshd-session", "login", "dbus-daemon", "dbus-broker-lau",
            "bash", "zsh", "fish", "sh", "tmux: server", "screen", "xfce4-terminal", "gnome-terminal-", "konsole", "xterm", "kitty", "alacritty", "wezterm-gui", "containerd-shim", "docker-init", "tini", "catatonit"}
# Without these your session, the picture or the connection is gone.
NEEDED = {"systemd", "init", "Xorg", "X", "Xwayland", "xfce4-session", "xfwm4", "gnome-shell", "gnome-session-b", "plasmashell", "kwin_x11", "kwin_wayland", "mate-session", "cinnamon", "cinnamon-sessio",
          "lxqt-session", "openbox", "i3", "lightdm", "gdm", "sddm", "sshd", "sshd-session", "dbus-daemon", "dbus-broker", "dbus-broker-lau", "NetworkManager", "wpa_supplicant"}
RUNNERS = ("python", "perl", "ruby", "node", "bash", "sh", "gjs", "java")
SIGNALS = {"end": signal.SIGTERM, "force": signal.SIGKILL, "pause": signal.SIGSTOP, "continue": signal.SIGCONT}
DONE = {"end": "ended", "force": "ended by force", "pause": "paused", "continue": "running again", "slower": "gives way to others now, at the processor and at the disk", "normal": "has normal priority again",
        "restart": "was started again", "limit25": "gets a quarter of one processor at most now", "limit50": "gets half of one processor at most now", "limit100": "gets one processor at most now", "unlimit": "may use all it wants again"}


def small(path):
    """One short file of /proc. Without the layers of open(), which cost more than the kernel's answer."""
    handle = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    try:
        return os.read(handle, 4096)
    finally:
        os.close(handle)


def stat_of(pid, proc="/proc"):
    """The fields of stat after the name, which may hold spaces and brackets itself; and the name."""
    text = small(f"{proc}/{pid}/stat").decode("utf-8", "replace")
    end = text.rindex(")")
    return text[end + 2:].split(), text[text.index("(") + 1:end]


OURS = {"view": "live picture", "trial": "a made-up video", "listen": "sound", "watch": "watches this computer", "windows": "lists the windows", "tasks": "task manager", "stalls": "this look", "audit": "measures"}


def title(comm, words):
    """A name that says more than the 15 letters that the kernel keeps: the whole one, or the script that a language runs."""
    if len(words) > 4 and words[1] == "-c" and "_own=sys.stdin.buffer.read(" in words[2]:  # what nodes.py runs here: it must not hide behind "python3"
        return f"this desk: {OURS.get(words[4], words[4][:20])}"
    first = os.path.basename(words[0].split(" ")[0]) if words else ""
    name = comm
    if len(comm) >= 15:  # "npm exec playwright test" is one word there
        name = first if first.startswith(comm) else words[0][:40] if words and words[0].startswith(comm) else comm
    if comm.startswith(RUNNERS) and len(words) > 1 and not words[1].startswith("-"):
        name = f"{os.path.basename(words[1])} ({comm})"
    return name


class Table:
    def __init__(self, proc="/proc"):
        self.proc, self.fixed, self.ticks, self.when, self.whole = proc, {}, {}, None, None
        self.gpu, self.card, self.names = gpu_use.Use(proc), gpu_use.Card(), {}
        self.past, self.drawn = {}, None
        self.held, self.turn = {}, 0
        self.above = set()  # this program and what started it
        pid = os.getpid()
        while pid > 1:
            self.above.add(pid)
            try:
                pid = int(stat_of(pid)[0][1])
            except (OSError, ValueError):
                break

    def user(self, uid):
        if uid not in self.names:
            try:
                self.names[uid] = pwd.getpwuid(uid).pw_name
            except KeyError:
                self.names[uid] = str(uid)
        return self.names[uid]

    def about(self, pid, start, comm):
        """What does not change while a process lives. A program that replaces itself with another has a new name."""
        old = self.fixed.get(pid)
        if old and old["start"] == start and old["comm"] == comm:
            return old
        try:
            with open(f"{self.proc}/{pid}/cmdline", encoding="utf-8", errors="replace") as f:
                words = f.read().rstrip("\0").split("\0")
            uid = os.stat(f"{self.proc}/{pid}").st_uid
        except OSError:
            return None
        self.fixed[pid] = {"pid": pid, "start": start, "comm": comm, "name": "this task manager" if pid == os.getpid() else title(comm, words if words[0] else []), "command": " ".join(words)[:400],
                           "program": "" if comm.startswith(RUNNERS) else os.path.basename(words[0].split(" ")[0]), "user": self.user(uid),
                           "mine": uid == os.getuid() or os.getuid() == 0, "needed": comm in NEEDED or pid in self.above}
        return self.fixed[pid]

    def read(self):
        rows, now, spent, held, quiet = {}, time.monotonic(), {}, {}, set()
        self.turn += 1
        for pid in map(int, filter(str.isdigit, os.listdir(self.proc))):
            try:
                f, comm = stat_of(pid, self.proc)
                start, work, old = int(f[19]), int(f[11]) + int(f[12]), self.ticks.get(pid)
                # Who did not work cannot have opened or taken much either (a tick is 1/100 s, so look again now and then).
                if old == (start, work) and (pid + self.turn) % LOOK and pid in self.held:
                    held[pid] = self.held[pid]
                    quiet.add(pid)
                else:
                    held[pid] = tuple(map(int, small(f"{self.proc}/{pid}/statm").split()[1:3]))
            except (OSError, ValueError):
                continue  # it has just ended
            parent = int(f[1])
            if pid == 2 or parent == 2:  # parts of the kernel
                continue
            about = self.about(pid, start, comm)
            if not about:
                continue
            spent[pid] = start, work
            cpu = (spent[pid][1] - old[1]) * 100 / HERTZ / (now - self.when) if old and old[0] == start else 0.0 if not self.when else spent[pid][1] * 100 / HERTZ / max(now - self.when, 0.1)
            # Memory of its own: pages that are also in files or in other processes would count many times.
            rows[pid] = {**about, "parent": parent, "state": f[0], "nice": int(f[16]), "threads": int(f[17]), "cpu": round(max(0.0, cpu), 1), "mem": max(0, held[pid][0] - held[pid][1]) * PAGE >> 20}
        self.fixed = {p: v for p, v in self.fixed.items() if p in rows}
        self.ticks, self.when, self.held = spent, now, held
        for pid, row in rows.items():
            top = pid
            while rows[top]["parent"] > 1 and rows.get(rows[top]["parent"]) and rows[rows[top]["parent"]]["comm"] not in STARTERS:
                top = rows[top]["parent"]
            row["group"] = top
        use, unknown = self.gpu.sample({p: r["start"] for p, r in rows.items()}, {p: r["group"] for p, r in rows.items()}, quiet), self.gpu.hidden()
        for pid, row in rows.items():
            mine = use.get(pid)
            load = mine and mine["load"]
            # -1: not known. That is not the same as 0.
            row["gpu"] = -1 if pid in unknown or mine and load is None else round(max(load.values(), default=0.0), 1) if mine else 0
            row["engines"] = {k: round(v, 1) for k, v in load.items() if v >= 0.1} if load else {}
            row["gmem"] = -1 if pid in unknown or mine and mine["bytes"] is None else mine["bytes"] >> 20 if mine else 0
            row["exact"] = not mine or mine["exact"]
            row["grew"] = 0
        known = [r["gpu"] for r in rows.values() if r["gpu"] >= 0]
        self.drawn = round(min(100, sum(known)), 1) if use and any(v["load"] is not None for v in use.values()) else None
        self.grown(rows, now)
        return rows

    def grown(self, rows, now):
        """Which programs take more and more memory, all their processes together: MB, and in how many seconds."""
        sums, past = {}, {}
        for row in rows.values():
            sums[row["group"]] = sums.get(row["group"], 0) + row["mem"]
        for top, held in sums.items():
            key = top, rows[top]["start"]
            line = past[key] = [*self.past.get(key, [])[1 - PAST:], (now, held)]
            if held - line[0][1] >= NOISE:
                found = gpu_use.growth(line)
                if found and found[0] >= NOISE:
                    rows[top]["grew"] = [found[0], round(found[1])]
        self.past = past

    def all(self):
        """The computer as a whole."""
        with open(self.proc + "/stat") as f:
            ticks = list(map(int, f.readline().split()[1:9]))
            begun = next((int(line.split()[1]) for line in f if line.startswith("btime ")), 0)
        old, self.whole = self.whole, ticks
        passed = sum(ticks) - sum(old) if old else 0
        cpu = 100 * (1 - (ticks[3] + ticks[4] - old[3] - old[4]) / passed) if passed > 0 else 0
        memory = {}
        with open(self.proc + "/meminfo") as f:
            for line in f:
                key, _, value = line.partition(":")
                memory[key] = int(value.split()[0]) >> 10
        card = self.card.now()
        if card:
            card["yours"] = self.drawn  # what is known of the programs that you may look into: at least this much
        return {"begun": begun, "hertz": HERTZ, "cpu": round(max(0, cpu)), "cores": os.cpu_count(), "load": round(os.getloadavg()[0], 1), "used": memory["MemTotal"] - memory["MemAvailable"], "total": memory["MemTotal"],
                "swap": memory["SwapTotal"] - memory["SwapFree"], "gpu": card, "waits": pressure(self.proc)}


def news(old, rows):
    """What the page does not have yet: whole rows of new ones, changed fields of the others, and who is gone."""
    fresh = [r for p, r in rows.items() if p not in old or old[p]["start"] != r["start"] or old[p]["comm"] != r["comm"]]
    known = {r["pid"] for r in fresh}
    changed = [{"pid": p, **{k: v for k, v in r.items() if old[p][k] != v}} for p, r in rows.items() if p not in known and old[p] != r]
    return {"new": fresh, "set": changed, "gone": [p for p in old if p not in rows]}


def watch(since=0):
    def leave(*_):
        said.end()
        os._exit(0)

    def ended():
        while sys.stdin.buffer.read(4096):  # the connection is gone when this ends
            pass
        leave()
    table, old, said = Table(), {}, messages.Said(since)
    signal.signal(signal.SIGTERM, leave)
    threading.Thread(target=ended, daemon=True).start()
    table.all()
    table.read()  # load is a difference between two moments
    talk, turn, net = links.Links(), 0, {}
    time.sleep(0.5)
    while True:
        begun = time.monotonic()
        rows = table.read()
        if turn % 2 == 0:  # every 4 s
            try:
                net = {"net": talk.now(table.gpu.owners())}
            except (OSError, subprocess.SubprocessError) as exc:
                net = {"net": {"why": str(exc), "near": [], "far": []}}
        turn += 1
        print(json.dumps({"all": table.all(), **news(old, rows), "said": said.news(), **net}, separators=(",", ":")), flush=True)
        old, net = rows, {}
        took = time.monotonic() - begun
        time.sleep(max(EVERY - took, took * 9))  # at most a tenth of one processor


def begun_at(pid):
    try:
        return int(stat_of(pid)[0][19])
    except (OSError, ValueError):
        return None


def parts_of(pids):
    """The other processes of these programs, held so that their numbers cannot come to mean something else. Only those that run the
    same file, and the same script: what a program has opened, such as a browser from a file manager, is not a part of it."""
    rows, out = Table().read(), []

    def runs(pid):
        try:
            return os.readlink(f"/proc/{pid}/exe")
        except OSError:
            return None
    for r in rows.values():
        first = rows.get(r["group"])
        if r["group"] in pids and r["pid"] not in pids and r["mine"] and runs(r["pid"]) and runs(r["pid"]) == runs(r["group"]) and (r["name"] == first["name"] or "(" not in first["name"]):
            try:
                handle = os.pidfd_open(r["pid"])
            except OSError:
                continue
            if begun_at(r["pid"]) == r["start"]:
                out.append(handle)
            else:
                os.close(handle)
    return out


def in_terminal(pids):
    """Does one of them read the keys of a terminal now? Its shell notices when it is stopped with a signal, takes the terminal back, and
    after that it stops at the next key until somebody types fg. Ref: https://www.gnu.org/software/bash/manual/html_node/Job-Control-Basics.html"""
    for pid in pids:
        with contextlib.suppress(OSError, ValueError):
            f = stat_of(pid)[0]
            if f[4] != "0" and f[2] == f[5]:
                return True
    return False


def scope_of(rows, *more):
    """A group of their own for the processes of one program, made by the systemd that runs as you. The one that they are in, if it was made
    here before. Gives its name, and what systemd said when it did not work."""
    unit = place_of(rows[0]["pid"]).rsplit("/", 1)[-1]
    if unit.startswith("xlab-limit-"):
        return unit, ""
    unit, pids = f"xlab-limit-{rows[0]['pid']}-{rows[0]['start']}.scope", [str(r["pid"]) for r in rows]
    code, said = bus("busctl", "--user", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", "StartTransientUnit", "ssa(sv)a(sa(sv))", unit, "fail", str(2 + len(more) // 3),
                     "Description", "s", f"{rows[0]['name']}, held by the control desk", "PIDs", "au", str(len(pids)), *pids, *more, "0")
    for _ in range(20 if not code else 0):  # systemd does it a moment later
        if place_of(rows[0]["pid"]).endswith(unit):
            return unit, ""
        time.sleep(0.1)
    return unit, said[-300:] or "it did not say why"


def frozen(pid, folder="/sys/fs/cgroup"):
    """The group in which this process is held, or nothing."""
    place = place_of(pid)
    with contextlib.suppress(OSError):
        if "/xlab-limit-" in place and small(f"{folder}{place}/cgroup.freeze").strip() == b"1":
            return place.rsplit("/", 1)[-1]
    return ""


def freeze(rows):
    """Hold a program without a signal, so that its shell does not notice. Only force can end it then; everything else waits.
    Ref: https://docs.kernel.org/admin-guide/cgroup-v2.html (cgroup.freeze) and
    https://www.freedesktop.org/software/systemd/man/latest/systemctl.html (freeze)"""
    unit, bad = scope_of(rows)
    if not bad:
        code, bad = bus("systemctl", "--user", "freeze", unit)
        if not code and frozen(rows[0]["pid"]):
            return unit
        thaw([rows[0]["pid"]])
    raise SystemExit(f"{rows[0]['name']} runs in a terminal. A pause with a signal would take that terminal away from it, and the way without one does not work here: {bad or 'the kernel did not do it'}")


def thaw(pids):
    for unit in {frozen(p) for p in pids} - {""}:
        bus("systemctl", "--user", "thaw", unit)


def ask_to_end(handle):
    """A paused one would never hear it, so it is told to go on as well. By then it can have ended: that is what was asked for, and no
    error. Until 30 Dec 2026 that counted as "has ended already", in 4 of 25 tries, and its other processes stayed."""
    signal.pidfd_send_signal(handle, signal.SIGTERM)
    with contextlib.suppress(OSError):
        signal.pidfd_send_signal(handle, signal.SIGCONT)


def gone(handles, seconds):
    """Wait for them, and say which are still there. A handle can be read when its process has ended."""
    until, left = time.monotonic() + seconds, list(handles)
    while left and time.monotonic() < until:
        for handle in select.select(left, [], [], max(0, until - time.monotonic()))[0]:
            left.remove(handle)
            os.close(handle)
    return left


def others_too(parts):
    """The first process of a program ends the others itself. When it has ended and some go on all the same, they are asked as well:
    otherwise ending would leave the load there, and starting again would double it."""
    left = gone(parts, 3)
    for handle in left:
        with contextlib.suppress(OSError):
            ask_to_end(handle)
    still = gone(left, 3)
    for handle in still:
        os.close(handle)
    return (f". {len(left)} of its processes had to be asked as well" if left else "") + (f", and {len(still)} of them are still there. If they stay: Force" if still else "")


def act(action, targets):
    """Do it with each of them, and say what came of it. Raises SystemExit when nothing was done."""
    if action not in DONE or not targets:
        raise SystemExit("unknown action")
    pairs = [(int(p), int(s) if s else None) for p, _, s in (t.partition(":") for t in targets)]
    if action == "restart" or "limit" in action:
        return restart(pairs) if action == "restart" else limit(pairs, int(action[5:]) if action[5:].isdigit() else 0)
    if action == "pause" and in_terminal([p for p, _ in pairs]):
        rows = yours(pairs, "paused")
        freeze(rows)
        return f"{rows[0]['name']}: {DONE['pause']}"
    if action in ("continue", "end"):  # one that is held hears nothing
        thaw([p for p, start in pairs if start is None or begun_at(p) == start])
    held, bad = [], []
    parts = parts_of({p for p, _ in pairs}) if action == "end" else []
    for pid, start in pairs:
        if pid < 2:
            raise SystemExit("process 1 runs the whole computer")
        try:
            handle = os.pidfd_open(pid)  # from here on the number cannot come to mean another process
        except OSError:
            bad.append(f"{pid} has ended already")
            continue
        if start is not None and begun_at(pid) != start:
            os.close(handle)
            bad.append(f"{pid} has ended already")
            continue
        try:
            name = stat_of(pid)[1]
            if action in SIGNALS:
                if action == "end":
                    ask_to_end(handle)
                else:
                    signal.pidfd_send_signal(handle, SIGNALS[action])
            else:
                for thread in os.listdir(f"/proc/{pid}/task"):
                    disk_turn(int(thread), action == "slower")
                for thread in os.listdir(f"/proc/{pid}/task"):
                    os.setpriority(os.PRIO_PROCESS, int(thread), 10 if action == "slower" else 0)
            held.append((pid, name, handle))
        except PermissionError:
            os.close(handle)
            bad.append(f"{pid} may only get out of the way: going back to normal needs an administrator" if action == "normal" else
                       f"{pid} belongs to {pwd.getpwuid(os.stat(f'/proc/{pid}').st_uid).pw_name}, not to you. An administrator can, in a terminal: sudo kill {pid}")
        except OSError:
            os.close(handle)
            bad.append(f"{pid} has ended already")
    if not held:
        raise SystemExit("; ".join(dict.fromkeys(bad))[:400])
    names = ", ".join(dict.fromkeys(n for _, n, _ in held))[:80]
    if action not in ("end", "force"):
        return f"{names}: {DONE[action]}"
    left = gone([h for *_, h in held], 4)
    if left:
        return f"{', '.join(dict.fromkeys(n for _, n, h in held if h in left))[:80]}: still there. It may ask you to save something, or needs more time. If not: Force"
    return f"{names}: {DONE[action]}{others_too(parts)}"


def disk_turn(thread, last):
    """Its turn at the disk: only when nobody else wants it, or as usual. Not every disk is set up to listen to that; hard disks and
    slower SSDs on Fedora are. Ref: https://man7.org/linux/man-pages/man2/ioprio_set.2.html"""
    number = {"x86_64": 251, "aarch64": 30}.get(os.uname().machine)
    if number:
        ctypes.CDLL(None, use_errno=True).syscall(number, 1, thread, 3 << 13 if last else 0)


def bus(*words):
    """One question to the systemd that runs as you."""
    env = {**os.environ, "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"}
    try:
        done = subprocess.run(words, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def place_of(pid):
    try:
        return next((line.split("::", 1)[1] for line in small(f"/proc/{pid}/cgroup").decode().splitlines() if line.startswith("0::")), "")
    except OSError:
        return ""


def yours(pairs, action):
    """Those that still run, all of them yours and none that your session needs."""
    table = Table()
    rows, out = table.read(), []
    for pid, start in pairs:
        row = rows.get(pid)
        if row and (start is None or row["start"] == start):
            if not row["mine"]:
                raise SystemExit(f"{row['name']} belongs to {row['user']}, not to you")
            if row["needed"]:
                raise SystemExit(f"{row['name']} keeps your session or the connection to it running, so it is not {action}")
            out.append(row)
    if not out:
        raise SystemExit("it has ended already")
    return out


def limit(pairs, percent, folder="/sys/fs/cgroup"):
    """No more than so much of one processor, or no limit any more. Unlike a lower priority it can be taken back without an
    administrator, and it also holds for what the program starts later. The systemd that runs as you puts the running processes
    into a scope of their own. Whether the kernel obeys is read back, not assumed.
    Ref: https://systemd.io/CONTROL_GROUP_INTERFACE (PIDs of a scope) and
    https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html (CPUQuota)"""
    rows = yours(pairs, "limited")
    name, place = rows[0]["name"], place_of(rows[0]["pid"])
    unit = place.rsplit("/", 1)[-1]
    if not unit.startswith("xlab-limit-"):
        if not percent:
            return f"{name}: has no limit that was given here"
        unit, said = scope_of(rows, "CPUQuotaPerSecUSec", "t", str(percent * 10000))
        code = bool(said)
    else:
        code, said = bus("systemctl", "--user", "set-property", "--runtime", unit, f"CPUQuota={percent}%" if percent else "CPUQuota=")
    if code:
        raise SystemExit(f"{name}: no limit is possible here. systemd says: {said[-300:]}")
    now = ""
    for _ in range(20):  # systemd does it a moment later
        time.sleep(0.1)
        place = place_of(rows[0]["pid"])
        try:
            now = small(f"{folder}{place}/cpu.max").decode().split()[0]
        except (OSError, IndexError):
            now = ""
        if place.endswith(unit) and (now != "max" and now if percent else now in ("", "max")):
            return f"{name}: {DONE[f'limit{percent}' if percent else 'unlimit']}"
    raise SystemExit(f"{name}: systemd took the order, but the kernel does not limit it (cpu.max says {now or 'nothing'}). Pause it, or let others go first")


def service_of(pid):
    """The service whose main process this is, or nothing. Others can run inside a service too, such as what a desktop has started for
    you: then starting that service again would end everything in it. Until 30 Dec 2026 it was taken for the service itself.
    Ref: https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.systemd1.html (MainPID)"""
    place = place_of(pid)
    unit = place.rsplit("/", 1)[-1]
    if not unit.endswith(".service") or unit.startswith("user@"):
        return ""
    code, said = bus("systemctl", *(["--user"] if "/user@" in place else []), "show", "--property=MainPID", "--value", unit)
    if code:
        raise SystemExit(f"it runs inside the service {unit}, and whether it is that service is not known: {said[-200:]}")
    return unit if said == str(pid) else ""


def restart(pairs):
    """End a program the way it is meant to end, and start it again with the same words, folder and settings."""
    rows = yours(pairs, "started again")
    top = rows[0]
    pid, name = top["pid"], top["name"]
    if unit := service_of(pid):
        code, said = bus("systemctl", "--user", "restart", unit) if "/user@" in place_of(pid) else (1, f"it is a service of the system. An administrator can, in a terminal: sudo systemctl restart {unit}")
        if code:
            raise SystemExit(f"{name}: {said[-300:]}")
        return f"{name}: the service {unit} was started again"
    if stat_of(pid)[0][4] != "0":
        raise SystemExit(f"{name} runs in a terminal, and would come back without one. End it, and start it again in that terminal")
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            words = [os.fsdecode(w) for w in f.read().rstrip(b"\0").split(b"\0")]
        with open(f"/proc/{pid}/environ", "rb") as f:
            env = {os.fsdecode(k): os.fsdecode(v) for k, _, v in (e.partition(b"=") for e in f.read().split(b"\0")) if k}
        folder, exe = os.readlink(f"/proc/{pid}/cwd"), os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")
    except OSError as exc:
        raise SystemExit(f"{name}: how it was started cannot be read: {exc.strerror}") from None
    if len(words) == 1 and " " in words[0]:  # it wrote its own title there
        words = [exe]
    program = shutil.which(words[0], path=env.get("PATH")) or (exe if os.access(exe, os.X_OK) else "")
    if not program:
        raise SystemExit(f"{name}: its program {exe} is not there any more, so it was not ended")
    thaw([pid])
    handle, parts = os.pidfd_open(pid), parts_of({pid})
    ask_to_end(handle)
    if not select.select([handle], [], [], 12)[0]:
        raise SystemExit(f"{name}: still there after 12 s. It may ask you to save something. Answer it, then start it again")
    asked = others_too(parts)
    new = subprocess.Popen(words, executable=program, env=env, cwd=folder if os.path.isdir(folder) else os.path.expanduser("~"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        code = new.wait(3)
    except subprocess.TimeoutExpired:
        code = 0
    if code:
        raise SystemExit(f"{name}: it ended, but starting it again failed with code {code}: {' '.join(words)[:200]}")
    return f"{name}: {DONE['restart']}{asked}"


def pressure(proc="/proc"):
    """In how much of the last 10 s something waited for a processor, the disk, memory."""
    out = {}
    for kind in ("cpu", "io", "memory"):
        try:
            found = re.search(rb"^some avg10=([\d.]+)", small(f"{proc}/pressure/{kind}"), re.M)
            out[kind] = round(float(found[1])) if found else 0
        except OSError:
            pass
    return out


def show(count=25):
    """The busiest programs as text, for a terminal."""
    table = Table()
    table.all()
    table.read()
    time.sleep(1)
    rows, whole, groups = table.read(), table.all(), {}
    for r in rows.values():
        g = groups.setdefault(r["group"], {"cpu": 0, "mem": 0, "gpu": 0, "n": 0})
        g["cpu"], g["mem"], g["n"] = g["cpu"] + r["cpu"], g["mem"] + r["mem"], g["n"] + 1
        g["gpu"] = -1 if -1 in (g["gpu"], r["gpu"]) else g["gpu"] + r["gpu"]
    card = whole["gpu"] or {"driver": "none that can be read"}
    print(f"processors {whole['cpu']} % of {whole['cores']}, load {whole['load']}, memory {whole['used']} of {whole['total']} MB, graphics card "
          + ", ".join([card["driver"], *(f"{word} {card[k]} {unit}" for k, word, unit in (("busy", "busy", "%"), ("awake", "awake", "%"), ("mhz", "at", "MHz")) if card.get(k) is not None)]))
    if card.get("plain"):
        print("    that is no driver for the graphics card: the processor draws everything itself. " + (card["why"] or "Why is not known"))
    print(f"{'PID':>8} {'CPU %':>7} {'MB':>7} {'GPU %':>6} {'parts':>5}  {'user':<10} program")
    for pid, g in sorted(groups.items(), key=lambda i: (-i[1]["cpu"], -i[1]["mem"]))[:count]:
        print(f"{pid:>8} {g['cpu']:>7.1f} {g['mem']:>7} {'?' if g['gpu'] < 0 else round(g['gpu']):>6} {g['n']:>5}  {rows[pid]['user']:<10} {rows[pid]['name']}")


def cost(times=5):
    """What one look at this computer costs it, part by part: milliseconds of one processor. The parts are those of watch()."""
    table, talk, spent = Table(), links.Links(), {}
    table.all()
    table.read()
    for n in range(times):
        time.sleep(1)
        for name, part in (("processes, memory and graphics card", table.read), ("the computer as a whole", table.all), ("connections", lambda: talk.now(table.gpu.owners()))):
            begun = time.process_time()
            rows = part()
            spent[name] = spent.get(name, 0) + time.process_time() - begun
            count = len(rows) if name.startswith("processes") else count
    for name, seconds in spent.items():
        print(f"{seconds / times * 1000:7.1f} ms  {name}" + (f", {count} processes" if name.startswith("processes") else ""))
    first, whole, talks = (s / times * 1000 for s in spent.values())
    print(f"{(first + whole) / EVERY / 10 + talks / EVERY / 20:7.1f} %   of one processor while the task manager is open")


def main(words):
    if words[:1] == ["watch"] and all(w.isdigit() for w in words[1:]):
        watch(*map(int, words[1:2]))
    elif words[:1] == ["show"] and all(w.isdigit() for w in words[1:]):
        show(*map(int, words[1:2]))
    elif words == ["cost"]:
        cost()
    elif words[:1] == ["act"] and len(words) > 2:
        print(act(words[1], words[2:]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
# END tasks.py
