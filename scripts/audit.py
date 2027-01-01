#!/usr/bin/env python3
"""Why is the live picture slow? For `scripts/xlab.sh node audit`: who is short of what on this computer and on each node, all
in the same seconds, and how much each way between them carries. nodes.py sends this file along; nothing is installed there.

What each number is, and why it is asked for:
  * Pressure: in how much of the time a program had to wait for a processor, for memory or for the disk. A high load alone
    does not say that anybody waited. Ref: https://docs.kernel.org/accounting/psi.html
  * The programs that need most of the processor, all their processes together, and this desk itself among them.
  * Wi-Fi: how loud the access point is heard, the speed that both agreed on, how much had to be sent again, and how much of
    the time the channel was busy, by anybody. Ref: https://wireless.docs.kernel.org/en/latest/en/users/documentation/iw.html
    (link and station; the page does not explain the retries and the survey: general knowledge -- not retrieved)
  * Each way: how much it carries, how long an answer takes on an empty way and on a full one, and what got lost. A sign-in
    can be quick over a way that carries little. Ref: https://www.rfc-editor.org/rfc/rfc7567 (section 1.2: why a full way answers late)
  * The last 24 hours, from the history on this computer: a way that is fine now may have been bad an hour ago.
No name of a network and no address is printed. To see whether two ends hear the same access point, only a short hash of its
address is compared.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading
import time

import messages

BACK = 3  # as in paths.py
MUCH = 1.3  # a way has to carry so much more than the used one before the live picture changes to it
WAITS = {"cpu": "a processor", "memory": "memory", "io": "the disk"}
OWN = ("_own=sys.stdin.buffer.read(int(sys.argv[1]))", "/scripts/control.py", "/scripts/tasks.py", "/scripts/windows.py")  # how this desk's programs are recognised


def text_of(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def number(path):
    found = re.match(r"\s*(-?\d+)", text_of(path))
    return int(found[1]) if found else 0


def run(*argv, seconds=10):
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=seconds, check=False, env={**os.environ, "LC_ALL": "C.UTF-8"})
        return done.stdout.decode(errors="replace") if done.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def radio(card):
    """What iw says about one Wi-Fi card. What it does not say is left out."""
    if not shutil.which("iw"):
        return {"without": "iw"}
    link, station, air = run("iw", "dev", card, "link"), run("iw", "dev", card, "station", "dump"), run("iw", "dev", card, "survey", "dump")
    if "Connected to" not in link:
        return {}
    channel = next((part for part in air.split("Survey data") if "[in use]" in part), "")

    def of(where, name, kind=float):
        found = re.search(rf"^\s*{name}:\s*(-?[\d.]+)", where, re.M)
        return kind(found[1]) if found else None
    point = re.search(r"Connected to ([0-9a-f:]{17})", link)
    out = {"point": hashlib.sha256(point[1].encode()).hexdigest()[:8] if point else "", "signal": of(link, "signal") or of(station, "signal") or of(station, "signal avg"), "to": of(link, "tx bitrate"), "from": of(link, "rx bitrate"), "band": of(link, "freq"),
           "sent": of(station, "tx packets", int), "again": of(station, "tx retries", int), "active": of(channel, "channel active time", int), "busy": of(channel, "channel busy time", int),
           "sleeps": "Power save: on" in run("iw", "dev", card, "get", "power_save")}
    return {k: v for k, v in out.items() if v is not None}


def old_speeds(link, station, able, said):
    """Why a card talks to its access point at 54 Mbit/s or less, the speeds of 802.11a and g. Empty when it uses newer ones.
    The kernel allows only those without WMM, and with WEP or TKIP encryption; the latter it writes into its messages.
    Ref: https://github.com/torvalds/linux/blob/v6.18/net/mac80211/mlme.c (ieee80211_determine_our_sta_mode)"""
    rates = re.findall(r"^\s*[tr]x bitrate:\s*(.+)$", link, re.M)
    if not rates or any(re.search(r"MCS|HE-|EHT", r) for r in rates):
        return ""
    best = next((words for mark, words in (("EHT Iftypes", "Wi-Fi 7"), ("HE Iftypes", "Wi-Fi 6"), ("VHT Capabilities", "Wi-Fi 5"), ("HT20", "Wi-Fi 4")) if mark in able), "")
    if able and not best:
        return "The card itself is from before Wi-Fi 4 and cannot do more, so only another card or a cable helps"
    if "limiting to legacy" in said or "WEP/TKIP" in said:
        return "The kernel says why: the network is encrypted with WEP or TKIP, and then only the old speeds are allowed. In the router, choose WPA2 with AES (CCMP), or WPA3"
    if re.search(r"WMM/WME:\s*no", station):
        return "The access point works without WMM, and then only the old speeds are allowed. In the router, switch WMM on"
    return f"The card could do {best}, but both only use the speeds of 802.11g. Probably the router is set to those: look there for the Wi-Fi mode" if best else ""


