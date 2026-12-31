#!/usr/bin/env python3
"""Several ways to each node. When its usual address does not answer, another one is found, tested and used.

  scripts/xlab.sh node ways          test every way to every node; prints no addresses, so it can be published
  scripts/xlab.sh node ways NAME     the same for one node, with the addresses

The logic follows Reticulum, a network that needs no fixed addresses. No code was taken from it.
  * A node is its key, not its address. Here that is the key of its ssh server: whichever address is tried, ssh compares
    the key with the one you accepted for the node, and refuses everything else (HostKeyAlias).
  * A way counts as working only after a sign-in over it, as Reticulum marks a path responsive only after a proof.
  * Each way is unknown, working or not. One that fails is not forgotten: it is tried after the others.
  * Fewer hops come first. A way through another node is the last resort, like a Transport Node.
  * No more than one search in 20 s for a node.
  * A way that comes and goes is avoided for a while, and so are the ways to a network card that drops out again and again:
    they are taken only when no steady one works. How long, says the same count as in radios.py.
  * Link-local IPv6 needs no router and no DHCP, like AutoInterface.
Also: an address stays an addition to the usual one and never replaces it, and a way is used only once it has answered.
Both are faults that Haven had with Reticulum and describes in its list of changes (issue 588).
Attempts start 0.25 s apart, as in Happy Eyeballs. The way that is used now gets twice its usual time before another one
that works is preferred, so that a false alarm changes nothing.

Nothing here changes the network of any computer, needs root, or is installed on a node.
Ref: https://reticulum.network/manual/understanding.html
     https://github.com/markqvist/Reticulum/blob/master/RNS/Transport.py
     https://github.com/GlassHaven/Haven/blob/main/CHANGELOG.md
     https://www.rfc-editor.org/rfc/rfc8305#section-5
     https://man.openbsd.org/ssh_config#HostKeyAlias
"""
import concurrent.futures
import contextlib
import fcntl
import functools
import json
import math
import os
import re
import socket
import signal
import subprocess
import threading
import time

import network
import nodes
import radios

REST, APART, PATIENCE, KEPT = 20, 0.25, 4, 7 * 86400  # seconds: between searches, between attempts, for one attempt, and until an address is forgotten
LEAST = 2.5  # seconds that the used way gets at least
BACK = 3  # so many good tests in a row until the usual address is used again, so that it does not go to and fro
FILE = nodes.FILE.with_name("ways.json")
PLAIN = re.compile(r"[0-9a-fA-F:.]+(%[\w.-]{1,15})?")  # an address that a node reported, nothing that ssh could take for more
ORDER = {"cable": 0, "Wi-Fi": 1, "network": 2, "tunnel": 3}
seen = {"stamp": None, "all": {}}


def read():
    """All nodes' ways. Read again only when the file has changed."""
    try:
        stamp = FILE.stat().st_mtime_ns
        if stamp != seen["stamp"]:
            seen.update(all=json.loads(FILE.read_text()), stamp=stamp)
    except (OSError, ValueError):
        seen.update(all={}, stamp=None)
    return seen["all"]


def entry(node):
    """What is known about this node. Nothing, once you gave it another address."""
    mine = read().get(node["name"], {})
    return mine if mine.get("for") == [node["address"], node.get("port", ""), node.get("via", "")] else {}


