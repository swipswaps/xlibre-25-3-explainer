"""What runs on another node when you control it. Nothing is installed there: nodes.py sends this text through ssh,
and it ends with the connection. It runs as you, with exactly the rights that your ssh login has.

Operations, chosen by nodes.py:
  watch                  one JSON line at once and after every change: windows, load, memory, disk, menus
  menus                  programs and settings, with pictures
  start COMMAND...       on the desktop of the person who is logged in there, which must be you
  plan COMMAND...        how to start it so that its window can open on another node
  screen                 which display that desktop has
  accept                 let windows from another node open on that desktop: relay.py
  lend LINE              start a program whose window opens on another node: relay.py. Without LINE it only tries
  view                   show that desktop to the page, and pass its mouse and keyboard on: screen.py
  speed                  how quickly that desktop can be read, packed and sent: screen.py
  listen                 send what its speakers play: screen.py
  tasks WORDS            what runs there, and ending, pausing or slowing it: tasks.py
  unit WHAT SCOPE NAME   what systemd knows of a service there, or stop, start, restart or switch it off: units.py
  film                   which films its graphics card can unpack, and what is missing for that; "h264", "off": what Firefox asks for: films.py
  messages COUNT         the newest errors and warnings there, word for word: messages.py
  setup URL NODES TEXT   put the project there and start its page, with the text of install.sh
  window ACTION ID       front, back, hide, zoom or close a window of that desktop
"""
import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

import audit
import films
import menus
import screen as screens
import messages
import units
import network
import radios
import relay
import stalls
import tasks
import windows

# The programs that make up a desktop. Their environment says which display it has.
DESKTOPS = ("xfce4-session", "xfwm4", "xfdesktop", "gnome-session-b", "gnome-shell", "plasmashell", "kwin_x11", "mate-session",
            "cinnamon-sessio", "lxqt-session", "lxsession", "openbox", "i3")
KEEP = ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP", "XDG_DATA_DIRS", "XDG_SESSION_TYPE",
        "DESKTOP_SESSION", "SESSION_MANAGER", "LANG", "PATH", "HOME", "USER", "SHELL", "GTK_MODULES", "QT_QPA_PLATFORMTHEME")


# Programs that hand over to a copy that is open already, and how each one is told to use a profile of its own.
ALONE = {"firefox": ("firefox", "firefox-bin"), "code": ("code",), "code-insiders": ("code-insiders",), "codium": ("codium",), "chromium-browser": ("chromium-browse", "chromium"),
         "chromium": ("chromium-browse", "chromium"), "google-chrome": ("chrome",), "google-chrome-stable": ("chrome",), "brave-browser": ("brave",), "vivaldi-stable": ("vivaldi-bin",), "microsoft-edge": ("msedge",)}
TERMINALS = (["xfce4-terminal", "--disable-server", "-x"], ["konsole", "-e"], ["kitty"], ["alacritty", "-e"], ["xterm", "-e"], ["wezterm", "start", "--"])


def desktop():
    """The environment of your desktop session here, or nothing if you are not logged in at the screen.
    Ref: https://man7.org/linux/man-pages/man5/proc_pid_environ.5.html"""
    best = None
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat(f"/proc/{pid}").st_uid != os.getuid():
                continue
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
            if name not in DESKTOPS:
                continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = dict(p.decode(errors="replace").split("=", 1) for p in f.read().split(b"\0") if b"=" in p)
        except OSError:
            continue
        if env.get("DISPLAY") and "XLAB_RUN" not in env and (best is None or DESKTOPS.index(name) < best[0]):
            best = (DESKTOPS.index(name), {k: env[k] for k in KEEP if k in env})
    return best and best[1]


def health():
    memory = {}
    with open("/proc/meminfo") as f:
        for line in f:
            key, value = line.split(":")
            memory[key] = int(value.split()[0])
    with open("/proc/uptime") as f:
        up = int(float(f.read().split()[0]))
    disk = shutil.disk_usage(os.path.expanduser("~"))
    return {"load": round(os.getloadavg()[0], 1), "cores": os.cpu_count(), "memory": round(100 * (1 - memory["MemAvailable"] / memory["MemTotal"])),
            "disk": round(100 * disk.used / disk.total), "up": up, "waits": stalls.pressed()}


