#!/usr/bin/env python3
"""What a computer and its programs say, word for word: the system's journal, what programs write while your desktop runs
them, and the errors and warnings of the X server. tasks.py sends it along with the processes; this file only reads.

  show [NAME] [COUNT]      the newest errors and warnings, alike ones together     (scripts/xlab.sh node messages)

Nothing is translated or shortened, except that a text over 4000 letters is cut and says so. The level is what the
sender gave. Files have no levels: there it is guessed from words like "error", and marked as a guess.
You see what your login may read. On Fedora an administrator (group wheel) may read all; otherwise journalctl says so.
Ref: https://www.freedesktop.org/software/systemd/man/latest/journalctl.html and
     https://www.freedesktop.org/software/systemd/man/latest/systemd.journal-fields.html
"""
import collections
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

FIELDS = "MESSAGE,PRIORITY,SYSLOG_IDENTIFIER,_COMM,_PID,_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT,UNIT,USER_UNIT,COREDUMP_PID,OBJECT_PID"
LEVELS = ("emergency", "alert", "critical", "error", "warning", "notice", "info", "debug")
LONGEST, MOST = 4000, 500  # letters of one message; lines in one go, so that a flood does not make a busy computer busier
BAD, ODD = re.compile(r"error|critical|fatal|fail|segfault|traceback|abort|\(EE\)", re.I), re.compile(r"warn|\(WW\)", re.I)
SPEAKER = re.compile(r"^\((?:process|([\w.-]+)):(\d+)\):")  # GLib: (xfwm4:1234): Gtk-WARNING **: ...


def key_of(*parts):
    return hashlib.blake2s("\0".join(map(str, parts)).encode(), digest_size=9).hexdigest()


def alike(text):
    """The same message with other numbers in it. Used to put messages together, never shown instead of one."""
    return re.sub(r"0x[0-9a-fA-F]+|\b[0-9a-f]{8,}\b|\d+", "#", text)[:300]


def whole(value):
    """journalctl gives text; bytes as a list of numbers where it is not UTF-8; a list where a field occurs twice."""
    if isinstance(value, list):
        return bytes(value).decode("utf-8", "replace") if value and all(isinstance(v, int) for v in value) else "\n".join(map(whole, value))
    return "" if value is None else str(value)


def cut(text):
    return text if len(text) <= LONGEST else f"{text[:LONGEST]} [cut here: {len(text) - LONGEST} more letters]"


def number(value):
    value = whole(value)
    return int(value) if value.isdigit() else 0


def from_journal(line):
    """One line of journalctl -o json, or nothing when it is cut short."""
    try:
        f = json.loads(line)
        at = int(f["__REALTIME_TIMESTAMP"]) / 1e6
    except (ValueError, KeyError, TypeError):
        return None
    level = whole(f.get("PRIORITY"))
    return {"key": key_of(f.get("__CURSOR", line)), "at": at, "last": at, "times": 1, "level": int(level) if level in set("01234567") and level else 6, "source": "journal",
            "who": whole(f.get("SYSLOG_IDENTIFIER") or f.get("_COMM")) or "unknown", "unit": whole(f.get("UNIT") or f.get("USER_UNIT") or f.get("_SYSTEMD_USER_UNIT") or f.get("_SYSTEMD_UNIT")),
            "pid": number(f.get("COREDUMP_PID") or f.get("OBJECT_PID") or f.get("_PID")), "text": cut(whole(f.get("MESSAGE")))}


def together(rows):
    """What the same sender said again word for word becomes one row with a count."""
    out = {}
    for r in rows:
        same = r["source"], r["who"], r["unit"], r["level"], r["text"]
        old = out.get(same)
        if old:
            old.update(times=old["times"] + r["times"], last=max(old["last"], r["last"]), pid=r["pid"])
        else:
            out[same] = dict(r)
    return list(out.values())


def journal(*more):
    return ["journalctl", "-o", "json", "--no-pager", "--output-fields=" + FIELDS, *more]


class File:
    """A file that a program goes on writing to. Only lines that come from now on: older ones have no time in them."""

    def __init__(self, path):
        self.path, self.rest = path, b""
        try:
            about = os.stat(path)
            self.at, self.id = about.st_size, about.st_ino
        except OSError:
            self.at, self.id = 0, None

    def news(self):
        try:
            about = os.stat(self.path)
            if about.st_ino != self.id or about.st_size < self.at:  # a new file with that name
                self.at, self.id, self.rest = 0, about.st_ino, b""
            if about.st_size == self.at:
                return []
            with open(self.path, "rb") as f:
                f.seek(self.at)
                data = self.rest + f.read(1 << 18)
                self.at = f.tell()
        except OSError:
            return []
        *lines, self.rest = data.split(b"\n")
        now, name = time.time(), os.path.basename(self.path).removesuffix(".log")
        out = []
        for n, line in enumerate(lines):
            text = line.decode("utf-8", "replace").rstrip()
            if text:
                by = SPEAKER.match(text)
                out.append({"key": key_of(self.path, self.id, self.at, n), "at": now, "last": now, "times": 1, "level": 3 if BAD.search(text) else 4 if ODD.search(text) else 6, "guess": 1,
                            "source": self.path, "who": by[1] or name if by else name, "unit": "", "pid": int(by[2]) if by else 0, "text": cut(text)})
        return out


