#!/usr/bin/env python3
"""The network of this computer, as far as another node needs it: at which addresses this one can be reached, and what the
Wi-Fi watchdog of opencode-deepseek-jev says, if it runs here. It only reads.

Ref: https://man7.org/linux/man-pages/man8/ip-address.8.html
     https://github.com/swipswaps/opencode-deepseek-jev/blob/main/scripts/maintenance/node-net-watchdog.py
"""
import glob
import ipaddress
import json
import os
import re
import subprocess
import time

INSIDE = re.compile(r"(docker|br-|veth|virbr|cni|podman|lxc|lxd|vnet|tap)")  # bridges to containers and virtual computers
OVERLAYS = [ipaddress.ip_network(n) for n in ("200::/7", "fc00::/7")]  # Yggdrasil, and private IPv6 such as Tailscale's
# Where node-net-watchdog.py puts its state, in its own order.
JEV = [*filter(None, [os.environ.get("NODE_NET_STATE_DIR")]), "/mnt/nvme/syswatch", "/var/lib/syswatch", os.path.expanduser("~/.local/state/syswatch")]
STATE, EVENTS = "node-network-watchdog.json", "node-network-events.jsonl"


def kind(name, root="/sys/class/net"):
    if os.path.isdir(f"{root}/{name}/wireless") or os.path.exists(f"{root}/{name}/phy80211"):
        return "Wi-Fi"
    return "cable" if os.path.exists(f"{root}/{name}/device") else "network"


def addresses(text=None, look=kind):
    """Own addresses that another computer could use. Link-local IPv6 ones count too: a network card has one without a
    router, DHCP or Internet, which is how Reticulum's AutoInterface finds its neighbours.
    Ref: https://reticulum.network/manual/interfaces.html and https://www.rfc-editor.org/rfc/rfc4291#section-2.5.6"""
    if text is None:
        try:
            text = subprocess.run(["ip", "-j", "address", "show", "up"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=5, check=False).stdout
        except (OSError, subprocess.TimeoutExpired):
            return []
    out = []
    for card in json.loads(text or "[]"):
        name = card.get("ifname", "")
        if not name or "LOOPBACK" in card.get("flags", ()) or INSIDE.match(name) or "NO-CARRIER" in card.get("flags", ()):
            continue
        tunnel = "POINTOPOINT" in card["flags"]
        for a in card.get("addr_info", ()):
            try:
                ip = ipaddress.ip_address(a.get("local", ""))
            except ValueError:
                continue
            # A public IPv6 address of a home computer is nobody else's business, so it is left out.
            if ip.version == 6 and (tunnel or not ip.is_link_local) and not any(ip in n for n in OVERLAYS):
                continue
            if ip.version == 6 and a.get("dadfailed"):
                continue
            out.append({"address": str(ip), "card": name, "kind": "tunnel" if tunnel else look(name)})
    return out


def folder():
    """The newest state of the watchdog, if there is one. It can lie in one of several places."""
    found = [(os.path.getmtime(f), f) for d in JEV for f in glob.glob(f"{glob.escape(d)}/{STATE}")]
    return os.path.dirname(max(found)[1]) if found else ""


def short(text, most=600):
    """Not longer than that, and cut between two words."""
    return text if len(text) <= most else text[:most].rpartition(" ")[0] + " …"


def watchdog():
    """What node-net-watchdog.py found last. Its reasons are passed on word for word."""
    try:
        path = folder() + "/" + STATE
        with open(path, encoding="utf-8", errors="replace") as f:
            said = json.load(f)
        return {"overall": str(said.get("overall", "")), "card": str(said.get("primary_if") or ""), "why": [short(str(w)) for w in (said.get("why") or [])[:4]],
                "radios": {str(k)[:20]: str((v or {}).get("state", ""))[:30] for k, v in list((said.get("radios") or {}).items())[:8]}, "at": int(os.path.getmtime(path))}
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def event(line, path):
    """One line of its event log as a message. The text is the line itself."""
    try:
        said = json.loads(line)
        what, now = str(said["type"]), str(said.get("overall") or (said.get("attempt") or {}).get("after_overall") or "")
        at = float(said.get("ts_ms") or 0) / 1000 or time.time()
        bad = (said.get("attempt") or said).get("ok") is False
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    level = 3 if now == "offline" or what == "recovery" and bad else 5 if now in ("healthy", "") else 4
    return {"at": at, "last": at, "times": 1, "level": level, "source": path, "who": "node-net-watchdog", "unit": "", "pid": 0, "text": line}


def report():
    return {"addresses": addresses(), "watchdog": watchdog()}


if __name__ == "__main__":
    print(json.dumps(report(), indent=1))
# END network.py