def why_old(card):
    phy = text_of(f"/sys/class/net/{card}/phy80211/name").strip()
    link = run("iw", "dev", card, "link")
    return old_speeds(link, run("iw", "dev", card, "station", "dump"), run("iw", "phy", phy, "info") if phy else "", messages.kernel(lambda *argv: (0 if (said := run(*argv)) else 1, said), f"{card}: .*(limiting to legacy|WEP/TKIP)"))


def common(rows):
    """What all slow ways share. ROWS: node: its measured ways. One card here through which everything goes limits every node alike,
    and then nothing that is done on a node helps."""
    ways = [w for each in rows.values() for w in each if "mbit" in w]
    if len([r for r in rows.values() if any("mbit" in w for w in r)]) < 2 or max(w["mbit"] for w in ways) >= 12:
        return ""
    cards = {w.get("door") for w in ways}
    if len(cards) != 1 or not all(0 < min(w.get("here", {}).get(w["door"], {}).get(k, 999) for k in ("from", "to")) <= 54 for w in ways):
        return ""
    return f"All {len(ways)} ways to {len(rows)} nodes carry only {min(w['mbit'] for w in ways)} to {max(w['mbit'] for w in ways)} Mbit/s, and all of them go through the Wi-Fi card {cards.pop()} of this computer. So begin there: a cable or another card here helps with every node at once"


def radios_now():
    """All Wi-Fi cards that are connected. While a way is full, the speeds that they agreed on mean something; a card with nothing to
    do often stays at a low one."""
    cards = sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else []
    out = {c: radio(c) for c in cards if os.path.isdir(f"/sys/class/net/{c}/wireless") or os.path.exists(f"/sys/class/net/{c}/phy80211")}
    return {c: {k: w[k] for k in ("to", "from", "signal") if k in w} for c, w in out.items() if "to" in w or "from" in w}


