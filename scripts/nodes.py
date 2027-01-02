#!/usr/bin/env python3
"""Run and manage programs on your other computers, from any of them. Used by `scripts/xlab.sh node`.

  node list                                   your nodes, and whether each can be reached
  node add NAME=[USER@]ADDRESS[:PORT][,via=NAME] ...
  node remove NAME
  node signin NAME                            set up ssh keys for a node, once. Asks you in this terminal
  node apps NAME                              its programs and settings
  node run NAME COMMAND ...                   start it on that node's own desktop
  node open FROM TO COMMAND ...               run it on FROM, open its window on the desktop of TO. "here" is this computer
  node show NAME SCREEN COMMAND ...           run it there, show it here in a 25.3.0 screen
  node check                                  can a window go from each node to each other one? Opens none
  node text NAME COMMAND ...                  run it there, print here what it says
  node window NAME front|back|hide|zoom|close ID
  node copy FROM:PATH TO:FOLDER               a file or folder, between any two nodes. "here" is this computer
  node speed [NAME]                           what limits the live picture of its desktop: processor or connection
  node try [NAME]                             sends a made-up video from there, in single packets and through ssh alone: how smooth is each?
  node picture [NAME]                         how smooth its picture was the last times, and what was different on better days
  node audit [NAME]                           why its picture is slow: who is short of what there and here, and what each way carries
  node why [NAME]                             what holds it up now: who uses the processor, the disk and the memory, and who waits
  node film [NAME]                            can its graphics card unpack films, and if not, what is missing?
  node film NAME h264|off                     Firefox there asks for films that the card can unpack, or for every kind again
  node prove [NAME [PID ...]]                 pause these programs, or those that use most, for 4 s, and say whether the waiting stopped. Then they go on
  node wake NAME                              switch its monitor on
  node package NAME upgrade|reinstall PACKAGE its package manager does it and asks you, in this terminal
  node tasks [NAME]                           its busiest programs, with processor, memory and graphics card
  node task NAME ACTION PID ...               end, force, pause, continue, slower, normal, restart, limit25, limit50, limit100 or unlimit
  node cost [NAME]                           what the task manager costs that computer, measured
  node messages [NAME [COUNT]]                its newest errors and warnings, word for word
  node terminal NAME                          a shell there. With tmux it goes on when the connection drops
  node ways [NAME]                            test every way to it. When its usual address fails, another is used by itself
  node radios [NAME]                          its network cards, step by step, and the first step that fails
  node radio NAME connect|search|auto|adopt CARD    connect a card again, look for networks, let saved networks connect by
                                              themselves, or let the card use the saved network of a card that is gone
  node setup NAME [--check]                   put this project there too, so that you can manage all nodes from it;
                                              with --check only say what is missing there

Everything goes through ssh with your own keys. Only the live picture also sends encrypted packets beside it, while you look (packets.py).
Nothing is installed on the other nodes, and no password is stored or passes through this program or the page: ssh itself asks you, in a terminal.
Ideas from Detour, an ssh client: one list of nodes, jump hosts, and a changed server key stops everything before
anything is sent. No code was taken from it. Ref: https://github.com/INotSleep/Detour (license: AGPL-3.0)
Ref: https://man.openbsd.org/ssh and https://man.openbsd.org/ssh_config
"""
import base64
import contextlib
import functools
import hashlib
import itertools
import json
import os
import pathlib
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
import traceback
import zlib

HERE = pathlib.Path(__file__).resolve().parent
XLAB = str(HERE / "xlab.sh")
FILE = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "xlab/nodes.json"
RUN = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or pathlib.Path.home() / ".cache") / "xlab"
SPEC = re.compile(r"(?P<name>[A-Za-z0-9][A-Za-z0-9-]{0,29})=(?:(?P<user>[a-z_][a-z0-9_.-]{0,31})@)?(?P<address>[A-Za-z0-9][A-Za-z0-9.-]{0,252})"
                  r"(?::(?P<port>[1-9]\d{0,4}))?(?:,via=(?P<via>[A-Za-z0-9][A-Za-z0-9-]{0,29}))?")
AUDITS = HERE.parent / "data/audits.jsonl"
PARTS = ("host_probe", "close_windows", "windows", "menus", "packets", "screen", "gpu_use", "network", "messages", "radios", "relay", "links", "tasks", "units", "audit", "films", "stalls", "node_agent")
# Reads its own source from ssh, then runs it. The rest of the input stays open, so it notices when you are gone.
PROGRAM = "import sys;_own=sys.stdin.buffer.read(int(sys.argv[1]));exec(compile(_own,'xlab-node','exec'))"


class Problem(Exception):
    pass


def load():
    try:
        return json.loads(FILE.read_text())
    except FileNotFoundError:
        return []


def save(nodes):
    body = json.dumps(nodes, indent=1) + "\n"
    FILE.parent.mkdir(parents=True, exist_ok=True)
    part = FILE.with_name(f"nodes.json.{os.getpid()}")
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(body)
    if part.read_text() != body:
        raise Problem("read-after-write mismatch: " + str(part))
    os.replace(part, FILE)


def parse(spec):
    """Strict on purpose: a name or address that starts with a dash would be an option for ssh."""
    m = SPEC.fullmatch(spec)
    if m and m["name"].lower() == "here":
        raise Problem("here always means this computer, so choose another name")
    if not m or int(m["port"] or 22) > 65535:
        raise Problem(f"not a node: {spec}. It looks like ws24=10.0.0.24 or ws24=me@10.0.0.24:22,via=gateway")
    return {k: v for k, v in m.groupdict().items() if v}


def find(name, nodes=None):
    node = next((n for n in (load() if nodes is None else nodes) if n["name"].lower() == name.lower()), None)
    if not node:
        raise Problem(f"no node named {name}. See: scripts/xlab.sh node list")
    return node