@contextlib.contextmanager
def changing(node):
    """The helper and a command in a terminal may both write, so one waits for the other."""
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILE.with_name("ways.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        seen["stamp"] = None
        everything = dict(read())
        mine = {"for": [node["address"], node.get("port", ""), node.get("via", "")], "known": [], "now": "", "since": 0, "searched": 0, "good": 0, "tests": {}, **json.loads(json.dumps(entry(node)))}
        relay = split(mine["now"])[1]
        if relay and leads(relay):  # saved before 30 Dec 2026, see now(). Both begin at their usual address again
            mine.update(now="", good=0)
            everything[relay] = {**everything[relay], "now": "" if leads(relay) == node["name"] else everything[relay]["now"]}
        yield mine
        everything[node["name"]] = mine
        part = FILE.with_name(f"ways.json.{os.getpid()}")
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(everything, f, indent=1)
        os.replace(part, FILE)
        seen["stamp"] = None


def leads(name):
    """Through which other node the way to this one goes, as it is saved; "" when it needs none."""
    return split(read().get(name, {}).get("now", ""))[1]


def now(node):
    """The way that is used now: "" is the usual address. A way through a node that needs another node itself does not count. On
    30 Dec 2026 each of two nodes was to be reached through the other, and every command ended in "maximum recursion depth
    exceeded". A test gets there when both drop out at once: each search still sees the other node as reached directly."""
    way = entry(node).get("now", "")
    relay = split(way)[1]
    return "" if relay and leads(relay) else way


def learn(node, found):
    """Keep the addresses that the node itself reported over a connection that was proven to be to it."""
    today = int(time.time())
    new = {str(a["address"]): {k: str(a[k])[:60] for k in ("address", "card", "kind")} for a in found[:16] if PLAIN.fullmatch(str(a.get("address", "")))}
    old = {a["address"]: a for a in entry(node).get("known", [])}
    if not all(a in old and today - old[a].get("at", 0) < 3600 for a in new):
        with changing(node) as mine:
            # An address that is gone for the moment, such as that of a radio that is off, may come back. So it stays for a week.
            mine["known"] = [*({**a, "at": today} for a in new.values()), *(a for k, a in old.items() if k not in new and today - a.get("at", 0) < KEPT)][:16]
            keys = {w["key"] for w in ways(node, nodes.load(), mine["known"])}
            mine["tests"] = {k: t for k, t in mine["tests"].items() if k in keys or k == mine["now"]}
        return any(a not in old for a in new)
    return False


def split(way):
    """"192.168.4.9 via ws24" as its two parts"""
    address, _, relay = way.partition(" via ")
    return address, relay


@functools.lru_cache(maxsize=1)
def own_addresses(_):
    return network.addresses()


def ways(node, every, known=None):
    """All ways worth a try, the best first. The usual address is always the first."""
    mine, known = entry(node), known or entry(node).get("known", [])
    own = own_addresses(time.monotonic() // 15)  # the page asks often
    local = sorted({o["card"] for o in own if o["address"].startswith("fe80:")})  # other cards have no link-local address to speak from
    taken = {a["address"] for a in own} | {node["address"]}
    out = []
    for a in known:
        if a["address"] in taken:
            continue
        if a["address"].lower().startswith("fe80:"):  # such an address counts only together with the own card to use
            out += [{"key": f"{a['address']}%{c}", "kind": a["kind"] + ", no router needed", "card": a["card"], "hops": 1, "rank": 2.5} for c in local]
        else:
            out.append({"key": a["address"], "kind": a["kind"], "card": a["card"], "hops": 1, "rank": ORDER.get(a["kind"], 2)})
    for relay in every:
        if relay["name"] == node["name"] or relay.get("via") or nodes.is_here(relay) or split(now(relay))[1] or node.get("via", "").lower() == relay["name"].lower():
            continue
        last = entry(relay).get("tests", {}).get(now(relay))
        if last and not last["ok"]:
            continue
        there = [{"address": node["address"], "card": "", "kind": "the usual address"}, *(a for a in known if not a["address"].lower().startswith("fe80:"))]
        out += [{"key": f"{a['address']} via {relay['name']}", "kind": f"{a['kind']}, through {relay['name']}", "card": a["card"], "hops": 2, "rank": 4}
                for a in list({a["address"]: a for a in there}.values())[:4]]
    tests, shaky = mine.get("tests", {}), mine.get("restless", [])

    def order(w):
        last = tests.get(w["key"], {})
        return w["hops"], not last.get("ok", True), bool(held(last)) or w["card"] in shaky, w["rank"], last.get("ms") or 9999
    return [{"key": "", "kind": "the usual address", "card": "", "hops": 2 if node.get("via") else 1, "rank": -1}, *sorted(out, key=order)]


@functools.lru_cache(maxsize=64)
def alias(name, port):
    """Under which name ssh keeps the key of the usual address. Your own ~/.ssh/config counts, so ssh itself is asked."""
    said = subprocess.run(["ssh", "-T", "-G", *(["-p", port] if port else []), "--", name], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, timeout=10, check=False).stdout
    has = dict(line.split(" ", 1) for line in said.splitlines() if " " in line)
    host, port = has.get("hostname", name.rpartition("@")[2]), has.get("port", port or "22")
    return has.get("hostkeyalias") or (host if port == "22" else f"[{host}]:{port}")


def options(node, every, way, past=()):
    """For ssh: another address, but still the key of this node. The target stays the usual one, so your settings for it count.
    PAST: the nodes that are to be reached by means of this one."""
    address, relay = split(way)
    out = ["-o", "HostName=" + address.replace("%", "%%"), "-o", "HostKeyAlias=" + alias(nodes.target(node), node.get("port", ""))]
    if not relay:
        return [*out, "-o", "ProxyJump=none"]
    return out + through(nodes.find(relay, every), every, (*past, node["name"]))


# A connection to ARGV[1], port ARGV[2], in the input and output of a command: what "ssh -W" does, without the ssh server's consent.
PIPE = '''import os,socket,sys,threading
try: s=socket.create_connection((sys.argv[1],int(sys.argv[2])),4)
except OSError as e:
    import subprocess
    def ip(*a):
        try: return subprocess.run(["ip","-o",*a,sys.argv[1]],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True).stdout.split()
        except OSError: return []
    r=ip("route","get")
    n="; nobody" if "via" not in r and {"FAILED","INCOMPLETE"}&set(ip("neigh","show")) else ""
    c=r[r.index("dev")+1] if "dev" in r[:-1] else ""
    sys.exit("no connection to the next node: %s%s"%(e.strerror or e,c and " (%s %s%s)"%("a router behind" if "via" in r else "directly on",c,n)))
s.settimeout(None)
s.setsockopt(6,1,1)
def f():
    try:
        while 1:
            d=os.read(0,65536)
            if not d: break
            s.sendall(d)
        s.shutdown(1)
    except OSError: pass
threading.Thread(target=f,daemon=True).start()
try:
    while 1:
        d=s.recv(65536)
        if not d: break
        while d: d=d[os.write(1,d):]
except OSError: pass
os._exit(0)'''


def through(jump, every, past=()):
    """Like -J: the connection goes through another node, which may itself be reached another way or through a third one.
    "ssh -J" and "ssh -W" need the forwarding of the ssh server on that node. Its settings may forbid it, and so do some
    SELinux rules of Fedora 44 and later. A command that runs there as you may connect.
    Ref: https://man.openbsd.org/ssh_config#ProxyCommand and https://bugzilla.redhat.com/show_bug.cgi?id=2523732"""
    host, port = "XLAB-HOST", "XLAB-PORT"
    first = [*nodes.ssh(jump, every, "-T", share=False, past=past), nodes.shlex.join(["python3", "-c", PIPE]) + f" {host} {port}"]
    # Both ssh and the shell read this line. A % is doubled for ssh; only the place of the address and port are its own.
    return ["-o", "ProxyCommand=" + nodes.shlex.join(first).replace("%", "%%").replace(host, "%h").replace(port, "%p")]


def away(address):
    """Is there no road to it from here at all? The kernel knows without sending anything: this only chooses a route. Such a
    way is no fault of the node; for example this computer has no card in that Wi-Fi now."""
    try:
        family, kind, _, _, where = socket.getaddrinfo(address, 9, type=socket.SOCK_DGRAM)[0]
        with socket.socket(family, kind) as s:
            s.connect(where)
        return ""
    except OSError as exc:
        return exc.strerror or str(exc)


# What "ssh -v" says when a step of the sign-in is done, and what that step is.
STEPS = (("debug1: Connection established", "reaching it over the network"), ("debug1: Remote protocol version", "waiting for its ssh server"),
         ("debug1: SSH2_MSG_NEWKEYS received", "agreeing on keys"), ("Authenticated to ", "checking your key"), ("debug1: Exit status", "opening the session"))
SLOW = 3000  # ms, for each sign-in on the way


def listen(argv, limit, steps_there=STEPS):
    """Run ssh and write down when each step was done. Gives (code or None when time ran out, its own words, {step: ms}, the step that it was in)."""
    begun, last, words, steps, echo, late = time.monotonic(), 0, [], {}, False, []
    todo = list(steps_there)
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=nodes.quiet_env(), start_new_session=True)

    def stop():
        late.append(1)
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)  # and the ssh to a node in between
    clock = threading.Timer(limit, stop)
    clock.start()
    try:
        for raw in proc.stderr:
            line = raw.decode(errors="replace").rstrip()
            at = next((i for i, (mark, _) in enumerate(todo) if line.startswith(mark)), None)
            if at is not None:
                now_ms = round(1000 * (time.monotonic() - begun))
                steps[todo[at][1]], last, todo = now_ms - last, now_ms, todo[at + 1:]
            # ssh repeats the program that makes the connection, over several lines. Those are no messages.
            echo = "Executing proxy command" in line or echo and not line.startswith("debug1:")
            if not echo and not line.startswith(("debug1:", "Authenticated to ", "Transferred:", "Bytes per second:")):
                words.append(line)
        code = proc.wait()
    finally:
        clock.cancel()
        proc.stderr.close()
    return None if late else code, "\n".join(words), steps, todo[0][1] if todo else ""