def x_server():
    """The errors and warnings in the log of each X server that runs. Its times count from the start of the computer."""
    out = []
    begun = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
    for path in sorted(glob.glob("/var/log/Xorg.*.log") + glob.glob(os.path.expanduser("~/.local/share/xorg/Xorg.*.log"))):
        try:
            if os.path.getmtime(path) < begun:
                continue  # from before the computer was started
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read(1 << 22).splitlines()
        except OSError:
            continue
        for line in lines:
            found = re.match(r"\[\s*(\d+\.\d+)\] \((EE|WW)\) ?(.*)", line)
            if found and not found[3].startswith("warning, (EE) error"):  # that line explains the signs
                at = begun + float(found[1])
                out.append({"key": key_of(path, line), "at": at, "last": at, "times": 1, "level": 3 if found[2] == "EE" else 4, "source": path, "who": "X server", "unit": "", "pid": 0, "text": cut(line)})
    return out


class Said:
    """Everything that is said from SINCE on (seconds since 1970): first the errors and warnings until now, then all as it comes."""

    def __init__(self, since):
        now = int(time.time())
        self.since, self.now = max(int(since), now - 86400), now
        self.lines, self.left, self.lock, self.first = collections.deque(), 0, threading.Lock(), True
        folder = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self.folder, self.files = folder + "/xlab", {p: File(p) for p in (os.path.expanduser("~/.xsession-errors"),)}
        self.proc = None
        self.there = shutil.which("journalctl")
        if self.there:
            proc = self.proc = subprocess.Popen(journal("-f", "--since", f"@{now}", "-n", "all", "-p", "info"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            threading.Thread(target=self.follow, args=(proc,), daemon=True).start()

    def follow(self, proc):
        for line in proc.stdout:
            with self.lock:
                if len(self.lines) < MOST:
                    self.lines.append(line)
                else:
                    self.left += 1
        with self.lock:
            self.lines.append(f"journalctl ended with code {proc.wait()}".encode())

    def older(self):
        if not self.there:
            return [self.own(4, "journalctl is not installed there, so messages of the system cannot be read")]
        done = subprocess.run(journal("--since", f"@{self.since}", "--until", f"@{self.now}", "-n", "2000", "-p", "warning"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        return self.read(done.stdout.splitlines())

    def own(self, level, text):
        now = time.time()
        return {"key": key_of(int(now) // 86400, text), "at": now, "last": now, "times": 1, "level": level, "source": "journalctl", "who": "journalctl", "unit": "", "pid": 0, "text": text}

    def read(self, lines):
        """What is no JSON is said by journalctl itself, for example that you may not read all."""
        lines = list(lines)
        out = [row for row in map(from_journal, (line for line in lines if line.startswith(b"{"))) if row]
        other = [line.decode(errors="replace").strip() for line in lines if not line.startswith((b"{", b"-- "))]
        return [*out, self.own(4, "\n".join(filter(None, other)))] if any(other) else out

    def end(self):
        if self.proc:
            self.proc.terminate()

    def news(self):
        out = [*x_server(), *self.older()] if self.first else []
        self.first = False
        for path in glob.glob(self.folder + "/*.log"):
            if not path.endswith("/control.log"):  # the helper's own
                self.files.setdefault(path, File(path))
        with self.lock:
            lines, self.lines, left, self.left = self.lines, collections.deque(), self.left, 0
        out += self.read(lines)
        for file in self.files.values():
            out += file.news()[-MOST:]
        if left:
            out.append(self.own(4, f"{left} more messages came within 2 seconds than are read here. All of them: journalctl -f"))
        return together(out)


def when(at):
    return time.strftime("%d %b %H:%M:%S", time.localtime(at))


def show(count=6):
    """The newest errors and warnings of the last 24 hours, for a terminal."""
    found = {}
    for r in sorted(Said(time.time() - 86400).news(), key=lambda r: r["last"]):
        if r["level"] <= 4:
            old = found.pop((r["who"], alike(r["text"])), {"times": 0, "at": r["at"]})
            found[r["who"], alike(r["text"])] = {**r, "times": old["times"] + r["times"], "at": min(old["at"], r["at"])}
    if not found:
        print("no errors or warnings in the last 24 hours that your login may read")
    for r in list(found.values())[-count:]:
        print(f"{when(r['last'])}  {LEVELS[r['level']]:<8} {r['who']}{'[' + str(r['pid']) + ']' if r['pid'] else ''}" + (f"  × {r['times']} since {when(r['at'])}" if r["times"] > 1 else ""))
        print("    " + r["text"].replace("\n", "\n    "))
    kinds = collections.Counter({k: r["times"] for k, r in found.items()})
    if len(found) > count:
        print(f"most often, of {len(found)} kinds: " + "; ".join(f"{who} × {n}" for (who, _), n in kinds.most_common(3)))
# END messages.py
