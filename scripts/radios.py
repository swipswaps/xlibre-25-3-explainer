#!/usr/bin/env python3
"""The network cards of this computer, step by step: is it on, has it joined a network, has it an address, does the router
answer, is the Internet behind it? The first step that fails is where to look. And: connect a card again.

  scripts/xlab.sh node radios [NAME]               the cards of every node, or of one. "here" is this computer
  scripts/xlab.sh node radio NAME connect CARD     connect it again
  scripts/xlab.sh node radio NAME search CARD      look for Wi-Fi networks
  scripts/xlab.sh node radio NAME auto CARD        let its networks connect by themselves again
  scripts/xlab.sh node radio NAME adopt CARD       let it use the saved network of a card that is gone

Adapted from node-net-watchdog.py of opencode-deepseek-jev, by the same owner: the names of the states, the rules that find
causes in the journal, the reading of "iw", the ping through one card, and connecting again with nmcli. Changed here:
  * A router that ignores pings is no fault when the Internet answers behind it. NetworkManager tests that for each card.
  * Causes are looked for in the last hour, among the lines of the kernel, NetworkManager and wpa_supplicant only.
  * A card is connected again only when you say so, never the one that this connection runs over, and none that works.
    opencode-deepseek-jev repairs by itself; two that repair the same card would work against each other.
  * A card that works at this moment but keeps dropping out is called unstable. Each time counts 1000, which halves every
    15 minutes: from 2000 on it is unstable, and below 750 it is steady again. So one drop is no alarm, and one good minute
    is no all-clear. That is how routers treat a route that comes and goes.

Ref: https://www.rfc-editor.org/rfc/rfc2439 (route flap damping) and https://www.rfc-editor.org/rfc/rfc7196
     https://networkmanager.dev/docs/api/latest/nmcli.html
     https://networkmanager.dev/docs/api/latest/NetworkManager.conf.html (connectivity)
     https://wireless.docs.kernel.org/en/latest/en/users/documentation/iw.html
"""
import concurrent.futures
import json
import math
import os
import re
import subprocess
import time

import messages

PLACES = re.compile(r"\d+(?:\.\d+){3}")
STEPS = ("on", "joined", "address", "router", "internet")
CARD = re.compile(r"[A-Za-z0-9_.:-]{1,15}")
KINDS = {"wifi": "Wi-Fi", "ethernet": "cable"}
DROP, HALF, UNSTABLE, STEADY, MOST = 1000, 900, 2000, 750, 12000  # what one drop counts, seconds until it counts half, the two limits, and the most
APART = 30  # seconds: many lines of the journal belong to one drop
AGAIN, WEAK = 26, -78  # percent sent again and dBm from which a card is at risk: NODE_NET_RETRY_WARN (35 of 100 that arrived) and NODE_NET_SIGNAL_WARN
DIRECT = ("mesh-direct-", "wifi-backchannel-")  # links of opencode-deepseek-jev from card to card: they have no router
# From EVIDENCE_RULES of node-net-watchdog.py: what a line of the journal says about a card.
RULES = [(text, re.compile(rule, re.I)) for text, rule in (
    ("the access point dropped it, because it did not answer", r"DISASSOC_LOW_ACK|Reason: 34=DISASSOC|reason=34"),
    ("the signal of the access point was lost", r"beacon loss|beacon.*lost"),
    ("the USB card was reset or came anew", r"usb .*reset|deregistering interface driver|renamed from wlan|reset high-speed usb"),
    ("the network was not found", r"ssid-not-found|SSID-TEMP-DISABLED"),
    ("joining took too long", r"association took too long|supplicant-timeout|link timed out"),
    ("the router gave no address", r"state changed no lease|dhcp4.*timeout|dhcp.*timed out"),
    ("connecting failed", r"Activation: failed|failed for connection"),
    ("it was disconnected", r"state change: .*-> disconnected|CTRL-EVENT-DISCONNECTED|deauthenticating from"),
)]
WHAT = {"connect": "connect it again", "search": "look for networks", "auto": "let its networks connect by themselves", "adopt": "let it use the saved network of a card that is gone"}
counted = {}  # card: packets sent and sent again until the last look