def is_here(node):
    """Is this node the computer that this runs on? Only an own address can be bound."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind((socket.gethostbyname(node["address"]), 0))
            return True
    except OSError:
        return False


def target(node):
    return (node["user"] + "@" if node.get("user") else "") + node["address"]


def route(node, nodes, past=()):
    out = ["-p", node["port"]] if node.get("port") else []
    if node.get("via"):
        import paths
        jump = find(node["via"], nodes)
        if jump["name"] in (*past, node["name"]):
            raise Problem(f"{jump['name']} would be reached through itself: " + " via ".join([*past, node["name"], jump["name"]]))
        if not is_here(jump):
            out += paths.through(jump, nodes, (*past, node["name"]))
    return out


def ssh(node, nodes, *more, share=True, patience=2, way=None, wait=8, past=()):
    """Never asks, never accepts an unknown or changed server key. One connection serves many calls for a minute.
    WAY is another address than the usual one (see paths.py); without it, the one that is used now. PAST: the nodes that are to be
    reached by means of this one, so the way to it must not lead through them."""
    import paths
    way = paths.now(node) if way is None else way
    way = "" if paths.split(way)[1] in past else way
    path = (["-p", node["port"]] if node.get("port") else []) + paths.options(node, nodes, way, past) if way else route(node, nodes, past)
    # %C names a connection by both ends, not by a program in between. Without the mark, the direct way would go on using
    # a connection that leads through another node. Ref: https://man.openbsd.org/ssh_config#TOKENS
    mark = "".join("-" + hashlib.blake2s(w.encode(), digest_size=4).hexdigest() for w in path if w.startswith("ProxyCommand="))
    out = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", f"ConnectTimeout={wait}", "-o", "ServerAliveInterval=10",
           "-o", f"ServerAliveCountMax={patience}", "-o", "ControlPath=" + (f"{RUN}/ssh-%C{mark}" if share else "none")]
    if share:
        out += ["-o", "ControlMaster=auto", "-o", "ControlPersist=60"]
    return out + path + list(more) + [target(node)]


def quiet_env():
    """ssh must fail instead of opening a password box, and its messages must be in English to be understood below."""
    return {**os.environ, "SSH_ASKPASS_REQUIRE": "never", "LC_ALL": "C.UTF-8"}


# Read once, at the start. A helper that goes on running during an update would otherwise send the new files with its old list of them:
# on 30 Dec 2026 both nodes answered "No module named 'stalls'" that way.
SOURCES = {name: (HERE / f"{name}.py").read_text() for name in PARTS}
STARTS_IN = {"view": "screen", "trial": "screen", "speed": "screen", "listen": "screen", "window": "windows", "windows": "windows", "start": "menus", "menus": "menus"}


@functools.lru_cache(maxsize=None)
def needs(op):
    """The modules for OP: the one that does it, and what that imports, and so on. Read from their text, so that it cannot be forgotten."""
    if op not in STARTS_IN:
        return PARTS
    found, more = {"node_agent"}, [STARTS_IN[op]]
    while more:
        name = more.pop()
        if name in PARTS and name not in found:
            found.add(name)
            more += re.findall(r"^[ \t]*(?:import|from) (\w+)", SOURCES[name], re.M)
    return tuple(p for p in PARTS if p in found)


def bundle(op=""):
    """The agent and the modules that OP needs as one text, packed: all of them are 226 kB, and at the 2 Mbit/s that real nodes had on
    30 Dec 2026 that was a second for every new connection. A module that is left out is there by name, and says so when it is used."""
    text = plain(needs(op))
    return b"import zlib,base64;exec(compile(zlib.decompress(base64.b85decode('" + base64.b85encode(zlib.compress(text, 6)) + b"')),'xlab-node','exec'))\n"


def plain(parts):
    lines = ["import sys, types", "def _add(name, text):", "    m = types.ModuleType(name); m.__file__ = '/nonexistent/scripts/' + name + '.py'",
             "    sys.modules[name] = m; exec(compile(text, name, 'exec'), m.__dict__); return m"]
    lines += [f"sys.modules[{name!r}] = types.ModuleType({name!r}, 'not sent along')" for name in PARTS if name not in parts]
    lines += [f"_add({name!r}, {SOURCES[name]!r})" for name in PARTS if name in parts]
    lines += ["_a = sys.modules['node_agent']; _a.PROGRAM, _a.SOURCE, _a.LENGTH = None, None, int(sys.argv[1])"]
    lines += ["if sys.argv[2] == 'watch': _a.PROGRAM = " + repr(PROGRAM) + "; _a.SOURCE = _own", "_a.main(sys.argv[2], sys.argv[3:])"]
    return "\n".join(lines).encode() + b"\n"


def agent(node, nodes, op, *rest, share=True, way=None):
    """The ssh command that runs the agent, and what to write to it first."""
    text = bundle(op)
    return ssh(node, nodes, "-T", share=share, way=way) + [shlex.join(["python3", "-c", PROGRAM, str(len(text)), op, *rest])], text


def why(text):
    """What went wrong with ssh: a word for the page and a sentence for you."""
    if "IDENTIFICATION HAS CHANGED" in text:
        return "changed", "its server key has changed, so nothing was sent. Either it was installed again, or something else answers at its address"
    if "Host key verification failed" in text or "host key is known" in text:
        return "new", "its server key is not known here yet. Set up sign-in, and compare the key that ssh shows you"
    if "Permission denied" in text or "Too many authentication failures" in text:
        return "key", "it does not know a key of yours yet. Set up sign-in"
    if at := re.search(r"no connection to the next node: (.+)", text):  # paths.PIPE
        return "off", f"no answer: the node in between did not reach it ({at[1].strip()})"
    if "python3" in text and "not found" in text:
        return "python", "it has no python3"
    if any(s in text for s in ("timed out", "No route", "refused", "unreachable", "Could not resolve", "closed by", "reset by", "not responding")):
        last = [s for s in text.strip().splitlines() if s.strip()]
        return "off", "no answer: " + (last[-1].strip() if last else "it may be off, asleep, or without an ssh server")
    if not text.strip():  # that is all that ssh says when a shared connection has gone silent
        return "off", "no answer: the connection was lost"
    return "failed", " ".join(text.split())[-250:]


def ask(node, nodes, op, *rest, seconds=40, again=True):
    argv, text = agent(node, nodes, op, *rest)
    # stderr goes to a file: a shared connection stays in the background and would keep a pipe open.
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    note = RUN / f"node-{node['name']}.{os.getpid()}-{threading.get_native_id()}.err"  # the helper asks one node several things at once
    try:
        with open(note, "wb") as err:
            try:
                done = subprocess.run(argv, input=text, stdout=subprocess.PIPE, stderr=err, env=quiet_env(), timeout=seconds, check=False)
            except subprocess.TimeoutExpired as exc:
                raise Problem(f"{node['name']}: no answer in {seconds} s") from exc
        said = note.read_text(errors="replace")
    finally:
        note.unlink(missing_ok=True)
    if done.returncode == 255:
        # Only when nothing was started there yet: what may have been done already is not done twice.
        if again and re.search(r"^ssh: connect to host|^ssh: Could not resolve|banner exchange", said, re.M):
            import paths
            if news := paths.recover(node, nodes):
                print(f"[INFO] {news}", file=sys.stderr, flush=True)
                return ask(node, nodes, op, *rest, seconds=seconds, again=False)
        raise Problem(f"{node['name']}: {why(said)[1]}")
    if done.returncode:
        raise Problem(f"{node['name']}: {why(said)[1] if 'not found' in said else said.strip()[-300:]}")
    return done.stdout.decode(errors="replace")


def check(node, nodes):
    if is_here(node):
        return "here", "this computer"
    try:
        ask(node, nodes, "menus")
        return "ok", "ready"
    except Problem as exc:
        return "", str(exc).split(": ", 1)[-1]


def show(nodes):
    if not nodes:
        print("no nodes yet. Add some: scripts/xlab.sh node add ws24=10.0.0.24")
    for n in nodes:
        state, text = check(n, nodes)
        print(f"[{'SUCCESS' if state else 'FAILURE'}] {n['name']} ({target(n)}{', via ' + n['via'] if n.get('via') else ''}): {text}")


def add(specs):
    nodes = load()
    for node in map(parse, specs):
        if node.get("via", "").lower() == node["name"].lower():
            raise Problem("a node cannot be reached through itself")
        nodes = [n for n in nodes if n["name"].lower() != node["name"].lower()] + [node]
    for n in nodes:
        chain, at = [n["name"].lower()], n
        while at.get("via"):
            at = find(at["via"], nodes)
            if at["name"].lower() in chain:
                raise Problem(f"{n['name']} would be reached through itself: " + " via ".join([*chain, at["name"]]))
            chain.append(at["name"].lower())
    save(nodes)
    return nodes


def signin(node, nodes):
    """In a terminal, because ssh asks you here. This program never sees the answers."""
    ssh_dir = pathlib.Path.home() / ".ssh"
    print(f"Setting up sign-in to {node['name']} ({target(node)}). ssh asks the questions; this script does not see your answers.\n")
    if not any((ssh_dir / f"id_{kind}.pub").exists() for kind in ("ed25519", "ecdsa", "rsa", "ed25519_sk", "ecdsa_sk")):
        print("You have no ssh key on this computer yet, so make one. A passphrase protects it if the computer is stolen.")
        if subprocess.call(["ssh-keygen", "-t", "ed25519", "-f", str(ssh_dir / "id_ed25519")]):
            raise Problem("no key was made")
    known = subprocess.run(["ssh-keygen", "-F", node["address"] if node.get("port", "22") == "22" else f"[{node['address']}]:{node['port']}"], stdout=subprocess.PIPE, check=False)
    if not known.stdout:
        print("\nssh will show the fingerprint of that computer's key. To be sure that it is yours, compare it with what this prints there:\n"
              "  ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub\n")
    way = route(node, nodes)
    if subprocess.call(["ssh-copy-id", *way, target(node)]):
        raise Problem("sign-in was not set up; the reason is above")
    state, text = check(node, nodes)
    print(f"\n[{'SUCCESS' if state else 'FAILURE'}] {node['name']}: {text}")
    return state


def there(words):
    """The command line for the shell that ssh starts there. Quoted, so that it cannot be more than one command."""
    if not words:
        raise Problem("name a program")
    return shlex.join(words)


def with_window(words):
    """For sh: start a program whose window travels. A message bus of its own keeps it from handing over to a copy that
    is open on the desktop there. Launchers such as "code" end at once, so wait for what they started: its mark is found
    in its environment. Pictures are drawn by the processor, because the graphics card is in the other computer."""
    env = ["env", "-u", "WAYLAND_DISPLAY", "-u", "SESSION_MANAGER", "XDG_SESSION_TYPE=x11", "GDK_BACKEND=x11", "QT_QPA_PLATFORM=xcb", "ELECTRON_OZONE_PLATFORM_HINT=x11",
           "NO_AT_BRIDGE=1", "GTK_A11Y=none", "LIBGL_ALWAYS_SOFTWARE=1", "GSK_RENDERER=cairo"]
    stay = 'XLAB_FAR=$0 "$@"; code=$?; while grep -qsa "XLAB_FAR=$0" /proc/[0-9]*/environ; do sleep 2; done; exit $code'
    run = there([*env, "sh", "-c", stay, os.urandom(8).hex(), *words])
    return f"if command -v dbus-run-session >/dev/null; then exec dbus-run-session -- {run}; else exec {run}; fi"


def show_here(node, screen, words):
    """The program runs there and draws on a 25.3.0 screen here: a screen of its own, not your desktop."""
    return [XLAB, "run", screen, sys.executable, str(HERE / "nodes.py"), "lend", node["name"], *words]


@contextlib.contextmanager
def channel(node, nodes, op, *rest, **side):
    """The ssh command that carries windows (relay.py), and the key that its other side made up. SIDE is what this side does."""
    import relay
    text = bundle()
    argv = ssh(node, nodes, "-T", "-C", share=False, patience=6) + [shlex.join(["python3", "-c", PROGRAM, str(len(text)), op, *rest])]
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=RUN) as log:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, env=quiet_env(), bufsize=0)

        def said(most=4000):
            size = os.fstat(log.fileno()).st_size
            return os.pread(log.fileno(), most, max(0, size - most)).decode(errors="replace").strip()
        proc.said, pipe = said, None
        try:
            try:
                proc.stdin.write(text)
                key = relay.hear_hello(proc.stdout.fileno(), 40)
            except OSError:
                key = None
            if key is None:
                try:
                    code = proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    raise Problem(f"{node['name']}: no answer in 40 s") from None
                raise Problem(f"{node['name']}: " + (why(said())[1] if code == 255 or "python3" in said() else " ".join(said().split())[-250:] or f"it ended with code {code}"))
            side = side["make"](key)
            pipe = relay.Relay(proc.stdout.fileno(), proc.stdin.fileno(), **side)
            thread = threading.Thread(target=pipe.run, daemon=True)
            thread.start()
            yield proc
        finally:
            if pipe:
                pipe.stop()
                thread.join(5)
            proc.stdin.close()  # so the other side ends by itself, and tidies up
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait()
            proc.stdout.close()


def lending(source, nodes, line, env):
    """Run LINE on SOURCE. Its windows open on the display that ENV names here."""
    import relay
    real = bytes.fromhex(relay.key_for(env))
    return channel(find(source, nodes), nodes, "lend", *([line] if line else []), make=lambda key: {"dial": lambda: relay.connect(env["DISPLAY"]), "keys": (bytes.fromhex(key), real)})


def is_local(name, nodes):
    return name.lower() == "here" or is_here(find(name, nodes))


def plan(name, nodes, words):
    """How FROM must start it. The same code answers here and there."""
    import node_agent
    if is_local(name, nodes):
        try:
            return node_agent.plan(words)
        except SystemExit as exc:
            raise Problem(str(exc).replace("installed there", "installed here")) from None
    out = json.loads(ask(find(name, nodes), nodes, "plan", *words))
    return out


@contextlib.contextmanager
def desktop_of(name, nodes):
    """The environment for a window on the desktop of TO. That of another node looks like a display on this computer: what
    listens here passes everything on through ssh. So FROM and TO need no keys for each other."""
    import node_agent
    import relay
    if is_local(name, nodes):
        env = {k: os.environ[k] for k in ("DISPLAY", "XAUTHORITY") if os.environ.get(k)} if os.environ.get("DISPLAY") else node_agent.desktop()
        if not env:
            raise Problem("you are not logged in at the screen of this computer, so no window can open on it")
        yield {k: env[k] for k in ("DISPLAY", "XAUTHORITY") if k in env}
        return
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="to-", dir=RUN) as folder:
        file, shown = folder + "/key", []

        def make(key):
            number, listener = relay.listen()
            relay.key_file(file, number, key)
            shown.append(number)
            return {"listener": listener}
        with channel(find(name, nodes), nodes, "accept", make=make):
            env = {"DISPLAY": f"localhost:{shown[0]}", "XAUTHORITY": file}
            if reason := relay.knock(env):
                raise Problem(f"the desktop of {name} does not accept windows: {reason}")
            yield env


def directions(nodes):
    """Can a window go from each node to each other one? It greets each desktop from each node and opens nothing there."""
    import relay
    names, bad = ["here", *(n["name"] for n in nodes if not is_here(n))], 0
    called = {n: "this computer" if n == "here" else n for n in names}
    for to in names:
        try:
            with desktop_of(to, nodes) as env:
                for source in names:
                    if source == to:
                        continue
                    begun = time.monotonic()
                    try:
                        if source == "here":
                            reason = relay.knock(env)
                        else:
                            with lending(source, nodes, "", env) as proc:
                                reason = proc.said() if proc.wait(timeout=60) else ""
                    except (Problem, subprocess.TimeoutExpired) as exc:
                        reason = str(exc)
                    bad += bool(reason)
                    print(f"  {'no   ' if reason else 'works'}  {called[source]} -> {called[to]}" + (f": {reason}" if reason else f", {time.monotonic() - begun:.1f} s"), flush=True)
                if to != "here":
                    print(f"         {to}: {own_forwarding(find(to, nodes), nodes)}", flush=True)
        except Problem as exc:  # not reached, or nobody is logged in at its screen
            bad += 1
            print(f"  no     to {called[to]}: {exc}", flush=True)
    return bad


def own_forwarding(node, nodes):
    """Would the ssh server pass windows on by itself? Not needed any more; it only says why it once failed."""
    number = ask(node, nodes, "screen").strip().lstrip(":")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=RUN) as log:
        proc = subprocess.Popen(ssh(node, nodes, "-T", "-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{port}:/tmp/.X11-unix/X{number}", share=False) + ["sleep 4"], stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=quiet_env())
        answer = b"-"
        while proc.poll() is None:
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 1) as s:
                s.settimeout(2)
                try:
                    answer = s.recv(1)
                except TimeoutError:
                    answer = b"-"  # an open connection: the X server waits for the first words
                break
            time.sleep(0.2)
        proc.wait()
        log.seek(0)
        text = " ".join(log.read().decode(errors="replace").split())
    return "its ssh server would pass windows on by itself too" if answer and "open failed" not in text else f"its ssh server does not pass windows on by itself ({text[-160:] or 'it closed the connection'}), which is not needed"


def on_screen(env):
    done = subprocess.run([sys.executable, str(HERE / "windows.py"), "hosts"], env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30, check=False)
    if done.returncode:
        raise Problem("the desktop did not accept a window: " + done.stdout.decode(errors="replace").strip()[-200:])
    return json.loads(done.stdout)


@contextlib.contextmanager
def starting(line, env):
    """The same as lending(), for a program on this computer."""
    with tempfile.TemporaryFile(dir=RUN) as log:
        proc = subprocess.Popen(["sh", "-c", line], env={**os.environ, **env}, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        proc.said = lambda: os.pread(log.fileno(), 4000, max(0, os.fstat(log.fileno()).st_size - 4000)).decode(errors="replace").strip()
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()


def open_window(source, to, nodes, words, limit=90):
    """Run it on one node, open its window on the desktop of another. Ends when the program does."""
    label, place = os.path.basename(words[0]), "this desktop" if is_local(to, nodes) else f"the desktop of {to}"
    if is_local(source, nodes) and is_local(to, nodes):
        raise Problem("both are this computer; just start the program")
    how = plan(source, nodes, words)
    if how["note"]:
        print(f"[INFO] {how['note']}", flush=True)
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with desktop_of(to, nodes) as env:
        before = {w["id"] for w in on_screen(env)}
        line = with_window(how["words"])
        with starting(line, env) if is_local(source, nodes) else lending(source, nodes, line, env) as proc:
            said = proc.said
            begun, shown = time.monotonic(), None
            while not shown and proc.poll() is None:
                if time.monotonic() - begun > limit:
                    raise Problem(f"{label} opened no window on {place} in {limit} s, so it was ended. {said()[-250:]}")
                time.sleep(0.7)
                # A window that names another computer is yours, opened by hand just now.
                shown = next((w for w in on_screen(env) if w["id"] not in before and w["host"].split(".")[0] in ("", how["host"].split(".")[0])), None)
            if shown:
                print(f"[SUCCESS] {label} runs on {'this computer' if is_local(source, nodes) else source}, its window is on {place} after {time.monotonic() - begun:.0f} s: {shown['title']}", flush=True)
            code = proc.wait()
            if code == 255 and not is_local(source, nodes):
                raise Problem(f"{source}: {why(said())[1]}")
            if not shown:
                text = said()
                told = re.search(r"The error was '([^']+)'[^(]*\(Details: ([^)]+)\)", text)  # GTK's advice for programmers after it says nothing to you
                raise Problem(f"{label} ended with code {code} and opened no window. {f'The X server refused something: {told[1]}, {told[2]}' if told else ' '.join(text.split())[-250:] or ('' if code else 'It may have handed over to a copy that is open already; close that one first')}".rstrip())
            try:
                on_screen(env)
            except Problem:
                raise Problem(f"the connection to {place} ended, so the window of {label} closed") from None
            print(f"[INFO] {label} was closed", flush=True)
    return 0


def copy(source, to):
    """tar on one side, tar on the other, and this computer in between, so the two need no keys for each other.
    Nothing is ever replaced. Ref: https://www.gnu.org/software/tar/manual/html_section/copy.html"""
    nodes, ends = load(), []
    for text in (source, to):
        name, colon, path = text.partition(":")
        if not colon:
            raise Problem(f"say where: NAME:PATH, not {text}")
        is_local(name, nodes)
        ends.append((name, "." if path in ("", "~") else path[2:] if path.startswith("~/") else path))
    (source, path), (to, into) = ends
    folder, item = os.path.split(path.rstrip("/"))
    if item in ("", ".", ".."):
        raise Problem("name one file or folder to copy")

    def run(name, line, **pipes):
        argv = ["sh", "-c", line] if is_local(name, nodes) else ssh(find(name, nodes), nodes, "-T", patience=6) + [there(["sh", "-c", line])]
        return subprocess.Popen(argv, cwd=pathlib.Path.home(), env=quiet_env(), **pipes)
    # First into a folder of its own, and to its place only when all has arrived. So a copy that is stopped, or a connection
    # that breaks, never leaves half a file under the real name. One that is left over goes away with the next copy.
    thing, part = shlex.quote(item), f".xlab-copy-{os.urandom(6).hex()}"
    enter = f"cd -- {shlex.quote(into)} || exit 16; "
    taken = f"if [ -e ./{thing} ] || [ -L ./{thing} ]; then echo it is there already, so nothing was copied >&2; exit 17; fi; "
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=RUN) as sent, tempfile.TemporaryFile(dir=RUN) as got:
        taker = run(to, enter + taken + "find . -maxdepth 1 -name '.xlab-copy-*' -mmin +1440 -exec rm -rf -- {} +; " + f"mkdir {part} && tar -xkf - -C {part} && du -sh -- {part}/{thing} || {{ code=$?; rm -rf {part}; exit $code; }}",
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=got)
        giver = run(source, f"cd -- {shlex.quote(folder or '.')} && tar -cf - -- {thing}", stdin=subprocess.DEVNULL, stdout=taker.stdin, stderr=sent)
        taker.stdin.close()
        size = taker.stdout.read().decode(errors="replace").split()
        codes = giver.wait(), taker.wait()
        for f in (sent, got):
            f.seek(0)
        said = [f.read().decode(errors="replace").strip() for f in (sent, got)]
    if not any(codes):
        last = run(to, enter + taken + f"mv -nT -- {part}/{thing} ./{thing} && rmdir {part}", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        said[1] = last.communicate()[1].decode(errors="replace").strip()
        codes = 0, last.returncode
    if any(codes) and codes[1] not in (16, 17):
        run(to, enter + f"rm -rf {part}", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL).wait()
    for name, code, text in sorted(zip((source, to), codes, said), key=lambda r: (not r[2], r[1] not in (16, 17, 255))):  # the side that says why comes first
        if code:
            raise Problem(f"{name}: {why(text)[1] if code == 255 else ' '.join(text.split())[-250:]}")
    print(f"[SUCCESS] {item} ({size[0] if size else 'empty'}) was copied from {source} to {to}: {into if into != '.' else 'the home folder'}")


class Even:
    """When the page would show each picture: the same rule as in src/even.js."""

    def __init__(self):
        self.trips, self.hold, self.before, self.last, self.used, self.old, self.moves = [], 40.0, 0.0, 0.0, 0.0, -1.0, False

    def plan(self, at, now):
        self.trips = [t for t in self.trips if now - t[0] < 10000] + [(now, now - at)]
        least, most = min(t for _, t in self.trips), max(t for _, t in self.trips)
        self.moves = sum(now - t < 1500 for t, _ in self.trips) >= 2 if self.moves else sum(now - t < 1000 for t, _ in self.trips) >= 4
        self.hold = min(700, max((most - least) * 1.25, self.hold - (now - self.before) / 100))
        self.used = 0.0 if not self.moves else self.hold if self.used == self.old else min(self.hold, self.used + (now - self.before) / 3)
        self.old = self.hold if self.used == self.hold else -1.0
        self.before, self.last = now, max(self.last, now, at + least + self.used) if self.used else now
        return self.last


def trial(node, nodes, seconds=9, anyway=False):
    """The live picture as the page would have it, but with a made-up video: as it is, and through ssh alone as before 31 Dec 2026. So nobody has to look, and what is
    compared is the same. Twice, in turn, and with what the programs there waited for meanwhile: once ws24 made 6 pictures/s in packets and 10 through ssh, and nothing
    told whether that was the way or what else ran there. The first 5 s do not count, since the node finds out in them what the way takes. While somebody looks at that
    desktop, nothing is measured unless ANYWAY: on 1 Jan 2027 this took a third of a processor of Darkhouse from its owner, who watched a film there."""
    import control
    control.DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    for words, alone in (("in single packets", False), ("through ssh alone", True)) * 2:
        try:
            look = control.Look(node, nodes, "trial", None, None, ["vp9", "vp8"], alone)
        except (control.Refused, control.nodes.Problem) as exc:
            raise Problem(f"{node['name']}: {exc}") from None
        if look.views and not anyway:
            look.end()
            print(f"[INFO] {node['name']}: somebody looks at its desktop now, so nothing is measured: that would take pictures from that view. How that one goes: scripts/xlab.sh node picture {node['name']}   To measure all the same: scripts/xlab.sh node try {node['name']}", flush=True)
            return
        if look.views:
            print(f"[WARN] {node['name']}: somebody looks at its desktop now. Both share its processors and the way, so these numbers are lower than for one alone", flush=True)
        even, begun, shown, size, news, busy = Even(), time.monotonic(), [], 0, {}, []
        ended = threading.Timer(seconds + 5, look.end)
        ended.start()
        for part in look.pieces():
            now, head = time.monotonic(), json.loads(part[:part.index(b"\n")])
            if "end" in head:
                break
            look.line.tell({"seen": head["n"], "ms": 0, "work": 0, "waited": True})
            if "how" in head:
                news = head["how"]
                busy.append([news.get(k, 0) for k in ("cpu", "io", "memory")])
            if head["rects"]:
                due = even.plan(head["at"], now * 1000)
                if now - begun > 5:
                    shown, size = [*shown, due], size + len(part)
        ended.cancel()
        gaps = [b - a for a, b in itertools.pairwise(shown)]
        stops = [g for g in gaps if g > 200]
        if len(shown) < 2:
            print(f"[WARN] {node['name']}, {words}: only {len(shown)} pictures came in {seconds} s: {look.single or head.get('end', '')}")
            continue
        waits = [f"{what} {round(sum(n) / len(n))} %" for what, n in zip(("a processor", "the disk", "memory"), zip(*busy)) if sum(n) >= 5 * len(n)]
        packets = f", {news.get('lost', 0)} of 100 packets lost and sent again{f', {news['twice']} more sent twice, since they only came late' if news.get('twice') else ''}" if news.get("packets") else "" if alone else f". No single packets came through{f' ({look.single})' if look.single else ''}, so this is ssh as well"
        print(f"[INFO] {node['name']}, {words}: {len(gaps) * 1000 / max(1, shown[-1] - shown[0], seconds * 900):.1f} pictures/s of 30, stood still {len(stops)} {'time' if len(stops) == 1 else 'times'} for more than 0.2 s{f', {max(stops) / 1000:.1f} s at most' if stops else ''}. "
              f"{size / 125000 / seconds:.1f} Mbit/s, {news.get('kind', '').upper() or 'single pictures'}{' with half the size' if news.get('half') else ''}{', there and back %s ms' % news['way'] if news.get('way') else ''}{packets}. Held back by: {dict(way='the way', node='that computer').get(news.get('limit'), 'nothing')}{f", which needs {news['pack']} ms to pack each one" if news.get('limit') == 'node' and news.get('pack') else ''}. Programs there waited for {', '.join(waits) or 'nothing'}", flush=True)


def speed(node, nodes):
    """Measured over a connection of its own, as the live picture has."""
    argv, text = agent(node, nodes, "speed", share=False)
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=RUN) as err, subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=quiet_env()) as proc:
        way, found, size, seconds = [], None, 0, 0.0
        try:
            proc.stdin.write(text)
            for _ in range(6):
                since = time.monotonic()
                proc.stdin.write(b"ping\n")
                proc.stdin.flush()
                while (line := proc.stdout.readline()) not in (b"pong\n", b""):
                    pass  # a greeting that the shell there prints
                way.append(time.monotonic() - since)
            proc.stdin.write(b"go\n")
            proc.stdin.flush()
            found, since = json.loads(proc.stdout.readline() or b"null"), time.monotonic()
            while part := proc.stdout.read1(1 << 20):
                size += len(part)
            seconds = time.monotonic() - since
        except OSError:
            pass  # it ended; what it said tells why
        with contextlib.suppress(OSError):
            proc.stdin.close()
        proc.wait()
        err.seek(0)
        said = err.read().decode(errors="replace").strip()
    if not found:
        raise Problem(f"{node['name']}: {why(said)[1] if proc.returncode == 255 else said[-250:] or 'the connection ended'}")
    names = {"film": "a film" + ("" if found.get("libyuv") else " (quicker with libyuv)"), "vp9": "a better film (VP9)", "jpeg": "a JPEG", "png": "a PNG"}
    packs = [(names[k], found[k], min(60, 1000 / max(1, found["read"] + found[k]))) for k in names if k in found]
    print(f"[INFO] {node['name']}: connection {size * 8 / 1e6 / max(seconds, 0.001):.1f} Mbit/s, there and back {min(way) * 1000:.0f} ms. "
          f"Its processor (load {found['load']} on {found['cores']} cores) reads the whole desktop, {found['size'][0]}x{found['size'][1]}, in {found['read']} ms"
          + (f" ({found['socket']} ms without shared memory)" if "socket" in found else " (no shared memory)") + "".join(f", packs it as {name} in {ms} ms" for name, ms, _ in packs)
          + (f". No film: {found['no film']}" if "no film" in found else "") + ("" if found["notice"] else ". Its X server does not say what changed")
          + ". If everything moves, at most " + " or ".join(f"{most:.0f} pictures/s as {name.split(' (')[0]}" for name, _, most in packs), flush=True)
    return found