def watch():
    """Two parts write to the same output: a child that sleeps until a window changes, and this one, every 20 s."""
    lock = threading.Lock()

    def tell(**what):
        with lock:
            print(json.dumps(what), flush=True)

    def ended():
        while sys.stdin.buffer.read(4096):  # the connection is gone when this ends
            pass
        os.killpg(0, signal.SIGTERM)

    if os.getpgrp() != os.getpid():
        os.setpgid(0, 0)
    threading.Thread(target=ended, daemon=True).start()
    child, display = None, None

    def cards():
        """Each minute. A ping may take seconds, so it does not hold up the rest."""
        for found in radios.watching():
            tell(radios=found)
            time.sleep(60)
    threading.Thread(target=cards, daemon=True).start()
    while True:
        env = desktop()
        now = env and env["DISPLAY"]
        if child and child.poll() is not None:
            child, display = None, None
        if now != display:
            if child:
                child.terminate()
            child, display = None, now
            if env:
                child = subprocess.Popen([sys.executable, "-c", PROGRAM, str(LENGTH), "windows"], env={**os.environ, **env},
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                child.stdin.write(SOURCE)
                child.stdin.flush()
                threading.Thread(target=lambda c=child: [tell(windows=json.loads(line)) for line in c.stdout], daemon=True).start()
        tell(network=network.report(), health=health(), menus=menus.stamp(), desktop=display or "", **({} if display else {"windows": []}))
        time.sleep(20)


def mine(names):
    """Does a program with one of these names run as you?"""
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() in names and os.stat(f"/proc/{pid}").st_uid == os.getuid():
                    return True
        except OSError:
            continue
    return False


def plan(words):
    """The command that makes a window of its own: with a terminal around it if it needs one, and with a profile of its
    own if a copy is open already, because it would hand over to that copy and no window would come."""
    note, base = "", os.path.basename(words[0])
    if not shutil.which(words[0]):
        raise SystemExit(f"not installed there: {words[0]}")
    if mine(ALONE.get(base, ())):
        folder = os.path.expanduser(f"~/.local/share/xlab/far-{base}")
        os.makedirs(folder, exist_ok=True)
        words = [words[0], *(["--profile", folder] if base == "firefox" else [f"--user-data-dir={folder}"]), *words[1:]]
        note = f"{base} is open there already, so this one gets a profile of its own, without your settings"
    for row in menus.read(icons=False)["programs"]:
        if row.get("terminal") and shlex.split(row["command"])[0] == base:
            around = next((t for t in TERMINALS if shutil.which(t[0])), None)
            if not around:
                raise SystemExit(f"{base} needs a terminal, and none that this project knows is installed there")
            words = [*around, *words]
            break
    return {"words": words, "note": note, "host": socket.gethostname()}


def screen():
    env = desktop()
    if not env:
        raise SystemExit("nobody is logged in at that node's screen as you, so no window can open there")
    number = re.search(r":(\d+)(\.\d+)?$", env["DISPLAY"])
    if not number or not os.path.exists(f"/tmp/.X11-unix/X{number[1]}"):
        raise SystemExit(f"its display {env['DISPLAY']} has no socket in /tmp/.X11-unix there")
    key = relay.key_for(env)
    if not key:  # without one, every user of the computer that you control this from could reach that desktop
        raise SystemExit("its display has no key, so opening windows from other nodes on it would not be safe")
    return {"DISPLAY": ":" + number[1]}, key


def accept():
    """Until the other side is gone, its programs may open windows on this desktop. The real key stays here."""
    env, key = screen()
    given = os.urandom(16)
    relay.say_hello(1, given.hex())
    relay.Relay(0, 1, dial=lambda: relay.connect(env["DISPLAY"]), keys=(given, bytes.fromhex(key))).run()


def lend(line):
    """Start a program here whose window opens elsewhere. What it prints goes to stderr, because the rest is for the windows."""
    out = os.dup(1)
    os.dup2(2, 1)
    number, listener = relay.listen()
    with tempfile.TemporaryDirectory(prefix="xlab-") as folder:
        key = os.urandom(16).hex()
        relay.key_file(folder + "/key", number, key)
        env = {**os.environ, "DISPLAY": f"localhost:{number}", "XAUTHORITY": folder + "/key"}
        relay.say_hello(out, key)
        pipe = relay.Relay(0, out, listener=listener)
        child = None

        def carry():
            pipe.run()
            if child and child.poll() is None:  # the other side is gone, and with it the window
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGTERM)
        thread = threading.Thread(target=carry, daemon=True)
        thread.start()
        if not line:
            why = relay.knock(env)
            print(why, file=sys.stderr)
            return 1 if why else 0
        child = subprocess.Popen(["sh", "-c", line], env=env, stdin=subprocess.DEVNULL, stdout=2, stderr=2, start_new_session=True)
        if not thread.is_alive():
            os.killpg(child.pid, signal.SIGTERM)
        return child.wait()