def run(*argv, seconds=8):
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, "LC_ALL": "C.UTF-8"}, timeout=seconds, check=False)
        return done.returncode, done.stdout.decode(errors="replace").strip()
    except FileNotFoundError:
        return 127, f"{argv[0]} is not installed there"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 124, str(exc)


def fields(line):
    """One line of nmcli -t: a colon that belongs to a value has a backslash before it."""
    return [re.sub(r"\\(.)", r"\1", part) for part in re.split(r"(?<!\\):", line)]


def devices(text):
    """nmcli -t device show: one block for each card, an empty line between them."""
    out = []
    for block in re.split(r"\n\s*\n", text):
        d = {}
        for line in block.splitlines():
            key, colon, value = line.partition(":")
            if colon:
                d.setdefault(key.split("[")[0], value.replace("\\:", ":"))
        if d.get("GENERAL.DEVICE"):
            out.append(d)
    return out


def station(text):
    """iw dev CARD station dump: how well the access point is heard, and how much had to be sent again."""
    def number(name):
        found = re.search(rf"^\s*{name}:\s*(-?\d+)", text, re.M)
        return int(found[1]) if found else None
    return {"signal": number("signal"), "sent": number("tx packets"), "again": number("tx retries")}


def resent(card, sent, again):
    """How many of 100 packets were sent again, since the last look if enough were sent. The counters run since the card joined."""
    if not sent or again is None:
        return None
    before = counted.get(card, (0, 0))
    counted[card] = (sent, again)
    new, more = sent - before[0], again - before[1]
    if new < 100 or more < 0:
        new, more = sent, again
    return round(100 * more / (new + more))


def risk(signal, again):
    """It works, but not well. In words, or nothing."""
    return " and ".join(filter(None, (f"it is heard only weakly ({signal} dBm)" if signal and signal <= WEAK else "", f"{again} of 100 packets had to be sent again" if again and again >= AGAIN else "")))


def ping(card, router):
    code, text = run("ping", "-n", "-q", "-I", card, "-c", "2", "-i", "0.2", "-W", "1", router, seconds=5)
    found = re.search(r"= [\d.]+/([\d.]+)/", text)
    return code == 0, float(found[1]) if found else None


def judge(d, about=None, answers=None, direct=False):
    """How many steps work, the name of the state as opencode-deepseek-jev has it, and one sentence about the first that does not."""
    state, reason = int((re.match(r"\d+", d.get("GENERAL.STATE", "")) or ["0"])[0]), re.sub(r"^\d+ \((.*)\)$", r"\1", d.get("GENERAL.REASON", ""))
    net = d.get("GENERAL.IP4-CONNECTIVITY", "")
    wifi, address, router = d.get("GENERAL.TYPE") == "wifi", d.get("IP4.ADDRESS", ""), d.get("IP4.GATEWAY", "")
    if state < 20:
        return 0, "unmanaged", "NetworkManager does not look after it"
    if state < 30:
        return 0, "down", "it is switched off or has no driver ready" if wifi else "no cable is plugged in"
    if state == 30:
        return 1, "down", "it has joined no network"
    if state == 120:
        return 1, "down", "connecting failed" + (f": {reason}" if reason and reason != "No reason given" else "")
    if state < 70:
        return 1, "connecting", "it is trying to join a network"
    if state < 100 or not address:
        return 2, "attached_no_ip", "it has joined, but got no address from the router"
    if direct:
        return 3, "direct", ""
    if not router:
        return 3, "attached_no_default", "it has an address, but no router was named, so it reaches only its own network"
    online = net.startswith("4")
    if not answers and not online:
        return 3, "attached_no_path", f"its router {router} does not answer"
    if online:
        return 5, "healthy", ""
    if net.startswith("2"):
        return 4, "portal", "the network wants you to sign in on a web page first"
    if net.startswith(("1", "3")):
        return 4, "no_internet", "its router answers, but the Internet behind it does not"
    return 4, "healthy", ""  # NetworkManager does not test it here, so nothing is said about it