def prove(node, every, way):
    """Sign in over this way. Only that counts: a bare answer may come from another computer that has the address now."""
    relay = split(way)[1] or not way and node.get("via", "")
    # Through another node there are two sign-ins, one after the other. With the time for one, ssh gave up before the node in between could say why.
    argv, begun = nodes.ssh(node, every, "-T", "-v", way=way, share=False, wait=10 if relay else PATIENCE) + ["true"], time.monotonic()
    # There, ssh does not say when it is connected, and the first thing that it hears comes after the whole sign-in to the node in between.
    code, words, steps, step = listen(argv, PATIENCE * 3, ((STEPS[1][0], f"getting there through {relay}"), *STEPS[2:]) if relay else STEPS)
    if code is None:
        return {"ok": False, "why": f"no sign-in within {PATIENCE * 3} s. It stopped at {step}"}
    if code != 255:
        return {"ok": True, "ms": round(1000 * (time.monotonic() - begun)), "why": "", "steps": steps}
    if at := relay and re.search(r"no connection to the next node: (.+?)(?: \((a router behind|directly on) ([^\s;]+)(; nobody)?\))?$", words, re.M):
        kind = next((a["kind"] for a in entry(node).get("known", []) if a["address"] == split(way)[0]), "")
        if at[2] == "a router behind" and kind == "tunnel":  # it asked its router for an address that exists only inside a tunnel
            return {"ok": False, "away": True, "why": f"{relay} is not in that tunnel"}
        return {"ok": False, "why": f"{relay} gets no connection to that address: {at[1]}" + (f" ({at[2]} its {at[3]}{', where no computer answers for that address' if at[4] else ''})" if at[2] else "")}
    state, text = nodes.why(words)
    if way and state in ("changed", "new"):
        text = "another computer answers there: its key is not that of this node, so nothing was sent"
    elif "UNKNOWN port" in text:  # how ssh names the other end when it was reached through a program
        text = f"no answer through {relay or 'the other node'}. It stopped at {step}"
    return {"ok": False, "why": text}


