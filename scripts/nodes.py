#!/usr/bin/env python3
"""Run and manage programs on your other computers, from any of them. Used by `scripts/xlab.sh node`.

  node list                                   your nodes, and whether each can be reached
  node add NAME=[USER@]ADDRESS[:PORT][,via=NAME] ...
  node remove NAME
  node signin NAME                            set up ssh keys for a node, once. Asks you in this terminal
  node apps NAME                              its programs and settings
  node run NAME COMMAND ...                   start it on that node's own desktop
  node show NAME SCREEN COMMAND ...           run it there, show it here in a 25.3.0 screen
  node text NAME COMMAND ...                  run it there, print here what it says
  node window NAME front|back|hide|zoom|close ID
  node terminal NAME                          a shell there
  node setup NAME                             put this project there too, so that you can manage all nodes from it

Everything goes through ssh with your own keys. Nothing listens on the network because of this, nothing is installed on
the other nodes, and no password is stored or passes through this program or the page: ssh itself asks you, in a terminal.
Ideas from Detour, an ssh client: one list of nodes, jump hosts, and a changed server key stops everything before
anything is sent. No code was taken from it. Ref: https://github.com/INotSleep/Detour (license: AGPL-3.0)
Ref: https://man.openbsd.org/ssh and https://man.openbsd.org/ssh_config
"""
import json
import os
import pathlib
import re
import shlex
import shutil
import socket
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
XLAB = str(HERE / "xlab.sh")
FILE = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "xlab/nodes.json"
RUN = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or pathlib.Path.home() / ".cache") / "xlab"
SPEC = re.compile(r"(?P<name>[A-Za-z0-9][A-Za-z0-9-]{0,29})=(?:(?P<user>[a-z_][a-z0-9_.-]{0,31})@)?(?P<address>[A-Za-z0-9][A-Za-z0-9.-]{0,252})"
                  r"(?::(?P<port>[1-9]\d{0,4}))?(?:,via=(?P<via>[A-Za-z0-9][A-Za-z0-9-]{0,29}))?")
PARTS = ("host_probe", "close_windows", "windows", "menus", "node_agent")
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


def route(node, nodes):
    out = ["-p", node["port"]] if node.get("port") else []
    if node.get("via"):
        jump = find(node["via"], nodes)
        if not is_here(jump):
            out += ["-J", target(jump) + (":" + jump["port"] if jump.get("port") else "")]
    return out


def ssh(node, nodes, *more, share=True):
    """Never asks, never accepts an unknown or changed server key. One connection serves many calls for a minute."""
    out = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=10",
           "-o", "ServerAliveCountMax=2", "-o", "ControlPath=" + (f"{RUN}/ssh-%C" if share else "none")]
    if share:
        out += ["-o", "ControlMaster=auto", "-o", "ControlPersist=60"]
    return out + route(node, nodes) + list(more) + [target(node)]


def quiet_env():
    """ssh must fail instead of opening a password box, and its messages must be in English to be understood below."""
    return {**os.environ, "SSH_ASKPASS_REQUIRE": "never", "LC_ALL": "C.UTF-8"}


def bundle():
    """The agent and the modules it needs as one text."""
    lines = ["import sys, types", "def _add(name, text):", "    m = types.ModuleType(name); m.__file__ = '/nonexistent/scripts/' + name + '.py'",
             "    sys.modules[name] = m; exec(compile(text, name, 'exec'), m.__dict__); return m"]
    lines += [f"_add({name!r}, {(HERE / (name + '.py')).read_text()!r})" for name in PARTS]
    lines += ["_a = sys.modules['node_agent']; _a.PROGRAM, _a.SOURCE, _a.LENGTH = None, None, int(sys.argv[1])"]
    lines += ["if sys.argv[2] == 'watch': _a.PROGRAM = " + repr(PROGRAM) + "; _a.SOURCE = _own", "_a.main(sys.argv[2], sys.argv[3:])"]
    return "\n".join(lines).encode() + b"\n"