def look(why=False):
    code, text = run("nmcli", "-t", "-f", "GENERAL,IP4.ADDRESS,IP4.GATEWAY", "device", "show")
    if code:
        return {"cards": [], "why": text[-200:]}
    all_cards = [d for d in devices(text) if d.get("GENERAL.TYPE") in KINDS and not d["GENERAL.DEVICE"].startswith(("veth", "p2p-"))]
    _, routes = run("ip", "-j", "route", "show", "default")
    try:
        first = {}
        for r in sorted(json.loads(routes or "[]"), key=lambda r: r.get("metric", 0)):
            first.setdefault(r.get("dev"), r.get("metric", 0))
    except ValueError:
        first = {}

    def one(d):
        name, wifi = d["GENERAL.DEVICE"], d["GENERAL.TYPE"] == "wifi"
        air = station(run("iw", "dev", name, "station", "dump")[1]) if wifi and d.get("IP4.ADDRESS") else {}
        if air:
            air["again"] = resent(name, air.pop("sent"), air["again"])
            air["risk"] = risk(air["signal"], air["again"])
        answers, ms = ping(name, d["IP4.GATEWAY"]) if d.get("IP4.GATEWAY") else (None, None)
        direct = d.get("GENERAL.CONNECTION", "").startswith(DIRECT)
        step, state, text = judge(d, air, answers, direct)
        return {"card": name, "kind": KINDS[d["GENERAL.TYPE"]], "usb": "/usb" in os.path.realpath(f"/sys/class/net/{name}/device"), "network": d.get("GENERAL.CONNECTION", ""), "step": step, "state": state, "why": text,
                "address": d.get("IP4.ADDRESS", "").split("/")[0], "router": ms, "quiet": bool(answers is False and step == 5), "internet": {"4": True, "0": None, "": None}.get(d.get("GENERAL.IP4-CONNECTIVITY", "")[:1], False),
                "order": list(first).index(name) + 1 if name in first else 0, **air}
    # Cables that are not plugged in and containers' cards say nothing about how this computer is reached.
    all_cards = [d for d in all_cards if d["GENERAL.TYPE"] == "wifi" or not d.get("GENERAL.STATE", "").startswith(("10 ", "20 "))]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        cards = sorted(pool.map(one, all_cards), key=lambda c: (c["order"] or 99, c["card"]))
    out = {"cards": cards, "why": ""}
    if any(c["kind"] == "Wi-Fi" and c["step"] < 2 for c in cards):
        out["asleep"] = asleep()
    return listen(out) if why else out


def listen(found, text=None, now=None):
    """Add what the journal of the last hour says: the causes, and which cards keep dropping out."""
    names, now = [c["card"] for c in found["cards"]], now or time.time()
    lines = list(events(names, journal() if text is None else text, now))
    found["causes"] = causes(lines)
    for c in found["cards"]:
        c["drops"] = moments([at for card, _, at, _ in lines if card == c["card"]])[-60:]
        c["restless"] = unrest(c["drops"], now)
    return found


def watching():
    """Look again and again. The journal is read only each fifth time; in between, what it said last still counts."""
    n, said, shaky = 0, [], {}
    while True:
        found = look()
        if n % 5 == 0:
            listen(found)
            said, shaky = found["causes"], {c["card"]: {k: c[k] for k in ("drops", "restless")} for c in found["cards"]}
        else:
            found["causes"] = said
            for c in found["cards"]:
                c.update(shaky.get(c["card"], {}))
        n += 1
        yield found


def faded(count, seconds):
    return count * 0.5 ** (max(0, seconds) / HALF)


def moments(times):
    """When it dropped out: the first line of each time."""
    out = []
    for at in sorted(times):
        if not out or at - out[-1] >= APART:
            out.append(round(at))
    return out


def unrest(times, now):
    """From the moments of trouble of one card: does it keep dropping out? Gives how often, and in how many seconds it counts as
    steady if nothing more happens. Nothing for a steady card. The moments are played through anew each time, so nothing is stored."""
    count, last, shaky, times = 0, None, False, moments(times)
    for at in times:
        count = faded(count, at - (at if last is None else last))
        shaky = shaky and count >= STEADY
        count, last = min(MOST, count + DROP), at
        shaky = shaky or count >= UNSTABLE
    count = faded(count, now - (now if last is None else last))
    return {"drops": len(times), "calm": round(HALF * math.log2(count / STEADY))} if shaky and count >= STEADY else None