def slowest(row):
    """The step of a slow sign-in that took most of the time, or None."""
    return max(row["steps"].items(), key=lambda s: s[1]) if row.get("ok") and row.get("ms", 0) >= SLOW * row.get("hops", 1) and row.get("steps") else None


def verdict(name, rows):
    """All direct ways are slow, and in the same step: then it is not one of the networks, but one of the two computers. A sentence, or ""."""
    direct = [r for r in rows if r.get("ok") and r.get("hops") == 1]
    steps = {(slowest(r) or [""])[0] for r in direct}
    if len(direct) < 2 or len(steps) != 1 or "" in steps:
        return ""
    step = steps.pop()
    return f"All {len(direct)} direct ways to {name} are slow in the same step, {step}." + ("" if step == STEPS[0][1] else f" So it is no fault of one network: {name} was busy, or this computer (its load: {os.getloadavg()[0]:.1f} on {os.cpu_count()} processors).")


def attempt(node, every, way, wait):
    time.sleep(wait)
    if way["key"] and way["hops"] == 1 and (why := away(way["key"])):
        return {**way, "ok": False, "why": why, "away": True, "at": int(time.time())}
    return {**way, **prove(node, every, way["key"]), "at": int(time.time())}


def test(node, every, first=False):
    """Try the ways to this node. FIRST: stop as soon as one works. Gives (all that were tried, the best that works or None).
    Real sign-ins from the start: a connection that ends without one is a line in the journal of the node, and its sshd
    counts them against this computer. Ref: https://man.openbsd.org/sshd_config#PerSourcePenalties"""
    todo, used, rows = ways(node, every), now(node), []
    grace = max(LEAST, 2 * entry(node).get("tests", {}).get(used, {}).get("ms", 0) / 1000)
    for group in ([w for w in todo if w["hops"] == 1 or not w["key"]], [w for w in todo if w["hops"] > 1 and w["key"]]):
        if not group:
            continue
        pool, begun = concurrent.futures.ThreadPoolExecutor(min(6, len(group))), time.monotonic()
        jobs = [pool.submit(attempt, node, every, w, i * APART) for i, w in enumerate(group)]
        try:
            if not first:
                rows += [j.result() for j in jobs]
                continue
            mine = next((j for j, w in zip(jobs, group) if w["key"] == used), None)
            while True:
                done = [j.result() for j in jobs if j.done()]
                fine = next((r for r in done if r["ok"]), None)
                patient = mine and not mine.done() and time.monotonic() - begun < grace
                if fine and not patient or len(done) == len(jobs):
                    rows += done
                    break
                time.sleep(0.05)
        finally:
            pool.shutdown(wait=not first, cancel_futures=True)
        if first and any(r["ok"] for r in rows):
            break
    # When only some were waited for, one that has not answered yet was too slow.
    if first and used not in {r["key"] for r in rows}:
        rows.append({"key": used, "ok": False, "why": f"no sign-in within {grace:.1f} s", "at": int(time.time())})
    return rows, next((r["key"] for w in todo for r in rows if r["key"] == w["key"] and r["ok"]), None)