def carries(node, nodes, way, seconds=3.0):
    """How much one way carries, how long an answer takes on it when it is empty and when it is full, and what TCP noted there."""
    import audit
    import paths
    address, relay = paths.split(way)
    direct = not relay and not (not way and node.get("via"))
    ping = ["ping", "-n", "-c", "12", "-i", "0.2", "-W", "1", address or node["address"]]
    out = {"direct": direct, "relay": relay or (not way and node.get("via", "")), "empty": audit.pinged(audit.run(*ping, seconds=20)) if direct else {}}
    argv, text = agent(node, nodes, "audit", "flood", str(seconds), share=False, way=way)
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=RUN) as err, subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, env=quiet_env()) as proc:
        with contextlib.suppress(OSError):
            proc.stdin.write(text)
            proc.stdin.flush()
        while (line := proc.stdout.readline()) not in (b"{}\n", b""):
            pass  # a greeting that the shell there prints
        def meanwhile():
            if direct:
                out["full"] = audit.pinged(audit.run(*ping, seconds=20))

        def cards():
            time.sleep(seconds * 0.6)
            out["here"] = audit.radios_now()
        busy = [threading.Thread(target=t) for t in (meanwhile, cards)] if line else []
        for thread in busy:
            thread.start()
        # What comes in at the card, not only what this test gets: when the live picture runs meanwhile, both share the way.
        out["door"] = audit.door(address or node["address"]) if direct else ""
        base = f"/sys/class/net/{out['door']}/statistics/rx_bytes" if direct else ""
        begun, size, since, tail, card = time.monotonic(), 0, None, b"", 0
        while part := proc.stdout.read1(1 << 18):
            now, tail = time.monotonic(), (tail + part)[-4096:]
            if since is None and now - begun > 0.7:  # TCP needs a moment to find out how fast it may go
                since, size, card = now, 0, audit.number(base)
            size += len(part) if since else 0
        took, card = time.monotonic() - (since or begun), audit.number(base) - card
        with contextlib.suppress(OSError):
            proc.stdin.close()
        proc.wait()
        for thread in busy:
            thread.join()
        err.seek(0)
        said = err.read().decode(errors="replace").strip()
    if not line or since is None or took < 0.5:
        return {**out, "why": why(said)[1] if proc.returncode == 255 else said[-250:] or "the connection ended"}
    length = int.from_bytes(tail[-4:], "big")
    with contextlib.suppress(ValueError):
        out["tcp"] = json.loads(tail[-4 - length:-4])
    out["mbit"] = round(max(size, card) * 8 / 1e6 / took, 1)
    paths.carried(node, way, out["mbit"])
    return out


