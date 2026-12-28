#!/usr/bin/env python3
"""The memory of the task manager: what ran on each node, how busy it was, and what was said there. One SQLite file on this
computer, data/history.db, that only you can read. Git ignores it, and it is never sent anywhere: messages can hold names,
addresses or parts of commands. After 7 days, or when it is too large, the oldest goes.

As in gputaskman's record: one whole record in each interval, a late one is not made up for, and unknown is empty, not 0.
Ref: https://github.com/shanselman/gputaskman (src/gputaskman/record.py) and https://www.sqlite.org/wal.html
"""
import collections
import contextlib
import os
import pathlib
import re
import sqlite3
import threading
import time

import messages

FILE = pathlib.Path(os.environ.get("XLAB_HISTORY") or pathlib.Path(__file__).resolve().parent.parent / "data/history.db")
EVERY, KEEP, LARGEST = 10, 7 * 86400, 300 << 20  # seconds between two records; seconds; bytes
QUIET = 60  # a connection that carries nothing is only recorded this often
SETTLED = 10  # seconds a program must live before its start and end are worth a line
TABLES = """
CREATE TABLE IF NOT EXISTS setting(name TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS health(node TEXT, at INTEGER, cpu REAL, peak REAL, mem REAL, used INTEGER, total INTEGER, swap INTEGER, load REAL, cores INTEGER, gpu REAL, PRIMARY KEY(node, at)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS program(id INTEGER PRIMARY KEY, node TEXT, pid INTEGER, start INTEGER, name TEXT, command TEXT, user TEXT, UNIQUE(node, pid, start, name));
CREATE TABLE IF NOT EXISTS sample(node TEXT, at INTEGER, program INTEGER, cpu REAL, mem INTEGER, gpu REAL, parts INTEGER, PRIMARY KEY(node, at, program)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS message(id INTEGER PRIMARY KEY, node TEXT, key TEXT, at REAL, last REAL, times INTEGER, level INTEGER, guess INTEGER, source TEXT, who TEXT, unit TEXT, pid INTEGER, program TEXT, run TEXT, text TEXT, alike TEXT, UNIQUE(node, key));
CREATE TABLE IF NOT EXISTS link(at INTEGER, node TEXT, name TEXT, run TEXT, other TEXT, oname TEXT, orun TEXT, port INTEGER, up REAL, down REAL, rtt REAL, again INTEGER, n INTEGER, PRIMARY KEY(at, node, run, name, other, orun, oname, port)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS hour(node TEXT, at INTEGER, program INTEGER, cpu REAL, peak REAL, mem INTEGER, PRIMARY KEY(node, at, program)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS way(node TEXT, key TEXT, at INTEGER, sent INTEGER, got INTEGER, ms REAL, used INTEGER, proof INTEGER, PRIMARY KEY(node, key, at)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS card(node TEXT, card TEXT, at INTEGER, step INTEGER, state TEXT, signal INTEGER, again INTEGER, PRIMARY KEY(node, card, at)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS message_time ON message(last);
"""