def asleep():
    """Wi-Fi networks that are saved but do not connect by themselves. The watchdog of opencode-deepseek-jev switches this off
    for a second card that disturbs, and does not switch it on again. To which card each belongs, if it says so."""
    code, text = run("nmcli", "-t", "-f", "UUID,TYPE,AUTOCONNECT", "connection", "show")
    if code:
        return []
    ids = [f[0] for f in map(fields, text.splitlines()) if len(f) == 3 and f[1] == "802-11-wireless" and f[2] == "no"][:20]
    out = []
    for uuid in ids:
        found = [fields(line) for line in run("nmcli", "-t", "-f", "connection.id,connection.interface-name,802-11-wireless.mac-address,802-11-wireless.mode", "connection", "show", uuid)[1].splitlines()]
        has = {f[0]: ":".join(f[1:]) for f in found if len(f) > 1}
        if has.get("802-11-wireless.mode") == "ap" or has.get("connection.id", "").startswith(DIRECT):
            continue  # an access point of its own must not start by itself
        card = has.get("connection.interface-name", "") or card_of(has.get("802-11-wireless.mac-address", ""))
        # A USB card gets another name in another port, and a network that is saved for the old name is never used again.
        out.append({"uuid": uuid, "network": has.get("connection.id", ""), "card": card, "gone": bool(card) and not os.path.exists(f"/sys/class/net/{card}")})
    return out


def card_of(mac, root="/sys/class/net"):
    for name in os.listdir(root) if mac and os.path.isdir(root) else ():
        try:
            with open(f"{root}/{name}/address") as f:
                if f.read().strip().lower() == mac.lower():
                    return name
        except OSError:
            continue
    return ""


def journal():
    said = run(*messages.gently("journalctl", "--since", "-1h", "--no-pager", "-o", "short-unix", "-t", "kernel", "-t", "NetworkManager", "-t", "wpa_supplicant"), seconds=15)[1]
    return "\n".join(said.splitlines()[-3000:])  # why not -n: messages.journal


def events(cards, text, now):
    """Each line that says why a card failed: (card, what, when, the line)."""
    for line in text.splitlines():
        what = next((name for name, rule in RULES if rule.search(line)), None)
        if not what:
            continue
        card = next((c for c in cards if re.search(rf"(?<![\w.-]){re.escape(c)}(?![\w-])", line)), "")
        at = re.match(r"\d+(?:\.\d+)?", line)
        yield card, what, float(at[0]) if at else now, line.partition(" ")[2][:400]


def causes(lines):
    """The same, counted, with the newest line word for word."""
    found = {}
    for card, what, at, line in lines:
        old = found.setdefault((card, what), {"card": card, "what": what, "times": 0})
        old.update(times=old["times"] + 1, at=at, line=line)
    return sorted(found.values(), key=lambda r: -r["times"])[:12]


def carries(card, cards):
    """Does the ssh connection that asks this run over that card? Then changing the card would cut it."""
    there = (os.environ.get("SSH_CONNECTION", "").split() + [""] * 4)[2]
    mine = next((c for c in cards if c["card"] == card), {})
    if not there or not mine:
        return False
    return there == mine["address"] or (all(there != c["address"] for c in cards) and mine["order"] == 1)  # through the mesh, which uses the first card


def commands(action, card, cards, sleeping=()):
    network = next((c["network"] for c in cards if c["card"] == card), "")
    if action == "connect":
        return [["nmcli", "--wait", "20", *(("connection", "up", "id", network, "ifname", card) if network else ("device", "connect", card))]]
    if action == "search":
        return [["nmcli", "device", "wifi", "rescan", "ifname", card]]
    if action == "adopt":
        uuid = next((s["uuid"] for s in sleeping if s.get("gone")), "")
        return [["nmcli", "connection", "modify", "uuid", uuid, "connection.interface-name", card, "connection.autoconnect", "yes"], ["nmcli", "--wait", "20", "connection", "up", "uuid", uuid, "ifname", card]] if uuid else []
    return [["nmcli", "connection", "modify", "uuid", s["uuid"], "connection.autoconnect", "yes"] for s in sleeping if s["card"] in ("", card)]