def audited(names, nodes):
    """Who is short of what, on this computer and on every node in the same seconds, and then how much the ways carry."""
    import audit
    import paths
    chosen = [find(n, nodes) for n in names] if names else [n for n in nodes if not is_here(n)]
    seconds, seen, failed = 8, {}, {}

    def one(node):
        try:
            seen[node["name"]] = json.loads(ask(node, nodes, "audit", "look", str(seconds), seconds=60))
        except (Problem, ValueError) as problem:
            failed[node["name"]] = str(problem)
        except Exception as fault:  # said below, and the others go on
            traceback.print_exc()
            failed[node["name"]] = f"{node['name']}: a fault of this program: {fault!r}"[:300]
    print(f"[INFO] measuring this computer{' and ' if chosen else ''}{', '.join(n['name'] for n in chosen)} for {seconds} s, all at once. Let the live picture run if you want to know what happens then", flush=True)
    threads = [threading.Thread(target=one, args=(n,)) for n in chosen]
    for thread in threads:
        thread.start()
    here = audit.look(seconds)
    for thread in threads:
        thread.join()
    if not shutil.which("ping"):
        print("[INFO] ping is not installed here, so nothing is said below about how long an answer takes, or what gets lost", flush=True)
    print(audit.told("this computer", here), flush=True)
    for name, row in seen.items():
        print(audit.told(name, row), flush=True)
    bad, measured = 0, {}
    for node in chosen:
        name = node["name"]
        before = audit.past(name)
        print(f"  {name}, {audit.in_words(before)}", flush=True)
        try:
            if name in failed:
                raise Problem(failed[name])
            bad += audited_ways(node, nodes, here, seen[name], before, measured)
        except Problem as problem:
            bad += 1
            print(f"[FAILURE] {paths.PLACES.sub('(address)', str(problem))}", flush=True)
        except Exception as fault:
            bad += 1
            traceback.print_exc()
            print(f"[FAILURE] {name}: a fault of this program: {paths.PLACES.sub('(address)', repr(fault))[:300]}", flush=True)
    if shared := audit.common(measured):
        print(f"[INFO] {shared}", flush=True)
    return bad


