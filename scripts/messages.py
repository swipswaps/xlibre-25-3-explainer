#!/usr/bin/env python3
"""What a computer and its programs say, word for word: the system's journal, what programs write while your desktop runs
them, and the errors and warnings of the X server. tasks.py sends it along with the processes; this file only reads.

  show [NAME] [COUNT]      the newest errors and warnings, alike ones together     (scripts/xlab.sh node messages)

Nothing is translated or shortened, except that a text over 16000 letters is cut and says so. The level is what the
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

import network

FIELDS = "MESSAGE,PRIORITY,SYSLOG_IDENTIFIER,_COMM,_PID,_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT,UNIT,USER_UNIT,COREDUMP_PID,OBJECT_PID"
LEVELS = ("emergency", "alert", "critical", "error", "warning", "notice", "info", "debug")
LONGEST, MOST = 16000, 500  # letters of one message; lines in one go, so that a flood does not make a busy computer busier
BAD, ODD = re.compile(r"error|critical|fatal|fail|segfault|traceback|abort|\(EE\)", re.I), re.compile(r"warn|\(WW\)", re.I)
# A program may say "Error: ..." at the level of an everyday message. Then its words count, and the row says at which level it was sent.
SAYS = re.compile(r"^\W*(?:[\w./-]+: )?(?:(?:fatal|internal|critical) )?(?:error|fatal|panic|traceback|segmentation fault)\b(?!\W*(?:0|none|nil|null|no|false)\b)", re.I)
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
    level, text = whole(f.get("PRIORITY")), cut(whole(f.get("MESSAGE")))
    level = int(level) if level in set("01234567") and level else 6
    sent = level if level in (5, 6) and SAYS.match(text) else 0
    return {"key": key_of(f.get("__CURSOR", line)), "at": at, "last": at, "times": 1, "level": 3 if sent else level, "guess": sent, "source": "journal",
            "who": whole(f.get("SYSLOG_IDENTIFIER") or f.get("_COMM")) or "unknown", "unit": whole(f.get("UNIT") or f.get("USER_UNIT") or f.get("_SYSTEMD_USER_UNIT") or f.get("_SYSTEMD_UNIT")),
            "pid": number(f.get("COREDUMP_PID") or f.get("OBJECT_PID") or f.get("_PID")), "text": text}


def together(rows):
    """What the same sender said again word for word becomes one row with a count."""
    out = {}
    for r in rows:
        same = r["source"], r["who"], r["unit"], r["level"], r["text"]
        old = out.get(same)
        if old:
            old.update(times=old["times"] + r["times"], at=min(old["at"], r["at"]), last=max(old["last"], r["last"]), pid=r["pid"] if r["last"] > old["last"] else old["pid"])
        else:
            out[same] = dict(r)
    return list(out.values())


def gently(*argv):
    """In front of a command that searches the journal: the disk only while nobody else wants it, and the processor last. On 30 Dec 2026 two such searches kept
    the hard disk of Darkhouse busy for 99 % of the time, and everything else there waited for it. Whether this desk had started them was not recorded.
    Ref: https://man7.org/linux/man-pages/man1/ionice.1.html (class 3, idle)"""
    return [*(["ionice", "-c", "3"] if shutil.which("ionice") else []), *(["nice", "-n", "19"] if shutil.which("nice") else []), *argv]


def kernel(run, pattern):
    """What the kernel said since the start, only lines with PATTERN. Its own memory of that needs no disk, but not every system shows it to everybody; else the
    journal of a day. RUN runs a command and gives (code, text)."""
    code, said = run("dmesg")
    if code:
        said = run(*gently("journalctl", "-k", "-q", "--no-pager", "-o", "cat", "-S", "-24h", "-g", pattern))[1]
    return "\n".join(line for line in said.splitlines() if re.search(pattern, line))


# Never "-n N --since DATE": journalctl then goes back until it has N lines, however old they are, and only after that leaves out those from before the date. With
# few that match, it reads the whole journal. On 31 Dec 2026 that kept the disk of Darkhouse busy. Measured with systemd 258 and 600000 lines of which none
# matched: 240373 looks into the journal, and 776 with the date alone. So give only the date, and cut here.
def journal(*more):
    # Without --all a text over 4096 bytes comes as null, and that is every report of a crash.
    return ["journalctl", "-o", "json", "--all", "--no-pager", "--output-fields=" + FIELDS, *more]


class File:
    """A file that a program goes on writing to. Only lines that come from now on: older ones have no time in them."""

    def __init__(self, path):
        self.path, self.rest = path, b""
        try:
            about = os.stat(path)
            self.at, self.id = about.st_size, about.st_ino
        except OSError:
            self.at, self.id = 0, None

    def lines(self):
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
        return lines

    def news(self):
        lines = self.lines()
        now, name = time.time(), os.path.basename(self.path).removesuffix(".log")
        out = []
        for n, line in enumerate(lines):
            text = line.decode("utf-8", "replace").rstrip()
            if text:
                by = SPEAKER.match(text)
                out.append({"key": key_of(self.path, self.id, self.at, n), "at": now, "last": now, "times": 1, "level": 3 if BAD.search(text) else 4 if ODD.search(text) else 6, "guess": 1,
                            "source": self.path, "who": by[1] or name if by else name, "unit": "", "pid": int(by[2]) if by else 0, "text": cut(text)})
        return out


class Events(File):
    """The event log of node-net-watchdog.py. Its lines have times, so the last of the older ones are read too."""

    def __init__(self, path, since):
        super().__init__(path)
        self.since, self.at = since, max(0, self.at - (1 << 18))

    def news(self):
        rows = [r and {"key": key_of(self.path, r["text"]), **r, "text": cut(r["text"])} for r in (network.event(line.decode("utf-8", "replace"), self.path) for line in self.lines())]
        return [r for r in rows if r and r["at"] >= self.since]