def going(name, folder=None):
    """The view and the sound that are open now: the helper writes every 5 s how they go."""
    import nodes
    out = []
    for op, what in (("view", "Now"), ("listen", "Its sound now")):
        try:
            now = json.loads((folder or nodes.RUN).joinpath(f"now-{op}-{name}.json").read_text())
            if 0 <= time.time() - now["at"] < 30:  # else the helper ended before it could take it away
                out.append((what, str(now["text"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def pictures(name, called, file=None):
    """What the history on this computer knows about the live picture of a node: how smooth it was the last times that somebody looked, and
    what was different on the days when it was better: how much really came over one connection, how long the pings took, and which
    network cards were connected. The days are those of this computer."""
    import history
    says = []
    months = dict(zip(("%02d" % n for n in range(1, 13)), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()))
    day = "strftime('%d.%m', at, 'unixepoch', 'localtime')"
    named = lambda d: f"{int(d[:2])} {months[d[3:]]}"  # noqa: E731
    try:
        db = sqlite3.connect(f"file:{file or history.FILE}?mode=ro", uri=True, timeout=5)
        try:
            seen = db.execute("SELECT last, text FROM message WHERE node = ? AND source = 'task manager' AND who = 'live picture' ORDER BY last DESC LIMIT 12", (name,)).fetchall()
            heard = db.execute("SELECT last, text FROM message WHERE node = ? AND source = 'task manager' AND who = 'live sound' ORDER BY last DESC LIMIT 4", (name,)).fetchall()
            most = db.execute(f"SELECT {day}, max(max(up, down)) FROM link WHERE node = ? OR other = ? GROUP BY 1 ORDER BY min(at)", (name, name)).fetchall()
            ways = db.execute(f"SELECT {day}, avg(ms), 100 - 100.0 * sum(got) / sum(sent) FROM way WHERE node = ? AND used = 1 AND got > 0 GROUP BY 1 ORDER BY min(at)", (name,)).fetchall()
            cards = {}
            for node, card, when, part, signal, last in db.execute(f"SELECT node, card, {day}, 100.0 * sum(step > 2) / count(*), avg(CASE WHEN step > 2 THEN signal END), max(CASE WHEN step > 2 THEN at END) FROM card WHERE node IN ('here', ?) GROUP BY 1, 2, 3 ORDER BY 1, 2, min(at)", (name,)):
                cards.setdefault((node, card), []).append((when, part, signal, last))
        finally:
            db.close()
    except sqlite3.Error as exc:
        return [f"{called}: the history cannot be read ({exc})"]
    says.append(f"{called}: " + ("the last times that you looked at its desktop, the newest first" if seen else "nobody has looked at its desktop for 10 s or longer since that is recorded"))
    says += [f"  {what}, still open: {re.sub(r', opened in [^)]*[)]', '', text)}" for what, text in going(name)]
    says += [f"  {time.strftime('%d %b, %H:%M', time.localtime(at))}: {re.sub(r', opened in [^)]*[)]', '', text.removeprefix('you looked at this desktop '))}" for at, text in seen]
    says += [f"  {time.strftime('%d %b, %H:%M', time.localtime(at))}: {text.removeprefix('you listened to this computer for ')}" for at, text in heard]
    most = [m for m in most if m[1] * 8 / 1e6 >= 0.05]  # days on which nobody looked, or on which it all went in single packets, which are not counted there
    says += ["  The most that one ssh connection with it carried, in Mbit/s: " + ", ".join(f"{named(d)} {n * 8 / 1e6:.1f}" for d, n in most)] if most else []
    says += ["  The way in use, on average: " + ", ".join(f"{named(d)} {ms:.0f} ms, {lost:.0f} % lost" for d, ms, lost in ways)] if ways else []
    for (node, card), days in cards.items():
        last = max((d[3] for d in days if d[3]), default=0)
        says.append(f"  Network card {card} of {'this computer' if node == 'here' else called} was connected: " + ", ".join(f"{named(d)} {part:.0f} %" + (f" ({signal:.0f} dBm)" if signal else "") for d, part, signal, _ in days)
                    + ("" if not last or time.time() - last < 900 else f". Not since {time.strftime('%d %b, %H:%M', time.localtime(last))}"))
    return says


def past(name, hours=24, file=None):
    """What the history on this computer says about the way to this node: how many pings to the way in use were answered and how
    fast, the worst hour, how often another way was taken, and for how long it led through another node."""
    import history
    file, since = file or history.FILE, time.time() - hours * 3600
    try:
        db = sqlite3.connect(f"file:{file}?mode=ro", uri=True, timeout=5)
        try:
            each = db.execute("SELECT at / 3600, sum(sent), sum(got), count(*), avg(CASE WHEN got > 0 THEN ms END) FROM way WHERE node = ? AND used = 1 AND sent > 0 AND at >= ? GROUP BY at / 3600", (name, since)).fetchall()
            said = db.execute("SELECT last, text FROM message WHERE node = ? AND source = 'task manager' AND who = 'connections' AND last >= ? ORDER BY last", (name, since)).fetchall()
        finally:
            db.close()
    except sqlite3.Error as exc:
        return {"why": str(exc)}
    out, sent = {"minutes": sum(e[3] for e in each), "changes": 0, "through": {}}, sum(e[1] for e in each)
    if sent:
        worst = max(each, key=lambda e: 1 - e[2] / e[1] if e[1] >= 30 else 0)
        out.update(lost=round(100 * (1 - sum(e[2] for e in each) / sent)), ms=round(sum((e[4] or 0) * e[1] for e in each) / sent, 1), worst=[worst[0] * 3600, round(100 * (1 - worst[2] / worst[1]))])
    at, relay = None, ""
    for when, text in [*said, (time.time(), "")]:
        found = re.search(r"is now reached by (?:its usual address|\S+(?: via (\S+))?)(?: \(|,)", text)
        if not found and text:
            continue
        if relay:
            out["through"][relay] = out["through"].get(relay, 0) + round((when - at) / 60)
        at, relay = when, (found[1] or "") if found else ""
        out["changes"] += bool(found)
    return out


def in_words(p):
    """One line about the last 24 hours."""
    if "why" in p:
        return f"the history cannot be read: {p['why']}"
    said = [f"of the pings to the way in use {p['lost']} % got lost, an answer took {p['ms']:.0f} ms on average; the worst hour began at {time.strftime('%H:%M', time.localtime(p['worst'][0]))}, with {p['worst'][1]} % lost" if "lost" in p else "nothing was measured, since no page was open and nothing was recorded"]
    said += [f"another way was taken {p['changes']} times"] if p["changes"] else []
    said += [f"it was reached through {relay} for {minutes} min" for relay, minutes in p["through"].items()]
    return f"in {p['minutes']} minutes of the last 24 h: " * ("lost" in p) + "; ".join(said)


def counters():
    """Everything that the kernel only adds up. Two of these give what happened in between."""
    out = {"at": time.monotonic(), "ticks": [int(v) for v in text_of("/proc/stat").split("\n", 1)[0].split()[1:9]]}
    for kind in WAITS:
        found = re.search(r"^some .*total=(\d+)", text_of(f"/proc/pressure/{kind}"), re.M)
        if found:
            out[kind] = int(found[1]) / 1e6
    pages = dict(line.split() for line in text_of("/proc/vmstat").splitlines() if line.startswith("pswp"))
    out["swap"] = sum(map(int, pages.values())) * os.sysconf("SC_PAGE_SIZE")
    out["disks"] = {w[2]: int(w[12]) for w in map(str.split, text_of("/proc/diskstats").splitlines()) if len(w) > 12 and re.fullmatch(r"[sv]d[a-z]+|nvme\d+n\d+|mmcblk\d+", w[2])}
    out["hot"] = sum(number(f"/sys/devices/system/cpu/cpu{n}/thermal_throttle/core_throttle_count") for n in range(os.cpu_count() or 1))
    out["cards"] = {}
    for card in sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else []:
        base = f"/sys/class/net/{card}"
        if card == "lo" or text_of(base + "/operstate").strip() == "down":
            continue
        wifi = os.path.isdir(base + "/wireless") or os.path.exists(base + "/phy80211")
        if wifi or os.path.exists(base + "/device") or os.path.exists(base + "/tun_flags"):
            out["cards"][card] = {"bytes": number(base + "/statistics/rx_bytes") + number(base + "/statistics/tx_bytes"), **({"wifi": radio(card)} if wifi else {})}
    return out


def between(a, b):
    """From two countings to what they mean."""
    took = max(b["at"] - a["at"], 0.001)
    passed = max(1, sum(b["ticks"]) - sum(a["ticks"]))
    part = [100 * (y - x) / passed for x, y in zip(a["ticks"], b["ticks"])]
    out = {"cpu": round(100 - part[3] - part[4]), "stolen": round(part[7]), "waits": {k: min(100, round(100 * (b[k] - a[k]) / took)) for k in WAITS if k in a and k in b},
           "swap": round((b["swap"] - a["swap"]) / took / 1e6, 1), "hot": b["hot"] - a["hot"], "cards": {}}
    disks = {d: min(100, round((ms - a["disks"].get(d, ms)) / took / 10)) for d, ms in b["disks"].items()}
    out["disk"] = max(disks.values(), default=0)
    for card, now in b["cards"].items():
        old = a["cards"].get(card)
        if not old:
            continue
        row = {"mbit": round((now["bytes"] - old["bytes"]) * 8 / took / 1e6, 1)}
        if now.get("wifi"):
            w, o = now["wifi"], old.get("wifi", {})
            sent, again, active, busy = (w[k] - o[k] if k in w and k in o else None for k in ("sent", "again", "active", "busy"))
            row["wifi"] = {**{k: w[k] for k in ("point", "signal", "to", "from", "band", "sleeps", "without") if k in w}, **({"again": round(100 * again / (sent + again))} if sent and again is not None and sent + again >= 100 else {}),
                           **({"air": min(100, round(100 * busy / active))} if active and busy is not None and active > 0 else {})}
        out["cards"][card] = row
    return out


def look(seconds):
    """What happens on this computer in the next seconds."""
    import tasks
    table = tasks.Table()
    table.read()
    first = counters()
    time.sleep(seconds)
    second, rows = counters(), table.read()
    now = between(first, second)
    for card, row in now["cards"].items():
        if "to" in row.get("wifi", {}) and (old := why_old(card)):
            row["wifi"]["old"] = old
    whole, sums, desk, lines = table.all(), {}, 0.0, talkers(20)
    for row in rows.values():
        top = rows.get(row["group"]) or row
        mine = any(mark in row["command"] for mark in OWN)
        desk += row["cpu"] if mine else 0
        name = "this desk" if mine else top["name"]
        old = sums.setdefault(name, [0.0, 0])
        old[0], old[1] = old[0] + row["cpu"], old[1] + row["mem"]
    clocks = [(number(f"/sys/devices/system/cpu/cpu{n}/cpufreq/scaling_cur_freq"), number(f"/sys/devices/system/cpu/cpu{n}/cpufreq/cpuinfo_max_freq")) for n in range(os.cpu_count() or 1)]
    most = max((c[1] for c in clocks), default=0)
    return {**now, "cores": whole["cores"], "load": whole["load"], "memory": round(100 * whole["used"] / max(1, whole["total"])), "swapped": whole["swap"], "desk": round(desk, 1), "lines": lines,
            "programs": [[k, round(v[0]), v[1]] for k, v in sorted(sums.items(), key=lambda i: -i[1][0]) if v[0] >= 3][:5], "largest": [[k, v[1]] for k, v in sorted(sums.items(), key=lambda i: -i[1][1])][:3],
            **({"clock": [round(max(c[0] for c in clocks) / 1e6, 1), round(most / 1e6, 1)]} if most else {})}


def flood(seconds):
    """As much as the way takes. At the end what the kernel here noted about this very connection."""
    out, piece, until = sys.stdout.buffer, os.urandom(1 << 16), time.monotonic() + seconds
    ends, seen = os.environ.get("SSH_CONNECTION", "").split(), {}

    def note():
        time.sleep(seconds * 0.6)
        seen["cards"] = radios_now()
        time.sleep(seconds * 0.2)
        said = run("ss", "-tinHO", "state", "established", f"( sport = :{ends[3]} and dport = :{ends[1]} )") if len(ends) == 4 else ""
        for name, form in (("rtt", r"\brtt:([\d.]+)"), ("least", r"\bminrtt:([\d.]+)"), ("again", r"\bbytes_retrans:(\d+)"), ("sent", r"\bbytes_sent:(\d+)")):
            if found := re.search(form, said):
                seen[name] = float(found[1])
    other = threading.Thread(target=note)
    other.start()
    out.write(b"{}\n")
    while time.monotonic() < until:
        out.write(piece)
    other.join()
    last = json.dumps(seen).encode()
    out.write(last + struct.pack(">I", len(last)))
    out.flush()


def talkers(seconds):
    """Who fills the journal: every line is written to the disk. Only names and numbers, never what was said."""
    said = run(*messages.gently("journalctl", "-q", "--no-pager", "--since", f"-{seconds}s", "-o", "json", "--output-fields=SYSLOG_IDENTIFIER,_COMM"), seconds=8)
    if not said:
        return None  # not allowed, too slow, or really nothing: that is not the same as a quiet journal
    count = {}
    for line in said.splitlines()[-4000:]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        name = row.get("SYSLOG_IDENTIFIER") or row.get("_COMM") or "unknown"
        count[name if isinstance(name, str) else "unknown"] = count.get(name if isinstance(name, str) else "unknown", 0) + 1
    return [[k, round(v / seconds)] for k, v in sorted(count.items(), key=lambda i: -i[1]) if v >= seconds][:3]


def door(address):
    """The network card that leads to this address."""
    found = re.search(r"\bdev (\S+)", run("ip", "-o", "route", "get", address)) if address else None
    return found[1] if found and re.fullmatch(r"[\w.:@-]+", found[1]) else ""


def pinged(text):
    """The end of what ping prints: how long an answer took in the middle, at most, and how many were lost."""
    lost, times = re.search(r"([\d.]+)% packet loss", text), sorted(float(v) for v in re.findall(r"time[=<]([\d.]+) ms", text))
    return {"lost": round(float(lost[1])), "ms": times[len(times) // 2], "most": times[-1]} if lost and times else {}


def list_of(rows, unit=" %"):
    return ", ".join(f"{name} {n}{unit}" for name, n, *_ in rows)


def short(name, r):
    """What this computer is short of: (how bad, from 0 to 100; one sentence)."""
    out, waits = [], r.get("waits", {})
    busiest = f". Busiest: {list_of(r['programs'])} (100 % is one of its {r['cores']} cores)" if r["programs"] else ""
    if waits.get("cpu", 0) >= 40 or r["cpu"] >= 85:
        out.append((max(waits.get("cpu", 0), r["cpu"]), f"{name} has too much to compute: its processor is busy to {r['cpu']} %, and in {waits.get('cpu', '?')} % of the time a program waited for its turn{busiest}"))
    if waits.get("memory", 0) >= 10 or r["swap"] >= 1:
        out.append((50 + waits.get("memory", 0), f"{name} is short of memory: programs waited for it in {waits.get('memory', '?')} % of the time, and {r['swap']} MB/s went to or came from the disk. Largest: {list_of(r['largest'], ' MB')}"))
    if waits.get("io", 0) >= 30:
        out.append((waits["io"], f"{name} waits for its disk in {waits['io']} % of the time. That slows down everything that starts or saves, the view of its desktop as well. Who does it: scripts/xlab.sh node why {'here' if name == 'this computer' else name}"))
    if any(n >= 20 for _, n in r.get("lines") or []):
        out.append((25 + waits.get("io", 0), f"the journal of {name} is flooded: " + ", ".join(f"{who} writes {n} lines a second" for who, n in r["lines"] if n >= 20) + ". Each one goes to the disk"))
    if r.get("hot"):
        out.append((60, f"{name} slows its processor down because it is too hot ({r['hot']} times while this ran)"))
    elif r.get("clock") and r["cpu"] >= 50 and r["clock"][0] < r["clock"][1] * 0.65:
        out.append((55, f"{name} is busy, but its processor runs at {r['clock'][0]} of {r['clock'][1]} GHz: a saving profile, or it is too warm"))
    if r["desk"] >= 50:
        out.append((r["desk"] / r["cores"] + 20, f"this desk itself, with the live picture if one is open, takes {r['desk']:.0f} % of one core on {name}"))
    for card, c in r["cards"].items():
        w = c.get("wifi") or {}
        bad = [t for t in (f"it hears the access point only weakly ({w.get('signal', 0):.0f} dBm)" if w.get("signal", 0) <= -70 else "", f"{w.get('again')} of 100 packets had to be sent again" if w.get("again", 0) >= 10 else "",
                           f"the channel was busy in {w.get('air')} % of the time, with everybody who uses it" if w.get("air", 0) >= 60 else "") if t]
        if bad:
            out.append((65, f"the Wi-Fi card {card} of {name}: " + ", and ".join(bad)))
    return out


def same_air(here, there):
    """Both ends hear the same access point, so each byte goes through the air twice."""
    points = [{c["wifi"].get("point") for c in r["cards"].values() if c.get("wifi")} - {None, ""} for r in (here, there)]
    return bool(points[0] & points[1])


def told(name, r):
    """One line with the numbers of one computer."""
    waits = ", ".join(f"{WAITS[k]} {v} %" for k, v in r["waits"].items()) or "not counted there"
    line = f"  {name}: processor {r['cpu']} % of {r['cores']} cores" + (f" at {r['clock'][0]} of {r['clock'][1]} GHz" if r.get("clock") else "") + f", memory {r['memory']} %, disk {r['disk']} %. Waited for: {waits}. This desk: {r['desk']} % of one core" + (". Its journal gave nothing, so it is not known who writes there" if r["lines"] is None else ". Lines a second in its journal: " + list_of(r["lines"], "") if r["lines"] else "")
    for card, c in r["cards"].items():
        w = c.get("wifi")
        said = ", ".join(filter(None, (f"{w['signal']:.0f} dBm" if "signal" in w else "", f"agreed on {w.get('to', 0):.0f} and {w.get('from', 0):.0f} Mbit/s" if "to" in w else "", f"sent again {w['again']} %" if "again" in w else "", f"air busy {w['air']} %" if "air" in w else "",
                                       "saves power" if w.get("sleeps") else "", "iw is not installed there, so nothing is known about the air" if w.get("without") else ""))) if w else ""
        line += f"\n    {card}{' (Wi-Fi' + (': ' + said if said else '') + ')' if w is not None else ''}: {c['mbit']} Mbit/s went through"
    return line + (f"\n    busiest: {list_of(r['programs'])}" if r["programs"] else "")


def reasons(name, here, there, ways, found=None, before=None):
    """Everything that slows the live picture of NAME down, the worst first. WAYS: rows of nodes.carries; one of them is used.
    BEFORE: what past() said."""
    out = short("this computer", here) + short(name, there)
    used, before = next((w for w in ways if w["used"]), None), before or {}
    for relay, minutes in before.get("through", {}).items():
        if minutes >= 3 and not (used and used.get("relay")):
            out.append((58, f"in the last 24 h {name} was reached through {relay} for {minutes} min. Then every picture travels twice, and that is slower"))
    if before.get("lost", 0) >= 3 or before.get("worst", [0, 0])[1] >= 10:
        out.append((57, f"in the last 24 h {before['lost']} % of the pings to {name} got lost, and {before['worst'][1]} % in the hour from {time.strftime('%H:%M', time.localtime(before['worst'][0]))}"))
    if used and used.get("relay"):
        out.append((88, f"{name} is reached through {used['relay']} now, because its direct ways failed. Every picture travels twice. When its usual address answers {BACK} times in a row, that is used again"))
    # 54 Mbit/s is the most that 802.11a and g can agree on, and about half of it arrives (general knowledge -- not retrieved).
    for who, cards, way, row in (("this computer", used.get("here", {}), "from", here), (name, used.get("tcp", {}).get("cards", {}), "to", there)) if used else ():
        for card, w in cards.items():
            if 0 < w.get(way, 999) <= 54:
                out.append((78, f"even while the way is full, the Wi-Fi card {card} of {who} only agreed on {w[way]:.0f} Mbit/s with its access point" + (f" ({w['signal']:.0f} dBm)" if "signal" in w else "") + ", and about half of that can arrive at most. "
                            + (row["cards"].get(card, {}).get("wifi", {}).get("old") or "A cable, a newer card, or a place nearer to the access point helps")))
    if used and "mbit" in used:
        other = max((w for w in ways if "mbit" in w and not w["used"]), key=lambda w: w["mbit"], default=None)
        if other and other["mbit"] >= used["mbit"] * MUCH:
            out.append((85, f"the way that is used to {name} ({used['kind']}) carries {used['mbit']} Mbit/s, another one ({other['kind']}) {other['mbit']}. " + ("From the next time you open it, the live picture takes that one" if other.get("next") else "The live picture does not take that one, because it dropped out again and again lately")))
        elif used["mbit"] < 12:
            out.append((80, f"the way to {name} carries only {used['mbit']} Mbit/s. A film of a whole desktop wants 4 to 8 of them, and there is no better way now. So what moves comes with half the width and height"))
        empty, full, tcp = used.get("empty", {}), used.get("full", {}), used.get("tcp", {})
        if empty and empty["lost"] >= 5:
            out.append((70, f"{empty['lost']} of 100 small packets to {name} got lost on an empty way"))
        if empty and empty["most"] >= 80 and empty["most"] >= 5 * empty["ms"]:
            out.append((60, f"answers from {name} come unevenly: mostly after {empty['ms']:.0f} ms, but some only after {empty['most']:.0f}" + (". A Wi-Fi card there or here saves power, which does that" if any((c.get("wifi") or {}).get("sleeps") for r in (here, there) for c in r["cards"].values()) else "")))
        if empty and full and full["ms"] - empty["ms"] >= 100:
            out.append((45, f"when the way to {name} is full, an answer takes {full['ms']:.0f} instead of {empty['ms']:.0f} ms, so every large transfer delays the picture"))
        if tcp.get("sent") and tcp.get("again", 0) / tcp["sent"] >= 0.02:
            out.append((55, f"{100 * tcp['again'] / tcp['sent']:.0f} % of what {name} sent had to be sent again"))
        if used.get("direct") and same_air(here, there):
            out.append((40, f"this computer and {name} hear the same Wi-Fi access point, so every byte goes through the air twice and gets half of its speed at most. A cable at one of them would help"))
    if found and "jpeg" in found:
        each = found["read"] + min(found["jpeg"], found.get("film", 1e9))
        if each > 50:
            out.append((75, f"{name} needs {each:.0f} ms to read and pack one whole picture, so at most {1000 / each:.0f} in a second when everything moves"))
    return [text for _, text in sorted(out, key=lambda r: -r[0])]


def main(words):
    if words[:1] == ["look"] and len(words) == 2:
        print(json.dumps(look(min(30.0, float(words[1])))))
    elif words[:1] == ["flood"] and len(words) == 2:
        flood(min(10.0, float(words[1])))
    else:
        raise SystemExit("unknown operation")


if __name__ == "__main__":
    main(sys.argv[1:])
# END audit.py