def start(words):
    env = desktop()
    if not env:
        raise SystemExit("nobody is logged in at that node's screen as you, so there is no desktop to open it on. Show it here instead")
    lists = menus.read()
    row = next((r for r in lists["programs"] + lists["settings"] if shlex.split(r["command"]) == words), None)
    if not shutil.which(words[0]):
        raise SystemExit(f"not installed there: {words[0]}")
    if row and shutil.which("gio"):
        words = ["gio", "launch", row["file"]]
    out = os.path.expanduser("~/.cache/xlab-node.log")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as log:
        proc = subprocess.Popen(words, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, cwd=os.path.expanduser("~"))
    try:
        code = proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        code = 0
    if code:
        with open(out, errors="replace") as log:
            raise SystemExit(f"ended with code {code}: " + " ".join(log.read().split())[-250:])
    print("started on that node's desktop")


def setup(url, nodes, script, only=""):
    """The same install.sh as anywhere else, sent along by the computer that you sit at. Your list of nodes goes with it,
    unless there is one already."""
    env = {**os.environ, **(desktop() or {})}
    if only:  # changes nothing there
        if subprocess.call(["bash", "-c", script, "install.sh", "--check"], env=env, stdin=subprocess.DEVNULL):
            raise SystemExit("[FAILURE] something is missing there; what to do about it is above")
        return
    if subprocess.call(["bash", "-c", script, "install.sh", "--from", url, "--no-servers", "--no-open"], cwd=os.path.expanduser("~"), env=env, stdin=subprocess.DEVNULL):
        raise SystemExit("[FAILURE] the project is not ready there; the reason is above")
    mine = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "xlab/nodes.json")
    if not os.path.exists(mine):
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        with os.fdopen(os.open(mine, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            json.dump(json.loads(nodes), f, indent=1)
    print("[SUCCESS] ready. Open it on that node with the line above", flush=True)


def main(op, rest):
    if op == "watch":
        watch()
    elif op == "windows":
        windows.Desk().watch("")
    elif op == "network":
        print(json.dumps(network.report()))
    elif op == "radios" and rest:
        radios.main(rest)
    elif op == "menus":
        print(json.dumps(menus.plain(menus.read())))
    elif op == "start" and rest:
        start([os.path.expanduser(w) if w.startswith("~/") else w for w in rest])
    elif op == "setup" and len(rest) in (3, 4):
        setup(*rest)
    elif op == "plan" and rest:
        print(json.dumps(plan([os.path.expanduser(w) if w.startswith("~/") else w for w in rest])))
    elif op == "trial":
        screens.serve(rest, screens.Trial())
    elif op in ("view", "speed"):
        env = desktop()
        if not env:
            raise SystemExit("nobody is logged in at that node's screen as you, so there is nothing to see")
        if env.get("XDG_SESSION_TYPE") == "wayland":
            raise SystemExit("that desktop uses Wayland, which does not let other programs see the screen. Log in there with an X11 session")
        os.environ.update(env)
        screens.serve(rest) if op == "view" else screens.speed()
    elif op == "tasks" and rest:
        tasks.main(rest)
    elif op == "audit" and rest:
        audit.main(rest)
    elif op == "starts" and rest:
        print(json.dumps(stalls.whole([int(p) for p in rest])))
    elif op == "wake" and not rest:
        env = desktop()
        if not env:
            raise SystemExit("nobody is logged in at that node's screen as you")
        os.environ.update(env)
        print("its monitor is on now" if screens.Screen().power.wake() else "its monitor was not in standby")
    elif op == "film" and rest in ([], ["h264"], ["off"]):
        films.main(*rest)
    elif op == "stalls" and rest:
        stalls.main(rest)
    elif op == "unit" and len(rest) == 3:
        print(json.dumps(units.main(*rest)))
    elif op == "messages" and len(rest) == 1:
        messages.show(int(rest[0]))
    elif op == "listen" and rest in ([], ["raw"], ["opus"]):
        env = desktop() or {}
        os.environ["XDG_RUNTIME_DIR"] = env.get("XDG_RUNTIME_DIR") or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        screens.listen(*rest)
    elif op == "screen" and not rest:
        print(screen()[0]["DISPLAY"])
    elif op == "accept" and not rest:
        accept()
    elif op == "lend" and len(rest) < 2:
        code = lend(rest[0] if rest else "")
        raise SystemExit(code if code >= 0 else 128 - code)
    elif op == "window" and len(rest) == 2 and rest[0] in windows.ACTIONS:
        env = desktop()
        if not env:
            raise SystemExit("there is no desktop on that node now")
        os.environ.update(env)
        desk = windows.Desk()
        if rest[1] not in {r["id"] for r in desk.list()}:
            raise SystemExit("that window is not open any more")
        getattr(desk, rest[0])(int(rest[1], 16))
        desk.x.XCloseDisplay(desk.d)
        print("done")
    else:
        raise SystemExit("unknown operation")


if __name__ == "__main__":  # on this computer itself
    sys.modules["node_agent"] = sys.modules["__main__"]
    main(sys.argv[1], sys.argv[2:])
# END node_agent.py