class History:
    def __init__(self, file=FILE):
        self.file, self.lock, self.nodes, self.ids, self.trouble, self.tidied = pathlib.Path(file), threading.RLock(), {}, {}, "", 0.0
        self.quiet = 0.0
        self.file.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(self.file, os.O_CREAT | os.O_RDWR, 0o600))  # SQLite gives its other files the same rights
        os.chmod(self.file, 0o600)
        self.db = sqlite3.connect(self.file, check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(TABLES)
        # Another connection for questions: a long one then does not hold up what is being recorded.
        self.reader, self.asking = sqlite3.connect(self.file, check_same_thread=False, timeout=10), threading.Lock()
        self.reader.row_factory = sqlite3.Row

    def ask(self, text, *values):
        with self.asking:
            return [dict(r) for r in self.reader.execute(text, values)]

    def setting(self, name, value=None):
        with self.lock, self.db:
            if value is not None:
                self.db.execute("INSERT OR REPLACE INTO setting VALUES (?, ?)", (name, value))
            row = self.db.execute("SELECT value FROM setting WHERE name = ?", (name,)).fetchone()
        return row[0] if row else ""

    def since(self, node):
        """From when on messages of this node are missing here. Until 28 Dec 2026 texts over 4096 bytes came without their
        words, so once for each node the errors and warnings of the last day are read again."""
        if not self.setting("whole texts of " + node):
            with self.lock, self.db:
                self.db.execute("DELETE FROM message WHERE node = ? AND source = 'journal' AND level <= 4", (node,))
            self.setting("whole texts of " + node, "yes")
            return 0
        row = self.ask("SELECT max(last) AS last FROM message WHERE node = ? AND source = 'journal'", node)[0]
        return int(row["last"] or 0)

    # ---- writing

    def add(self, node, news, rows, now=None):
        """One line of tasks.py, and all processes of that node after it."""
        now = now or time.time()
        try:
            with self.lock, self.db:
                self.write(node, news, rows, now)
            self.trouble = ""
        except (sqlite3.Error, OSError) as exc:  # a full disk must not end the task manager
            if str(exc) != self.trouble:
                print("history cannot be written:", exc, flush=True)
            self.trouble = str(exc)

    def write(self, node, news, rows, now):
        me = self.nodes.setdefault(node, {"due": 0.0, "cpu": [], "tops": {}, "busy": collections.defaultdict(list)})
        if news.get("said"):
            self.say(node, news["said"], rows, news["all"])
        groups = {}
        for r in rows.values():
            groups.setdefault(r["group"], []).append(r)
        tops = {(pid, (rows.get(pid) or g[0])["start"]): (rows.get(pid) or g[0], g) for pid, g in groups.items()}
        for key, (top, _) in tops.items():
            old = me["tops"].get(key)
            if not old:
                me["tops"][key] = {"name": top["name"], "command": top["command"], "seen": now, "told": not me["due"]}  # what ran before is no news
            elif not old["told"] and now - old["seen"] >= SETTLED:
                old["told"] = True
                self.note(node, old["seen"], "started", top["name"], key[0], f"{top['name']} started: {top['command'] or top['name']}")
        for key in [k for k in me["tops"] if k not in tops]:
            old = me["tops"].pop(key)
            if old["told"]:
                self.note(node, now, "ended", old["name"], key[0], f"{old['name']} ended")
        for key, (_, group) in tops.items():
            me["busy"][key].append(sum(r["cpu"] for r in group))
        me["cpu"].append(news["all"]["cpu"])
        if now < me["due"]:
            return
        me["due"] = max(me["due"] + EVERY, now + EVERY / 2)
        self.record(node, me, news["all"], tops, int(now))
        me["cpu"], me["busy"] = [], collections.defaultdict(list)
        if now - self.tidied > 600:
            self.tidied = now
            self.tidy(now)

    def record(self, node, me, whole, tops, at):
        card = whole.get("gpu") or {}
        self.db.execute("INSERT OR REPLACE INTO health VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (node, at, round(sum(me["cpu"]) / len(me["cpu"]), 1), max(me["cpu"]), round(100 * whole["used"] / max(1, whole["total"]), 1), whole["used"], whole["total"], whole["swap"], whole["load"], whole["cores"],
                         card["busy"] if card.get("busy") is not None else card.get("awake")))
        for key, (top, group) in tops.items():
            busy, mem = me["busy"][key], sum(r["mem"] for r in group)
            cpu = sum(busy) / max(1, len(busy))
            if cpu < 0.5 and mem < 40:
                continue
            name = (node, *key, top["name"])
            if name not in self.ids:
                self.db.execute("INSERT OR IGNORE INTO program(node, pid, start, name, command, user) VALUES (?,?,?,?,?,?)", (*name, top["command"], top["user"]))
                self.ids[name] = self.db.execute("SELECT id FROM program WHERE (node, pid, start, name) = (?,?,?,?)", name).fetchone()[0]
            known = [r["gpu"] for r in group if r["gpu"] >= 0]
            gpu = sum(known) if known and (sum(known) or len(known) == len(group)) else None
            self.db.execute("INSERT OR REPLACE INTO sample VALUES (?,?,?,?,?,?,?)", (node, at, self.ids[name], round(cpu, 1), mem, gpu, len(group)))

    def connect(self, at, found):
        """Who talked to whom, as Feeds.links() says."""
        every, self.quiet = at - self.quiet >= QUIET, at if at - self.quiet >= QUIET else self.quiet
        found = [r for r in found if every or r["up"] + r["down"] > 0]
        with contextlib.suppress(sqlite3.Error), self.lock, self.db:
            self.db.executemany("INSERT OR REPLACE INTO link VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                [(int(at), r["node"], r["name"], r["run"], r["other"], r["oname"], r["orun"], r["port"], r["up"], r["down"], r["rtt"], r["again"], r["n"]) for r in found])

    def say(self, node, said, rows, whole=None):
        for m in said:
            row = rows.get(m["pid"])
            if row and whole and whole.get("begun") and m["last"] < whole["begun"] + row["start"] / whole["hertz"] - 2:
                row = None  # the number belonged to an earlier process then
            top = (rows.get(row["group"]) or row) if row else None
            self.db.execute("INSERT OR IGNORE INTO message(node, key, at, last, times, level, guess, source, who, unit, pid, program, run, text, alike) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (node, m["key"], m["at"], m["last"], m["times"], m["level"], m.get("guess", 0), m["source"], m["who"], m["unit"], m["pid"], top["name"] if top else "", f"{top['pid']}:{top['start']}" if top else "", m["text"], m["who"] + " " + messages.alike(m["text"])))

    def note(self, node, at, kind, program, pid, text, level=6):
        """What the task manager itself saw or did. The source says so, since these are not words of a program."""
        self.say(node, [{"key": messages.key_of(node, at, kind, pid, text), "at": at, "last": at, "times": 1, "level": level, "source": "task manager", "who": program, "unit": "", "pid": pid, "text": text}], {pid: {"group": pid, "pid": pid, "start": 0, "name": program}})

    def tell(self, *words, **more):
        with contextlib.suppress(sqlite3.Error), self.lock, self.db:
            self.note(*words, **more)

    def ways(self, rows, at=None):
        """What the pings of a minute said: (node, way, sent, got, ms, used)."""
        self.many("INSERT OR REPLACE INTO way VALUES (?,?,?,?,?,?,?,NULL)", [(node, key, int(at or time.time()), sent, got, ms, used) for node, key, sent, got, ms, used in rows])

    def proofs(self, node, rows, used):
        """What real sign-ins said. A way that this computer has no road to says nothing about the node."""
        self.many("INSERT INTO way VALUES (?,?,?,0,0,?,?,?) ON CONFLICT DO UPDATE SET proof = excluded.proof", [(node, r["key"], r["at"], r.get("ms"), r["key"] == used, r["ok"]) for r in rows if not r.get("away")])

    def cards(self, node, cards, at=None):
        self.many("INSERT OR REPLACE INTO card VALUES (?,?,?,?,?,?,?)", [(node, c["card"], int(at or time.time()), c["step"], c["state"], c.get("signal"), c.get("again")) for c in cards])

    def many(self, text, rows):
        with contextlib.suppress(sqlite3.Error), self.lock, self.db:
            self.db.executemany(text, rows)

    def net(self, names, start, end, parts=90):
        """For each node, way and card: how much was answered, how fast, and how far a card came, in equal parts of the time.
        And what happened then: another way was taken, or the Wi-Fi watchdog of the node said something."""
        step = max(60, (end - start) / parts)
        marks = ",".join("?" * len(names))
        out = {n: {"ways": {}, "cards": {}} for n in names}
        for r in self.ask(f"SELECT node, key, CAST((at - ?) / ? AS INTEGER) AS part, sum(sent) AS sent, sum(got) AS got, avg(CASE WHEN sent > 0 THEN ms END) AS ms, max(used) AS used, min(proof) AS proof FROM way WHERE node IN ({marks}) AND at BETWEEN ? AND ? GROUP BY node, key, part ORDER BY part",
                          start, step, *names, start, end):
            out[r["node"]]["ways"].setdefault(r["key"], []).append([r["part"], r["sent"], r["got"], None if r["ms"] is None else round(r["ms"], 1), r["used"], r["proof"]])
        for r in self.ask(f"SELECT node, card, CAST((at - ?) / ? AS INTEGER) AS part, min(step) AS step, max(step) AS best, avg(signal) AS signal FROM card WHERE node IN ({marks}) AND at BETWEEN ? AND ? GROUP BY node, card, part ORDER BY part",
                          start, step, *names, start, end):
            out[r["node"]]["cards"].setdefault(r["card"], []).append([r["part"], r["step"], r["best"], None if r["signal"] is None else round(r["signal"])])
        said = self.ask(f"SELECT node, last AS at, level, who, text FROM message WHERE node IN ({marks}) AND last BETWEEN ? AND ? AND (who = 'node-net-watchdog' OR source = 'task manager' AND who = 'connections') ORDER BY last DESC LIMIT 200", *names, start, end)
        return {"start": start, "end": end, "step": step, "nodes": out, "marks": said}

    def size(self):
        return sum(p.stat().st_size for p in (self.file, pathlib.Path(f"{self.file}-wal")) if p.exists())

    def tidy(self, now):
        until = now - KEEP
        if self.db.execute("PRAGMA page_count").fetchone()[0] * self.db.execute("PRAGMA page_size").fetchone()[0] - self.db.execute("PRAGMA freelist_count").fetchone()[0] * 4096 > LARGEST:
            first = self.db.execute("SELECT min(at) FROM health").fetchone()[0] or until
            until = max(until, first + (now - first) / 4)  # the oldest quarter; freed pages are used again
        for table, column in (("health", "at"), ("sample", "at"), ("hour", "at"), ("link", "at"), ("way", "at"), ("card", "at"), ("message", "last")):
            self.db.execute(f"DELETE FROM {table} WHERE {column} < ?", (until,))
        self.sums(now)
        self.db.execute("DELETE FROM program WHERE id NOT IN (SELECT program FROM sample) AND id NOT IN (SELECT program FROM hour)")
        self.ids.clear()

    def sums(self, now, most=24):
        """Each full hour as one row for each program, so that a question about days need not add up millions. At most so
        many hours in one go: what was recorded before this table existed follows step by step, without holding up the rest."""
        row = self.db.execute("SELECT value FROM setting WHERE name = 'summed until'").fetchone()
        first = int(row[0]) if row else (self.db.execute("SELECT min(at) FROM sample").fetchone()[0] or int(now)) // 3600 * 3600
        last = min(int(now - 60) // 3600 * 3600, first + most * 3600)
        if last > first:
            self.db.execute("INSERT OR REPLACE INTO hour SELECT node, at / 3600 * 3600 AS h, program, sum(cpu), max(cpu), max(mem) FROM sample WHERE at >= ? AND at < ? GROUP BY node, h, program", (first, last))
        if last > first or not row:
            self.db.execute("INSERT OR REPLACE INTO setting VALUES ('summed until', ?), ('summed from', coalesce((SELECT value FROM setting WHERE name = 'summed from'), ?))", (str(max(first, last)), str(first)))

    def used(self, names, start, end):
        """What each program used from START until before END, as text for a question and its values: full hours from the
        sums, the rest from the records."""
        marks = ",".join("?" * len(names))
        one = f"SELECT program, cpu, cpu AS peak, mem FROM sample WHERE node IN ({marks}) AND at >= ? AND at < ?"
        known = {r["name"]: int(r["value"]) for r in self.ask("SELECT name, value FROM setting WHERE name LIKE 'summed %'")}
        low, high = max(-(-start // 3600) * 3600, known.get("summed from", 0)), min(end // 3600 * 3600, known.get("summed until", 0))
        if high - low < 3600:
            return one, [*names, start, end]
        return (f"{one} UNION ALL SELECT program, cpu, peak, mem FROM hour WHERE node IN ({marks}) AND at >= ? AND at < ? UNION ALL {one}",
                [*names, start, low, *names, low, high, *names, high, end])

    def forget(self):
        with self.lock:
            with self.db:
                for table in ("health", "sample", "hour", "program", "link", "way", "card", "message"):
                    self.db.execute(f"DELETE FROM {table}")
                self.db.execute("DELETE FROM setting WHERE name LIKE 'summed %'")
            self.db.execute("VACUUM")
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.ids.clear()

    # ---- reading

    def timeline(self, names, start, end, parts=240):
        """For each node and part of the time: the processors, memory and card, and how many messages of which weight."""
        step = max(EVERY, (end - start) / parts)
        marks = ",".join("?" * len(names))
        out = {n: {"health": [], "said": []} for n in names}
        for r in self.ask(f"SELECT node, CAST((at - ?) / ? AS INTEGER) AS part, avg(cpu) AS cpu, max(peak) AS peak, avg(mem) AS mem, avg(gpu) AS gpu FROM health WHERE node IN ({marks}) AND at BETWEEN ? AND ? GROUP BY node, part ORDER BY part",
                          start, step, *names, start, end):
            out[r["node"]]["health"].append([r["part"], *(None if r[k] is None else round(r[k], 1) for k in ("cpu", "peak", "mem", "gpu"))])
        for r in self.ask(f"SELECT node, CAST((last - ?) / ? AS INTEGER) AS part, sum(times * (level <= 3)) AS bad, sum(times * (level = 4)) AS odd, sum(times * (level > 4)) AS rest FROM message WHERE node IN ({marks}) AND last BETWEEN ? AND ? GROUP BY node, part ORDER BY part",
                          start, step, *names, start, end):
            out[r["node"]]["said"].append([r["part"], r["bad"], r["odd"], r["rest"]])
        span = self.ask("SELECT min(at) AS first, max(at) AS last FROM health")[0]
        return {"peaks": self.peaks(names, start, end), "start": start, "end": end, "step": step, "nodes": out, **span, "size": self.size(), "trouble": self.trouble}

    def busiest(self, names, start, end, most=12):
        """Which programs had the processors in that time, and how much memory they had at most."""
        marks = ",".join("?" * len(names))
        count = {r["node"]: r["n"] for r in self.ask(f"SELECT node, count(*) AS n FROM health WHERE node IN ({marks}) AND at BETWEEN ? AND ? GROUP BY node", *names, start, end)}
        text, values = self.used(names, start, end + 1)
        rows = self.ask(f"SELECT p.node, p.name, min(p.command) AS command, count(DISTINCT p.id) AS runs, sum(s.cpu) AS cpu, max(s.peak) AS peak, max(s.mem) AS mem FROM ({text}) s JOIN program p ON p.id = s.program GROUP BY p.node, p.name ORDER BY sum(s.cpu) DESC LIMIT ?", *values, most)
        # The same length of time before it, to compare with. Nothing where less than half of it was recorded.
        span = end - start
        then = {r["node"]: r["n"] for r in self.ask(f"SELECT node, count(*) AS n FROM health WHERE node IN ({marks}) AND at >= ? AND at < ? GROUP BY node", *names, start - span, start)}
        text, values = self.used(names, start - span, start)
        old = {(r["node"], r["name"]): r["cpu"] for r in self.ask(f"SELECT p.node, p.name, sum(s.cpu) AS cpu FROM ({text}) s JOIN program p ON p.id = s.program GROUP BY p.node, p.name", *values)} if then else {}

        def before(r):
            n = then.get(r["node"], 0)
            return round(old.get((r["node"], r["name"]), 0) / n, 1) if n * 2 >= count.get(r["node"], 1) else None
        return [{**r, "cpu": round(r["cpu"] / max(1, count.get(r["node"], 1)), 1), "before": before(r)} for r in rows]

    def peaks(self, names, start, end):
        """The first moment with the most work and the one with the most memory, as gputaskman's replay finds its peak."""
        out = []
        for name in names:
            for what, order in (("cpu", "cpu"), ("mem", "used")):
                row = self.ask(f"SELECT at, {order} AS value, total FROM health WHERE node = ? AND at BETWEEN ? AND ? ORDER BY {order} DESC, at LIMIT 1", name, start, end)
                out += [{"node": name, "what": what, **r} for r in row]
        return out

    def links(self, names, start, end):
        """Who talked to whom in that time, on average while it was recorded."""
        marks = ",".join("?" * len(names))
        n = self.ask("SELECT count(DISTINCT at) AS n FROM link WHERE at BETWEEN ? AND ?", start, end)[0]["n"]
        rows = self.ask(f"SELECT node, name, max(run) AS run, other, oname, max(orun) AS orun, port, sum(up) AS up, sum(down) AS down, avg(rtt) AS rtt, sum(again) AS again, max(n) AS n, max(up + down) AS peak FROM link WHERE node IN ({marks}) AND other IN ('', {marks}) AND at BETWEEN ? AND ? GROUP BY node, name, other, oname, port ORDER BY sum(up) + sum(down) DESC LIMIT 200",
                        *names, *names, start, end)
        return [{**r, "up": round(r["up"] / max(1, n)), "down": round(r["down"] / max(1, n))} for r in rows]

    def moment(self, names, at):
        """What ran at one moment, as it was recorded last before it."""
        out = []
        for name in names:
            row = self.ask("SELECT * FROM health WHERE node = ? AND at BETWEEN ? AND ? ORDER BY at DESC LIMIT 1", name, at - 3 * EVERY, at + 1)
            if row:
                rows = self.ask("SELECT p.pid, p.start, p.name, p.command, p.user, s.cpu, s.mem, s.gpu, s.parts FROM sample s JOIN program p ON p.id = s.program WHERE s.node = ? AND s.at = ?", name, row[0]["at"])
                out.append({**row[0], "programs": rows, "marks": self.recent(name, at)})
        return out

    def messages(self, names, start, end, level=4, find="", program="", run="", group=True, most=100):
        """The newest first, word for word. With GROUP, those that differ only in numbers are one row: the newest, with a count."""
        marks = ",".join("?" * len(names))
        where, values = f"node IN ({marks}) AND last BETWEEN ? AND ? AND level <= ?", [*names, start, end, level]
        for word in find.split()[:8]:
            where += " AND (instr(lower(text), ?) OR instr(lower(who || ' ' || unit || ' ' || program || ' ' || node || ' ' || pid), ?))"
            values += [word.lower()] * 2
        if program:
            where += " AND (program = ? OR who = ?)"
            values += [program, program]
        if run:  # one program from its start on, not others with the same name
            where += " AND run = ?"
            values.append(run)
        fields = "id, node, last, level, guess, source, who, unit, pid, program, run, text"
        text = (f"SELECT {fields}, min(at) AS at, sum(times) AS times, count(DISTINCT pid) AS speakers, max(last) FROM message WHERE {where} GROUP BY node, level, alike ORDER BY last DESC LIMIT ?" if group else  # SQLite takes the other fields from the row with max()
                f"SELECT {fields}, at, times, 1 AS speakers FROM message WHERE {where} ORDER BY last DESC LIMIT ?")
        rows = self.ask(text, *values, most + 1)
        for r in rows:
            r.pop("max(last)", None)
        return {"rows": rows[:most], "more": len(rows) > most}

    def repeats(self, names, start, end, places=None, parts=48, most=40):
        """Who says something again and again: at least 5 times, alike. One row for each sender, with what it says, how often,
        and how that is spread over the time. The senders of errors come first, then those of warnings, then the rest.
        PLACES are the addresses of your nodes: where one is named in a message, the row says which of your nodes that is."""
        marks, step, found = ",".join("?" * len(names)), max(1.0, (end - start) / parts), {}
        for r in self.ask(f"SELECT node, who, unit, level, guess, alike, CAST((last - ?) / ? AS INTEGER) AS part, sum(times) AS n, min(at) AS at, max(last) AS last, text, run, program FROM message WHERE node IN ({marks}) AND last BETWEEN ? AND ? AND source != 'task manager' GROUP BY node, who, unit, level, alike, part",
                          start, step, *names, start, end):
            # A service is one sender, whether it speaks itself or systemd speaks about it. Other units hold all kinds of programs.
            sender = r["unit"] if re.search(r"(?<!^user@\d{4})\.(service|timer|socket|path)$", r["unit"]) else r["who"]
            kind = found.setdefault((r["node"], sender), {}).setdefault((r["level"], r["alike"]), {"n": 0, "at": r["at"], "last": 0, "parts": [0] * parts})
            kind["n"] += r["n"]
            kind["at"] = min(kind["at"], r["at"])
            kind["parts"][min(parts - 1, max(0, r["part"]))] += r["n"]
            if r["last"] >= kind["last"]:
                kind.update({k: r[k] for k in ("last", "level", "guess", "text", "run", "program", "who", "unit")})
        rows = []
        for (node, _), kinds in found.items():
            kinds = sorted((k for k in kinds.values() if k["n"] >= 5), key=lambda k: (min(k["level"], 5), -k["n"]))
            if not kinds:
                continue
            newest = max(kinds, key=lambda k: k["last"])
            text = " ".join(k["text"] for k in kinds)
            rows.append({"node": node, "who": ", ".join(dict.fromkeys(k["who"] for k in kinds)), "unit": newest["unit"], "run": newest["run"], "program": newest["program"], "level": kinds[0]["level"], "n": sum(k["n"] for k in kinds), "kinds": len(kinds),
                         "parts": [sum(p) for p in zip(*(k.pop("parts") for k in kinds))], "said": [{k: v for k, v in kind.items() if k in ("n", "at", "last", "level", "guess", "text", "who")} for kind in kinds[:4]],
                         "from": sorted({name for address, name in (places or {}).items() if name != node and re.search(rf"(?<![\d.]){re.escape(address)}(?![\d.]*\d)", text)})})
        rows.sort(key=lambda r: (min(r["level"], 5), -r["n"]))
        ssh = [r for r in rows[:most] if r["from"] and "sshd" in r["who"] + r["unit"]]
        for r in ssh:  # which programs of that node were seen with a connection to this one
            r["callers"] = [n for f in r["from"] for n in self.ask("SELECT node, name, count(*) AS n, count(DISTINCT run) AS runs FROM link WHERE node = ? AND other = ? AND port = 22 AND at BETWEEN ? AND ? GROUP BY name ORDER BY count(DISTINCT run) DESC LIMIT 4", f, r["node"], start, end)]
        return {"rows": rows[:most], "more": len(rows) > most, "start": start, "end": end}

    def recent(self, node, end=0, seconds=600):
        """How many errors and warnings each program had lately: for the marks in the pictures."""
        return self.ask("SELECT run, sum(times * (level <= 3)) AS bad, sum(times * (level = 4)) AS odd FROM message WHERE node = ? AND last BETWEEN ? AND ? AND level <= 4 AND run != '' GROUP BY run", node, (end or time.time()) - seconds, end or time.time() + 60)
# END history.py