def carried(node, way, mbit):
    """Keep how much this way carried."""
    with changing(node) as mine:
        mine["carry"] = {**{k: v for k, v in mine.get("carry", {}).items() if time.time() - v[1] < KEPT}, way: [mbit, int(time.time())]}


def took(node, way=None):
    """Bytes a second that this way carried when it was measured last, or 0 if that is too long ago."""
    speed, at = entry(node).get("carry", {}).get(now(node) if way is None else way, (0, 0))
    return speed * 125000 if time.time() - at < KEPT else 0


def reach(node, way=None):
    """The address for packets of a live picture, if this computer has to use another one than the node itself says: such an address counts
    only together with the own card. Through another node there is no way for them."""
    way = now(node) if way is None else way
    return split(way)[0] if way.lower().startswith("fe80:") else ""


def widest(node, much=1.3):
    """The way for a live picture: another one than the used, if that carried clearly more when it was measured last and still
    works. The usual choice goes by the sign-in, and that can be quick over a way that carries little."""
    mine = entry(node)
    used, tests = mine.get("now", ""), mine.get("tests", {})
    fresh = {k: v[0] for k, v in mine.get("carry", {}).items() if time.time() - v[1] < KEPT}
    cards = {a["address"]: a["card"] for a in mine.get("known", [])}
    fine = [k for k in fresh if k != used and not split(k)[1] and tests.get(k, {}).get("ok") and not held(tests[k]) and cards.get(k.partition("%")[0]) not in mine.get("restless", [])]
    best = max(fine, key=fresh.get, default=None)
    return best if best is not None and used in fresh and fresh[best] >= fresh[used] * much else None


def held(last, at=None):
    """Did this way come and go too often? Gives the seconds until it counts as steady, or 0."""
    count = radios.faded(last.get("worn", 0), (at or time.time()) - last.get("at", 0))
    return max(1, round(radios.HALF * math.log2(count / radios.STEADY))) if last.get("held") and count >= radios.STEADY else 0


def note(mine, result):
    """Keep the result of a test. From working to not working is what counts; a way that stays dead is not restless."""
    old = mine["tests"].get(result["key"], {})
    count = radios.faded(old.get("worn", 0), result["at"] - old.get("at", 0))
    was = bool(held(old, result["at"]))
    if old.get("ok") and not result["ok"] and not result.get("away"):
        count = min(radios.MOST, count + radios.DROP)
    new = {k: result[k] for k in ("ok", "ms", "why", "at", "away", "steps") if k in result}
    if count >= 1:
        new.update(worn=round(count), held=was or count >= radios.UNSTABLE)
    mine["tests"][result["key"]] = new


def steady(node, shaky):
    """Which network cards of the node drop out again and again, from what it said itself."""
    if sorted(shaky) != entry(node).get("restless", []) and entry(node):
        with changing(node) as mine:
            mine["restless"] = sorted(shaky)


def recover(node, every, told=None, patient=True):
    """The node does not answer. Find a way that works and use it from now on. Gives a sentence about what changed, or ""."""
    if patient and time.time() - entry(node).get("searched", 0) < REST:
        return ""
    before = now(node)
    with changing(node) as mine:
        mine["searched"] = time.time()
    rows, best = test(node, every, first=True)
    if best and split(best)[1]:
        # Only a way through another node works. That node answers, so this computer is connected now. If it was not a moment ago,
        # nothing is wrong with the direct way. Every byte would travel twice, so ask the direct one once more.
        key = "" if split(before)[1] else before
        again = {"key": key, "at": int(time.time()), **prove(node, every, key)}
        rows = [*(r for r in rows if r["key"] != key), again]
        best = key if again["ok"] else best
    return settle(node, rows, best, before, told)