def audited_ways(node, nodes, here, there, before, measured):
    """One node: how much its ways carry, and everything that slows its picture down. Gives the number of failures."""
    import audit
    import paths
    name, bad, found = node["name"], 0, None
    print(f"[INFO] {name}: how much each direct way carries, one after another", flush=True)
    try:
        found = speed(node, nodes)
    except Problem as problem:
        bad += 1
        print(f"[FAILURE] {paths.PLACES.sub('(address)', str(problem))}", flush=True)
    used, tests, ways, left = paths.now(node), paths.entry(node).get("tests", {}), [], []
    for way in sorted(paths.ways(node, nodes), key=lambda w: w["key"] != used):
        kind = way["kind"] + (f", {way['card']} there" if way["card"] else "")
        if way["key"] != used and (way["hops"] > 1 or len(ways) > 5):
            continue
        if way["key"] != used and not tests.get(way["key"], {}).get("ok", False):
            left += [kind] if way["key"] in tests and not tests[way["key"]].get("away") else []
            continue
        row = {"kind": kind, "used": way["key"] == used, "key": way["key"], **carries(node, nodes, way["key"])}
        ways.append(row)
        air = [f"{card} {where} {w[k]:.0f}" for where, all_, k in (("there", row.get("tcp", {}).get("cards", {}), "to"), ("here", row.get("here", {}), "from")) for card, w in all_.items() if k in w]
        print(f"  {'used  ' if row['used'] else '      '} {kind}: " + (f"{row['mbit']} Mbit/s" if "mbit" in row else f"nothing ({paths.PLACES.sub('(address)', row['why'])})")
              + (f". An answer takes {row['empty']['ms']:.0f} ms, at most {row['empty']['most']:.0f}, lost {row['empty']['lost']} %" if row["empty"] else "") + (f"; when it is full {row['full']['ms']:.0f} ms" if row.get("full") else "")
              + (f". Wi-Fi speed agreed on meanwhile, in Mbit/s: {', '.join(air)}" if air else ""), flush=True)
    measured[name] = ways
    if left:
        print(f"         not measured, because the last sign-in failed there: {'; '.join(left)}", flush=True)
    for row in ways:
        row["next"] = row["key"] == paths.widest(node, audit.MUCH)
    texts, last = audit.reasons(name, here, there, ways, found, before), earlier(name)
    print(f"[{'INFO' if texts else 'SUCCESS'}] {name}: " + ("what slows its picture down, the worst first" if texts else "nothing found that would slow its picture down"), flush=True)
    for n, text in enumerate(texts, 1):
        print(f"  {n}. {text}", flush=True)
    if last:
        print(f"  Before, on {time.strftime('%d %b, %H:%M', time.localtime(last['at']))}: " + ", ".join(f"{w['kind']} {w['mbit']} Mbit/s" for w in last["ways"] if w.get("mbit")) + f"; its processor was busy to {last['cpu']} %", flush=True)
    row = {"at": int(time.time()), "node": name, "ways": [{k: w.get(k) for k in ("kind", "used", "mbit")} for w in ways], **({k: found.get(k) for k in ("read", "jpeg", "film", "load")} if found else {}), "cpu": there["cpu"], "waits": there["waits"]}
    with open(AUDITS, "a") as f:
        f.write(json.dumps(row) + "\n")
    return bad