def prepare(action, card):
    """The commands for it, or the reason why it is not done."""
    if action not in WHAT or not CARD.fullmatch(card):
        raise SystemExit("unknown action")
    before = look()
    if before["why"]:
        raise SystemExit(before["why"])
    mine = next((c for c in before["cards"] if c["card"] == card), None)
    if not mine:
        raise SystemExit(f"there is no card {card} here now")
    if action in ("connect", "adopt") and mine["state"] in ("healthy", "direct"):
        raise SystemExit(f"{card} works, so it is left alone")
    if action in ("connect", "adopt") and carries(card, before["cards"]):
        raise SystemExit(f"this connection runs over {card}, so connecting it again would cut it. Reach the node another way first, or do it at its own keyboard")
    todo = commands(action, card, before["cards"], before.get("asleep", ()))
    if not todo:
        raise SystemExit("no saved Wi-Fi network belongs to a card that is gone" if action == "adopt" else "every saved Wi-Fi network connects by itself already")
    return todo


def act(action, card):
    """Do it with the rights of this login, and say what came of it."""
    todo = prepare(action, card)
    for argv in todo:
        code, text = run(*argv, seconds=30)
        if code and re.search(r"[Nn]ot authorized|[Ii]nsufficient privileges|access denied", text):
            raise SystemExit("NEEDS-ADMIN an administrator has to allow this there")
        if code:
            raise SystemExit(f"nmcli says: {text}" if text else f"nmcli ended with code {code}")
    return outcome(action, card, len(todo))


def outcome(action, card, n=1):
    if action == "search":
        return f"{card} looks for networks"
    if action == "auto":
        return "a saved Wi-Fi network connects by itself again" if n == 1 else f"{n} saved Wi-Fi networks connect by themselves again"
    after = {"why": "it is gone now", "state": ""}
    for _ in range(5):  # an answer of nmcli is no proof; what the card can do is
        after = next((c for c in look()["cards"] if c["card"] == card), after)
        if after["state"] in ("healthy", "direct"):
            return f"{card} works again: {after['network']}"
        time.sleep(2)
    raise SystemExit(f"{card} was connected again, but {after['why']}")


def show(found):
    for c in found["cards"]:
        good = c["state"] in ("healthy", "direct")
        steps = " > ".join(("" if n < c["step"] else "NOT " if n == c["step"] and not good else "? ") + s for n, s in enumerate(STEPS) if n <= c["step"])
        air = (f", signal {c['signal']} dBm" if c.get("signal") else "") + (f", {c['again']} % sent again" if c.get("again") is not None else "")
        print(f"  {'no   ' if not good else 'shaky' if c.get('restless') else 'works'}  {c['card']} ({c['kind']}{', USB' if c['usb'] else ''}): {steps}{air}{'  <- first' if c['order'] == 1 else ''}")
        if c["why"]:
            print("         " + PLACES.sub("(address)", c["why"]))
        if c.get("restless"):
            print(f"         unstable: it dropped out {c['restless']['drops']} times in the last hour. It counts as steady after {max(1, c['restless']['calm'] // 60)} minutes without trouble")
        if c.get("risk"):
            print("         at risk: " + c["risk"])
    for r in found.get("causes", ()):
        print(f"         {r['card'] or 'some card'}: {r['what']}, {r['times']} times in the last hour")
    for s in found.get("asleep", ()):
        print(f"         one saved Wi-Fi network{' of ' + s['card'] if s['card'] else ''} does not connect by itself" + (". There is no such card now: a USB card has another name in another port" if s.get("gone") else ""))
    if found["why"]:
        print(f"[INFO] {found['why']}")


def main(words):
    if words == ["look"]:
        print(json.dumps(look()))
    elif words == ["causes"]:
        print(json.dumps(look(why=True)))
    elif words == ["show"]:
        show(look(why=True))
    elif len(words) == 3 and words[0] == "act":
        print(act(*words[1:]))
    elif len(words) == 3 and words[0] == "plan":
        print(json.dumps(prepare(*words[1:])))
    elif len(words) == 4 and words[0] == "outcome":
        print(outcome(words[1], words[2], int(words[3])))
    else:
        raise SystemExit("unknown operation")
# END radios.py