def settle(node, rows, best, before=None, told=None):
    """Keep what a test found. If the way that is used now failed and another one works, use that one. Gives a sentence then."""
    with changing(node) as mine:
        if told:
            told(rows)
        for r in rows:
            note(mine, r)
        before = mine["now"] if before is None else before
        # Meanwhile another search may have chosen a way to the node in between that leads through a node. Under this lock it shows.
        best = next((k for k in [best, *(r["key"] for r in rows if r["ok"])] if k is not None and not (split(k)[1] and leads(split(k)[1]))), None)
        failed = next((r for r in rows if r["key"] == before), {"ok": False, "why": "it failed"})
        if best is None or best == before or mine["now"] != before or failed["ok"]:
            return ""
        mine.update(now=best, since=time.time(), good=0)
    return said(node, best, f"{'its usual address' if before == '' else 'the way used until now'} does not answer: {failed['why']}")


def back(node, every, told=None):
    """While another way is used: is the usual address well again? Only after several good tests in a row is it used again,
    and not as long as it counts as one that comes and goes."""
    result = {"key": "", "at": int(time.time()), **prove(node, every, "")}
    if told:
        told([result])
    with changing(node) as mine:
        note(mine, result)
        mine["good"] = mine["good"] + 1 if result["ok"] else 0
        if not mine["now"] or mine["good"] < BACK or held(mine["tests"][""]):
            return ""
        mine.update(now="", since=time.time(), good=0)
    return said(node, "", f"its usual address answered {BACK} times in a row")


def said(node, way, why):
    place = "its usual address" if not way else describe(node, way)
    return f"{node['name']} is now reached by {place}, because {why}"


def describe(node, way):
    row = next((w for w in ways(node, nodes.load()) if w["key"] == way), None)
    return f"{way} ({row['kind']}{', ' + row['card'] + ' there' if row['card'] else ''})" if row else way


def view(node, every):
    """For the page: every way that is known, and what its last test said."""
    mine = entry(node)
    if not mine.get("known") and not mine.get("tests"):
        return None
    tests = mine.get("tests", {})
    rows = [{"key": w["key"], "address": w["key"] or node["address"], "kind": w["kind"], "card": w["card"], "hops": w["hops"], **tests.get(w["key"], {}), "held": held(tests.get(w["key"], {}))} for w in ways(node, every)]
    return {"now": now(node), "since": mine.get("since", 0), "slow": verdict(node["name"], rows), "rows": [{**r, "slowest": slowest(r)} for r in rows]}


def show(node, every, addresses=True):
    """Test all of them and print the result. Gives False when none works."""
    try:
        learn(node, json.loads(nodes.ask(node, every, "network", again=False))["addresses"])
    except (nodes.Problem, ValueError, KeyError):
        pass  # it does not answer; what is known from before is tested
    rows, best = test(node, every)
    settle(node, rows, best)
    used, far = now(node), sum(bool(r.get("away")) for r in rows)
    fine = sum(r["ok"] for r in rows)
    print(f"[{'SUCCESS' if fine else 'FAILURE'}] {node['name']}: {fine} of {len(rows) - far} ways work" + (f"; {far} more {'is' if far == 1 else 'are'} in networks that this computer, or the node in between, is not in now" if far else "") + ("" if fine else ". It may be off or asleep"), flush=True)
    for r in sorted(rows, key=lambda r: bool(r.get("away"))):
        name = f"{r['key'] or node['address']} ({r['kind']}{', ' + r['card'] + ' there' if r['card'] else ''})" if addresses else r["kind"]
        most = slowest(r)
        print(f"  {'works' if r['ok'] else 'away ' if r.get('away') else 'no   '}  {name}" + (f", sign-in takes {r['ms']} ms" + (f", {most[1]} of them for {most[0]}" if most else "") if r["ok"] else f": {r['why'] if addresses else PLACES.sub('(address)', r['why'])}") + ("  <- used" if r["key"] == used and fine else ""), flush=True)
    if words := verdict(node["name"], rows):
        print(f"  [INFO] {words}", flush=True)
    return fine > 0


PLACES = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{0,4}){2,7}(?:%[\w.-]+)?")
# END paths.py