def earlier(name):
    """The last audit of this node, or nothing."""
    try:
        rows = [json.loads(line) for line in AUDITS.read_text().splitlines()[-200:]]
    except (OSError, ValueError):
        return None
    return next((r for r in reversed(rows) if r["node"] == name), None)


def cards(nodes, name, *words):
    """radios.py on that node, or here."""
    if not is_local(name, nodes):
        return ask(find(name, nodes), nodes, "radios", *words, seconds=60)
    done = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); import radios; radios.main(sys.argv[1:])", str(HERE), *words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60, check=False)
    if done.returncode:
        raise Problem(done.stderr.strip()[-300:])
    return done.stdout


def radio(nodes, name, action, card):
    """First with your own rights. If an administrator has to allow it, sudo asks you in this terminal; nothing is stored.
    Over ssh that is the rule: NetworkManager lets only who sits at the computer change its connections without asking."""
    try:
        print("[SUCCESS] " + cards(nodes, name, "act", action, card).strip())
        return
    except Problem as problem:
        if "NEEDS-ADMIN" not in str(problem):
            raise
    if not sys.stdin.isatty():
        raise Problem(f"an administrator has to allow this. In a terminal: scripts/xlab.sh node radio {name} {action} {card}")
    todo = json.loads(cards(nodes, name, "plan", action, card))
    for argv in todo:
        words = ["sudo", *argv]
        print(f"On {'this computer' if is_local(name, nodes) else name}: {shlex.join(words)}", flush=True)
        code = subprocess.call(words if is_local(name, nodes) else ssh(find(name, nodes), nodes, "-t", "-o", "LogLevel=ERROR") + [there(words)])
        if code:
            raise Problem(f"that ended with code {code}")
    print("[SUCCESS] " + cards(nodes, name, "outcome", action, card, str(len(todo))).strip())


