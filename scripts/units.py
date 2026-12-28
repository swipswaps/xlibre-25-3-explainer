#!/usr/bin/env python3
"""A service of systemd on this computer: what it is, what starts it, and what it said; and stopping or switching it off.
Used by the task manager for what comes again and again, on any node (node_agent.py unit).

Yours are controlled with your own rights. Those of the system need an administrator: then the page gets the command for a
terminal there, and nothing here asks for a password.
What a timer starts comes back as long as the timer runs, so what is stopped or switched off is then the timer.
Ref: https://www.freedesktop.org/software/systemd/man/latest/systemctl.html and
     https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html
"""
import os
import re
import shutil
import subprocess

NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9:_.\\@-]{0,200}\.(service|timer|socket|path)")
FIELDS = ("Id", "LoadState", "Description", "ActiveState", "SubState", "Result", "NRestarts", "Restart", "UnitFileState", "FragmentPath", "ExecStart", "TriggeredBy")
WHAT = {"stop": ("stop",), "start": ("start",), "restart": ("restart",), "off": ("disable", "--now"), "on": ("enable", "--now")}


def systemctl(scope, *words):
    """The code and all that it says."""
    env = {**os.environ, "LC_ALL": "C.UTF-8", "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"}
    try:
        done = subprocess.run(["systemctl", *(["--user"] if scope == "user" else []), "--no-pager", "--no-ask-password", *words], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15, check=False)
    except subprocess.TimeoutExpired:
        return 124, "systemctl gave no answer in 15 s"
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def command(scope, what, name, state):
    """For a terminal. What is not enabled but starts all the same is started by something else: only mask keeps it from that."""
    words = ("mask", "--now") if what == "off" and state != "enabled" else WHAT[what]
    return " ".join([*(["systemctl", "--user"] if scope == "user" else ["sudo", "systemctl"]), *words, name])


def look(name):
    """The same name can mean one service of the system and one of yours."""
    found, why = [], ""
    for scope in ("system", "user"):
        code, text = systemctl(scope, "show", "--property=" + ",".join(FIELDS), "--", name)
        about = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        if code or not about.get("LoadState"):
            why = why or text
            continue
        if about["LoadState"] == "not-found":
            continue
        argv = re.search(r"argv\[\]=(.*?) ;", about.get("ExecStart", ""))
        by = [w for w in about.get("TriggeredBy", "").split() if NAME.fullmatch(w)]
        if not by and name.endswith(".service"):  # what is switched off is forgotten by systemd until it is asked for by name
            same = [name.removesuffix("service") + kind for kind in ("timer", "socket", "path")]
            by = [w for w in same if systemctl(scope, "show", "--property=LoadState", "--value", "--", w)[1] == "loaded"]
        goal = by[0] if by else name
        state = systemctl(scope, "show", "--property=UnitFileState", "--value", "--", goal)[1] if by else about.get("UnitFileState", "")
        found.append({"scope": scope, "name": name, "goal": goal, "about": about.get("Description", ""), "state": f"{about.get('ActiveState', '')} ({about.get('SubState', '')})", "result": about.get("Result", ""),
                      "restarts": int(about.get("NRestarts") or 0), "again": about.get("Restart", ""), "enabled": state, "file": about.get("FragmentPath", ""), "runs": argv[1] if argv else "",
                      "commands": {what: command(scope, what, goal, state) for what in WHAT}, "text": systemctl(scope, "status", "--full", "--lines=20", "--", name)[1][-12000:]})
    if not found:
        raise SystemExit(why or f"systemd knows no {name} here any more")
    return found


def main(what, scope, name):
    if not NAME.fullmatch(name) or scope not in ("system", "user"):
        raise SystemExit("that is not the name of a service")
    if not shutil.which("systemctl"):
        raise SystemExit("systemd does not run here")
    if what == "look":
        return look(name)
    if what not in WHAT:
        raise SystemExit("unknown action")
    code, text = systemctl(scope, *WHAT[what], "--", name)
    if code:
        raise SystemExit(text or f"systemctl ended with code {code}")
    return {"stop": f"{name} is stopped until something starts it again", "start": f"{name} runs", "restart": f"{name} was started again", "off": f"{name} is stopped and does not start by itself any more",
            "on": f"{name} runs and starts by itself again"}[what] + (f". systemctl says: {text}" if text else "")
# END units.py