def agent(node, nodes, op, *rest):
    """The ssh command that runs the agent, and what to write to it first."""
    text = bundle()
    return ssh(node, nodes, "-T") + [shlex.join(["python3", "-c", PROGRAM, str(len(text)), op, *rest])], text


def why(text):
    """What went wrong with ssh: a word for the page and a sentence for you."""
    if "IDENTIFICATION HAS CHANGED" in text:
        return "changed", "its server key has changed, so nothing was sent. Either it was installed again, or something else answers at its address"
    if "Host key verification failed" in text or "host key is known" in text:
        return "new", "its server key is not known here yet. Set up sign-in, and compare the key that ssh shows you"
    if "Permission denied" in text or "Too many authentication failures" in text:
        return "key", "it does not know a key of yours yet. Set up sign-in"
    if "python3" in text and "not found" in text:
        return "python", "it has no python3"
    if any(s in text for s in ("timed out", "No route", "refused", "unreachable", "Could not resolve", "closed by", "reset by", "not responding")):
        last = [s for s in text.strip().splitlines() if s.strip()]
        return "off", "no answer: " + (last[-1].strip() if last else "it may be off, asleep, or without an ssh server")
    return "failed", " ".join(text.split())[-250:] or "the connection ended without a message"


def ask(node, nodes, op, *rest, seconds=40):
    argv, text = agent(node, nodes, op, *rest)
    # stderr goes to a file: a shared connection stays in the background and would keep a pipe open.
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    note = RUN / f"node-{node['name']}.{os.getpid()}.err"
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
        if n.get("via"):
            find(n["via"], nodes)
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
    if "-J" in way:
        at = way.index("-J")
        way[at:at + 2] = ["-o", "ProxyJump=" + way[at + 1]]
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


def show_here(node, nodes, screen, words):
    """The program runs there and draws on a 25.3.0 screen here, through ssh. Trusted forwarding (-Y) lets it see that
    whole screen: a screen of its own, not your desktop. A message bus of its own keeps it from handing over to a copy
    that is open there. Ref: https://man.openbsd.org/ssh#Y"""
    env = ["env", "GDK_BACKEND=x11", "QT_QPA_PLATFORM=xcb", "NO_AT_BRIDGE=1", "LIBGL_ALWAYS_SOFTWARE=1", "XDG_SESSION_TYPE=x11"]
    line = "if command -v dbus-run-session >/dev/null; then exec dbus-run-session -- " + there(env + words) + "; else exec " + there(env + words) + "; fi"
    # The display's key goes with it, so this connection is not shared.
    return [XLAB, "run", screen, *ssh(node, nodes, "-Y", "-C", "-o", "ExitOnForwardFailure=yes", share=False), there(["sh", "-c", line])]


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
            url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=HERE, stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
            argv, text = agent(node, nodes, "setup", url, json.dumps(nodes))
            with subprocess.Popen(argv, stdin=subprocess.PIPE, env=quiet_env()) as proc:
                proc.stdin.write(text)
                proc.stdin.flush()
                return proc.wait()
        elif op == "window":
            print(f"[SUCCESS] {node['name']}: {ask(node, nodes, 'window', *rest).strip()}")
        elif op == "show" and len(rest) > 1:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", rest[0]):
                raise Problem("a screen's name has lower-case letters, digits or dashes")
            ask(node, nodes, "check", *rest[1:2])
            os.environ.update(SSH_ASKPASS_REQUIRE="never", XLAB_LABEL=f"{os.path.basename(rest[1])} from {node['name']}")
            os.execv(XLAB, show_here(node, nodes, rest[0], rest[1:]))
        elif op == "text":
            os.environ.update(SSH_ASKPASS_REQUIRE="never")
            os.execvp("ssh", ssh(node, nodes, "-tt" if not sys.stdin.isatty() else "-t", "-o", "LogLevel=ERROR") + [there(rest)])
        elif op == "terminal":
            os.execvp("ssh", ["ssh", *route(node, nodes), target(node)])
        else:
            raise SystemExit(__doc__)
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        raise SystemExit(f"[FAILURE] {problem}") from None
# END nodes.py
