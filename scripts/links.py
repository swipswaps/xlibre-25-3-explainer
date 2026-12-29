#!/usr/bin/env python3
"""Which programs of this computer talk to others over TCP, and how much. tasks.py sends it along with the processes.

It asks ss, which only reads what the kernel counts: nothing is captured, and no content is seen. Both ends of a
connection have the same two addresses and ports, so control.py can say without guessing which program on one of your
nodes talks to which one on another. Addresses in your own networks are kept one by one for that. Everything else, the
Internet, is only added up for each program: no address of it is sent or stored.
Ref: https://man7.org/linux/man-pages/man8/ss.8.html and https://www.rfc-editor.org/rfc/rfc1918
"""
import ipaddress
import re
import shutil
import subprocess
import time

NEAR = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "fc00::/7", "fe80::/10")]
MOST = 150  # connections in your own networks; a program that opens more is added up in the rest


def end_of(text):
    """'[::ffff:10.0.0.1%eth0]:22' as address and port."""
    address, _, port = text.rpartition(":")
    found = ipaddress.ip_address(address.strip("[]").partition("%")[0])
    return getattr(found, "ipv4_mapped", None) or found, int(port)


def parse(text):
    """Lines of ss -HtneiO state established. What cannot be read is left out."""
    out = []
    for line in text.splitlines():
        words = line.split()
        try:
            (here, port), (there, other) = end_of(words[2]), end_of(words[3])
        except (IndexError, ValueError):
            continue
        if here.is_loopback or there.is_loopback or here == there:
            continue  # it does not leave this computer
        said = dict(re.findall(r"\b(uid|ino|bytes_sent|bytes_received|rtt|retrans):(\S+)", line))
        out.append({"key": f"{here} {port} {there} {other}", "near": any(there in n for n in NEAR if n.version == there.version), "port": port, "other": other,
                    "ino": int(said.get("ino", 0)), "uid": int(said.get("uid", 0)), "sent": int(said.get("bytes_sent", 0)), "got": int(said.get("bytes_received", 0)),
                    "rtt": float(said["rtt"].split("/")[0]) if "rtt" in said else None, "again": int(said.get("retrans", "0/0").split("/")[-1])})
    return out


def listening(proc="/proc"):
    """The ports at which programs here wait to be called."""
    ports = set()
    for name in ("tcp", "tcp6"):
        try:
            with open(f"{proc}/net/{name}", encoding="ascii") as f:
                ports |= {int(w[1].rpartition(":")[2], 16) for w in map(str.split, f) if len(w) > 3 and w[3] == "0A"}
        except OSError:
            continue
    return ports


class Links:
    def __init__(self):
        self.before, self.when, self.there = {}, None, shutil.which("ss")

    def now(self, owners, clock=time.monotonic):
        """OWNERS: inode of a socket: process. Rates are bytes per second since the last time; nothing before the second one."""
        if not self.there:
            return {"why": "ss is not installed there: the package iproute (Fedora) or iproute2 (Ubuntu, Debian)", "near": [], "far": []}
        done = subprocess.run([self.there, "-HtneiO", "state", "established"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", timeout=10, check=False)
        if done.returncode:
            return {"why": done.stderr.strip()[-300:] or f"ss ended with code {done.returncode}", "near": [], "far": []}
        return self.sorted(parse(done.stdout), owners, listening(), clock())

    def sorted(self, rows, owners, ports, now):
        passed = now - self.when if self.when is not None else 0
        near, far, kept = [], {}, {}
        for r in rows:
            name = r["key"], r["ino"]
            kept[name] = r["sent"], r["got"], r["again"]
            old = self.before.get(name)
            up, down = (max(0, (r[k] - (old[n] if old else 0)) / passed) if passed > 0 else 0 for n, k in enumerate(("sent", "got")))
            pid = owners.get(r["ino"], 0)
            if r["near"] and len(near) < MOST:
                near.append({"key": r["key"], "pid": pid, "uid": r["uid"], "called": r["port"] in ports, "port": r["port"] if r["port"] in ports else r["other"], "up": round(up), "down": round(down),
                             "rtt": r["rtt"], "again": r["again"] - old[2] if old else 0})
            else:
                row = far.setdefault((pid, r["uid"] if not pid else 0), [0, 0, 0])
                far[pid, r["uid"] if not pid else 0] = [row[0] + up, row[1] + down, row[2] + 1]
        self.before, self.when = kept, now
        return {"near": near, "far": [[pid, uid, round(up), round(down), n] for (pid, uid), (up, down, n) in far.items()]}
# END links.py