def local(op, *rest):
    """What the agent of a node does, on this computer: in a process of its own, as there."""
    done = subprocess.run([sys.executable, str(HERE / "node_agent.py"), op, *rest], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90, check=False)
    if done.returncode:
        raise Problem(done.stderr.decode(errors="replace").strip()[-400:] or f"ended with code {done.returncode}")
    return done.stdout.decode(errors="replace")


def answer(nodes, name, op, *rest, seconds=60):
    return local(op, *rest) if is_local(name, nodes) else ask(find(name, nodes), nodes, op, *rest, seconds=seconds)


def held_up(nodes, name, seconds=60):
    """What holds this node up, with names for the addresses of nodes, and what to do when its processor unpacks a film."""
    import films
    import paths
    import stalls
    names = {a: n["name"] for n in nodes for a in [n["address"], *(w["key"].split("%")[0].split(" ")[0] for w in paths.ways(n, nodes) if w["key"] and w["hops"] == 1)]}
    found = stalls.named(json.loads(answer(nodes, name, "stalls", "why", seconds=seconds)), {**names, **{a["address"]: "this computer" for a in paths.own_addresses(time.monotonic() // 15)}})
    return {**found, "film": films.told(found["card"], "this computer" if is_local(name, nodes) else name)} if found.get("card") else found


def behind(nodes, found, called):
    """If another node had a program started that uses the disk: which program there does that? It can be stopped or changed only there."""
    out = []
    for what, where in dict.fromkeys((p["as"].split()[0], p["from"]) for f in found["found"] for p in f["who"] if p.get("as") and p.get("from") not in (None, "", "another computer")):
        try:
            who = json.loads(answer(nodes, "here" if where == "this computer" else where, "stalls", "calls", what))
        except (Problem, ValueError) as problem:
            who = {}
            print(f"[WARN] {where} could not be asked who starts {what} on {called}: {why(str(problem))[1]}", flush=True)
        out += [f"On {where} it is {who['name']}{', the service ' + who['unit'] if who['unit'] else ''}, that has {what} run on {called}, seen after {who['after']} s. So the cure is there, not on {called}"] if who else []
    return out


def package(nodes, name, action, what):
    """Bring a package up to date, or install it anew when its files are damaged. The package manager of that node shows what it is
    going to do and asks you; sudo asks for your password in this terminal. Nothing is stored.
    Ref: https://dnf5.readthedocs.io/en/latest/commands/reinstall.8.html"""
    if action not in ("upgrade", "reinstall") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+._-]{0,99}", what):
        raise Problem("say: package NAME upgrade|reinstall PACKAGE")
    line = f"if command -v dnf >/dev/null; then sudo dnf {action} {what}; elif command -v apt-get >/dev/null; then sudo apt-get install {'--only-upgrade' if action == 'upgrade' else '--reinstall'} {what}; else echo 'no package manager that this knows'; false; fi"
    print(f"On {'this computer' if is_local(name, nodes) else name}: {action} {what}", flush=True)
    if not sys.stdin.isatty():
        raise Problem(f"an administrator has to allow this. In a terminal: scripts/xlab.sh node package {name} {action} {what}")
    code = subprocess.call(["sh", "-c", line] if is_local(name, nodes) else ssh(find(name, nodes), nodes, "-t", "-o", "LogLevel=ERROR") + [there(["sh", "-c", line])])
    if code:
        raise Problem(f"that ended with code {code}")
    print("[SUCCESS] A program that runs goes on with its old files until it is started again")


def main(args):
    op, rest = args[0] if args else "", args[1:]
    if op in ("", "list") and not rest:
        show(load())
    elif op == "add" and rest:
        show(add(rest))
    elif op == "remove" and len(rest) == 1:
        nodes = load()
        gone = find(rest[0], nodes)
        if any(n.get("via", "").lower() == gone["name"].lower() for n in nodes):
            raise Problem(f"another node is reached through {gone['name']}, so remove that one first")
        save([n for n in nodes if n is not gone])
        print(f"removed {gone['name']} from the list; its keys and files were not touched")
    elif op == "open" and len(rest) > 2:
        nodes = load()
        there(rest[2:])
        if not is_local(rest[0], nodes) and rest[0].lower() == rest[1].lower():
            return main(["run", rest[0], *rest[2:]])
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so that the key and the connections are tidied up
        return open_window(rest[0], rest[1], nodes, rest[2:])
    elif op == "check" and not rest:
        return 1 if directions(load()) else 0
    elif op == "lend" and len(rest) > 1:  # started by "show" inside a 25.3.0 screen, whose display is in the environment
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        with lending(rest[0], load(), with_window(rest[1:]), dict(os.environ)) as proc:
            code = proc.wait()
            print(proc.said(), file=sys.stderr)
        return code
    elif op == "speed" and len(rest) < 2:
        nodes, bad = load(), 0
        for node in [find(rest[0], nodes)] if rest else [n for n in nodes if not is_here(n)]:
            try:
                speed(node, nodes)
            except Problem as problem:
                bad += 1
                print(f"[FAILURE] {problem}", flush=True)
        return 1 if bad else 0
    elif op == "try" and len(rest) < 2:
        nodes, bad = load(), 0
        for node in [find(rest[0], nodes)] if rest else [n for n in nodes if not is_here(n)]:
            try:
                trial(node, nodes, anyway=bool(rest))
            except Problem as problem:
                bad += 1
                print(f"[FAILURE] {problem}", flush=True)
        return 1 if bad else 0
    elif op == "picture" and len(rest) < 2:
        import audit
        nodes = load()
        for node in [find(rest[0], nodes)] if rest else [n for n in nodes if not is_here(n)]:
            print("\n".join(audit.pictures(node["name"], node["name"])), flush=True)
    elif op == "audit" and len(rest) < 2:
        return 1 if audited(rest, load()) else 0
    elif op == "ways" and len(rest) < 2:
        import paths
        nodes = load()
        fine = [paths.show(n, nodes, addresses=bool(rest)) for n in ([find(rest[0], nodes)] if rest else nodes) if not is_here(n)]
        return 0 if all(fine) else 1
    elif op == "why" and len(rest) < 2:
        nodes = load()
        for name in rest or ["here", *(n["name"] for n in nodes if not is_here(n))]:
            import stalls
            try:
                found, called = held_up(nodes, name), "this computer" if is_local(name, nodes) else name
                print("\n  ".join([*stalls.told(found, called), *stalls.steps(found, name)]), flush=True)
                for line in behind(nodes, found, called):
                    print("  " + line, flush=True)
            except (Problem, ValueError) as problem:
                import paths
                print(f"[FAILURE] {paths.PLACES.sub('(address)', str(problem))}", flush=True)
    elif op == "film" and len(rest) == 2 and rest[1] in ("h264", "off"):
        print(f"[SUCCESS] {json.loads(answer(load(), rest[0], 'film', rest[1]))['text']}, from its next start on. An open one was left alone")
    elif op == "film" and len(rest) < 2:
        import films
        nodes = load()
        for name in rest or ["here", *(n["name"] for n in nodes if not is_here(n))]:
            try:
                print("\n".join(films.told(json.loads(answer(nodes, name, "film")), "this computer" if is_local(name, nodes) else name)), flush=True)
            except (Problem, ValueError) as problem:
                import paths
                print(f"[FAILURE] {paths.PLACES.sub('(address)', str(problem))}", flush=True)
    elif op == "prove" and all(re.fullmatch(r"\d{1,9}", w) for w in rest[1:]):
        import stalls
        nodes = load()
        for name in rest[:1] or ["here", *(n["name"] for n in nodes if not is_here(n))]:
            called = "this computer" if is_local(name, nodes) else name
            try:
                whom = [json.loads(answer(nodes, name, "starts", *rest[1:]))] if rest[1:] else [p["items"] for p in stalls.suspects(json.loads(answer(nodes, name, "stalls", "why")))]
                for items in whom:
                    print(f"{called}: " + json.loads(answer(nodes, name, "stalls", "prove", *items))["text"], flush=True)
                if not whom:
                    print(f"{called}: nothing held it up just now, or only what belongs to others or to your session. So there was nothing to prove", flush=True)
            except (Problem, ValueError) as problem:
                import paths
                print(f"[FAILURE] {called}: {paths.PLACES.sub('(address)', str(problem))}", flush=True)
    elif op == "wake" and len(rest) == 1:
        print(answer(load(), rest[0], "wake").strip())
    elif op == "package" and len(rest) == 3:
        package(load(), *rest)
    elif op == "radio" and len(rest) == 3:
        radio(load(), *rest)
    elif op == "radios" and len(rest) == 1:
        nodes = load()
        print(cards(nodes, rest[0], "show").rstrip())
    elif op in ("tasks", "messages", "cost", "radios") and not rest:
        for name in ["here", *(n["name"] for n in load() if not is_here(n))]:
            print("== " + ("this computer" if name == "here" else name), flush=True)
            try:
                main([op, name, *(["6"] if op in ("tasks", "messages") else [])])
            except Problem as problem:
                print(f"[FAILURE] {problem}", flush=True)
    elif op == "cost" and len(rest) == 1 or op == "tasks" and len(rest) < 3 or op == "task" and len(rest) > 2:
        nodes, words = load(), ["cost"] if op == "cost" else ["show", *rest[1:]] if op == "tasks" else ["act", *rest[1:]]
        if is_local(rest[0], nodes):
            import tasks
            tasks.main(words)
        else:
            print(ask(find(rest[0], nodes), nodes, "tasks", *words).rstrip())
    elif op == "messages" and len(rest) < 3 and all(w.isdigit() for w in rest[1:]):
        nodes, count = load(), [*rest[1:], "20"][0]
        if is_local(rest[0], nodes):
            import messages
            messages.show(int(count))
        else:
            print(ask(find(rest[0], nodes), nodes, "messages", count, seconds=90).rstrip())
    elif op == "copy" and len(rest) == 2:
        copy(*rest)
    elif op in ("signin", "apps", "run", "show", "text", "window", "terminal", "setup") and rest:
        nodes = load()
        node, rest = find(rest[0], nodes), rest[1:]
        if is_here(node) and op != "apps":
            raise Problem(f"{node['name']} is this computer; use scripts/xlab.sh run, or the desk")
        if op == "signin":
            return 0 if signin(node, nodes) else 1
        if op == "apps":
            lists = json.loads(ask(node, nodes, "menus")) if not is_here(node) else __import__("menus").read()
            for kind in ("programs", "settings"):
                print("\n".join(f"{kind[:-1]}\t{r['command']}\t{r['name']}" for r in lists[kind]))
        elif op == "run":
            there(rest)
            print(f"[SUCCESS] {node['name']}: {ask(node, nodes, 'start', *rest).strip()}")
        elif op == "setup":
            if rest not in ([], ["--check"]):
                raise Problem("node setup NAME, or node setup NAME --check")
            url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=HERE, stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
            argv, text = agent(node, nodes, "setup", url, json.dumps(nodes), (HERE.parent / "install.sh").read_text(), *rest)
            print(f"--- {node['name']}", flush=True)
            proc = subprocess.Popen(argv, stdin=subprocess.PIPE, env=quiet_env(), bufsize=0)
            with contextlib.suppress(BrokenPipeError):  # ssh has ended already, and says why
                with memoryview(text) as rest_of_it:
                    sent = 0
                    while sent < len(text):
                        sent += proc.stdin.write(rest_of_it[sent:])
            code = proc.wait()
            proc.stdin.close()
            if code == 255:  # that of ssh itself
                raise Problem(f"{node['name']} was not reached, so nothing happened there. What ssh said is above")
            return code
        elif op == "window":
            print(f"[SUCCESS] {node['name']}: {ask(node, nodes, 'window', *rest).strip()}")
        elif op == "show" and len(rest) > 1:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", rest[0]):
                raise Problem("a screen's name has lower-case letters, digits or dashes")
            how = plan(node["name"], nodes, rest[1:])
            if how["note"]:
                print(f"[INFO] {how['note']}", flush=True)
            os.environ.update(SSH_ASKPASS_REQUIRE="never", XLAB_LABEL=f"{os.path.basename(rest[1])} from {node['name']}")
            os.execv(XLAB, show_here(node, rest[0], how["words"]))
        elif op == "text":
            os.environ.update(SSH_ASKPASS_REQUIRE="never")
            os.execvp("ssh", ssh(node, nodes, "-tt" if not sys.stdin.isatty() else "-t", "-o", "LogLevel=ERROR") + [there(rest)])
        elif op == "terminal":
            # A session that is still there after a dropped connection: the same command comes back to it.
            import paths
            way = paths.now(node)
            os.execvp("ssh", ["ssh", "-t", *(paths.options(node, nodes, way) + (["-p", node["port"]] if node.get("port") else []) if way else route(node, nodes)), target(node), 'infocmp "$TERM" >/dev/null || export TERM=xterm-256color; '
                              'if command -v tmux >/dev/null; then exec tmux new-session -A -s xlab; else exec "${SHELL:-sh}" -l; fi'])
        else:
            raise SystemExit(__doc__)
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.tracebacklimit = 12  # the last steps say it; an endless circle once printed 4000 lines
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        raise SystemExit(f"[FAILURE] {problem}") from None
# END nodes.py