def x_server(since=0):
    """The errors and warnings since then in the log of each X server that runs. Its times count from the start of the computer."""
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
                if at < since:
                    continue
                out.append({"key": key_of(path, line), "at": at, "last": at, "times": 1, "level": 3 if found[2] == "EE" else 4, "source": path, "who": "X server", "unit": "", "pid": 0, "text": cut(line)})
    return out


class Said:
    """Everything that is said from SINCE on (seconds since 1970): first the errors and warnings until now, then all as it comes."""

    def __init__(self, since, follow=True):
        now = int(time.time())
        self.since, self.now = max(int(since), now - 86400), now
        self.lines, self.left, self.lock, self.first = collections.deque(), 0, threading.Lock(), True
        folder = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self.folder, self.files = folder + "/xlab", {p: File(p) for p in (os.path.expanduser("~/.xsession-errors"),)}
        watched = network.folder()
        self.events = watched and Events(f"{watched}/{network.EVENTS}", self.since)
        self.proc = None
        self.there = shutil.which("journalctl")
        # The past comes in a thread of its own, the newest first: a large journal on a busy computer takes minutes.
        self.old, self.over = [], threading.Event()
        threading.Thread(target=self.older, daemon=True).start()
        if self.there and follow:
            proc = self.proc = subprocess.Popen(gently(*journal("-f", "--since", f"@{now}", "-n", "all", "-p", "info")), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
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
            with self.lock:
                self.old = [b"journalctl is not installed there, so messages of the system cannot be read"]
            self.over.set()
            return
        with subprocess.Popen(gently(*journal("--since", f"@{self.since}", "--until", f"@{self.now}", "--reverse", "-n", "500", "-p", "warning")), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            for line in proc.stdout:
                with self.lock:
                    self.old.append(line)
        self.over.set()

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
        out = x_server(self.since) if self.first else []
        self.first = False
        for path in glob.glob(self.folder + "/*.log"):
            if not path.endswith("/control.log"):  # the helper's own
                self.files.setdefault(path, File(path))
        with self.lock:
            lines, self.lines, left, self.left = [*self.old[:MOST], *self.lines], collections.deque(), self.left, 0
            del self.old[:MOST]
        out += self.read(lines)
        for file in [*self.files.values(), *filter(None, [self.events])]:
            out += file.news()[-MOST:]
        if left:
            out.append(self.own(4, f"{left} more messages came within 2 seconds than are read here. All of them: journalctl -f"))
        return together(out)


def when(at):
    return time.strftime("%d %b %H:%M:%S", time.localtime(at))


def often(row):
    """'about every 10 s', for what comes again and again."""
    each = (row["last"] - row["at"]) / max(1, row["times"] - 1)
    return f", about every {each:.0f} s" if row["times"] > 4 and 1 <= each < 100 else f", about every {each / 60:.0f} min" if row["times"] > 4 and 100 <= each < 7200 else ""


def tell(row, lines=8):
    print(f"{when(row['last'])}  {LEVELS[row['level']]:<8} {'(sent as ' + LEVELS[row['guess']] + ') ' if row.get('guess', 0) > 1 else ''}{row['who']}{'[' + str(row['pid']) + ']' if row['pid'] else ''}" + (f", {row['unit']}" if row["unit"] and row["unit"] != row["who"] else "")
          + (f"  × {row['times']} since {when(row['at'])}{often(row)}" if row["times"] > 1 else ""))
    text = row["text"].splitlines() or ["(no text)"]
    print("\n".join("    " + t for t in text[:lines]) + (f"\n    [{len(text) - lines} more lines in the app]" if len(text) > lines else ""))


def grouped(rows):
    """Alike ones together, in the order of the newest of each."""
    found = {}
    for r in sorted(rows, key=lambda r: r["last"]):
        name = r["who"], r["level"], alike(r["text"])
        old = found.pop(name, None)
        found[name] = {**r, "times": r["times"] + old["times"], "at": min(old["at"], r["at"])} if old else r
    return list(found.values())


def show(count=6, patience=20):
    """What comes most often and what is newest in the last 24 hours, and who speaks most just now; for a terminal."""
    said, begun = Said(time.time() - 86400, follow=False), time.monotonic()
    said.over.wait(patience)
    rows, more = [], True
    while more:
        more = said.news()
        rows += more
    found = grouped(r for r in rows if r["level"] <= 4)
    if not said.over.is_set():
        first = min((r["at"] for r in rows if r["source"] == "journal"), default=0)
        print(f"[INFO] its journal is slow to read: after {time.monotonic() - begun:.0f} s " + (f"back to {when(first)}" if first else "nothing yet") + ". The app goes on reading")
    elif not found:
        print("no errors or warnings in the last 24 hours that your login may read")
    top = sorted((r for r in found if r["times"] > 4), key=lambda r: -r["times"])[:max(1, count // 2)]
    if top:
        print(f"-- most often, of {len(found)} kinds")
        for r in top:
            tell(r)
    if len(found) > len(top):
        print("-- newest")
    for r in [r for r in found if r not in top][-(count - len(top)):]:
        tell(r)
    if said.there:
        try:
            done = subprocess.run(gently(*journal("--since", "-5min", "-p", "info")), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=patience / 2, check=False)
            loud = sorted(grouped(together(said.read(done.stdout.splitlines()[-3000:]))), key=lambda r: -r["times"])[:3]
            print("-- who speaks most, all levels, last 5 minutes")
            for r in loud:
                tell(r, 2)
        except subprocess.TimeoutExpired:
            print("[INFO] the last 5 minutes could not be read in time")
# END messages.py
