"""Which ports the page and its storage have: python3 scripts/page_port.py [PORT OF THE PAGE]

Both keep the port that they have now or had before; otherwise they take the first free one, the page from 8080 on and the
storage from 8000 on. The choice is saved in .env, where "docker compose up" finds it, and the page's port also in
data/page.port, where the control desk does. Prints the port of the page, and who has a port that it could not get.
The page here reaches its storage through its own address (nginx.conf), so any port will do. Only the public site asks
for the storage at port 8000 itself.
Ref: https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/
"""
import json
import pathlib
import pwd
import re
import shutil
import socket
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAMES = {"frontend": "FRONTEND_PORT", "backend": "BACKEND_PORT"}
FIRST = {"frontend": 8080, "backend": 8000}


def read(file):
    return file.read_text() if file.exists() else ""


def line(name):
    return re.compile(rf"^{name}=[\"']?(\d+)[\"']?[ \t]*$", re.M)


def said(*words):
    return subprocess.run(words, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False).stdout


def free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # a connection that ended a moment ago does not count
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def owner(text, containers):
    """Who listens, from what "ss -ltnpeH" says. It tells the control group of every program, also of those of other users,
    and that names the container or the service. Ref: https://man7.org/linux/man-pages/man8/ss.8.html"""
    group = (re.search(r"cgroup:(\S+)", text) or ["", ""])[1]
    if found := re.search(r"[0-9a-f]{64}", group):
        return f"the container {containers.get(found[0], found[0][:12])}"
    program = re.search(r'users:\(\("([^"]+)",pid=(\d+)', text)
    service = re.search(r"([^/]+\.service)$", group)
    if program:
        return f"{program[1]} (process {program[2]}{', ' + service[1] if service else ''})"
    if service:
        return f"the service {service[1]}"
    if user := re.search(r"uid:(\d+)", text):
        try:
            return f"a program of {pwd.getpwuid(int(user[1])).pw_name}"
        except KeyError:
            pass
    return "a program of root" if text.strip() else "another program"


def holder(port):
    if name := said("docker", "ps", "--filter", f"publish={port}", "--format", "{{.Names}}").strip():
        return f"the container {name}"
    if not shutil.which("ss"):
        return "another program"
    containers = dict(row.split(" ", 1) for row in said("docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}").splitlines() if " " in row)
    return owner(said("ss", "-ltnpeH", f"sport = :{port}"), containers)


def running(text):
    """The ports of the containers that run, from "docker compose ps --format json": one row in a line, or all in one list."""
    out, other = {}, []
    for part in text.splitlines():
        try:
            rows = json.loads(part)
        except ValueError:
            other.append(part)
            continue
        for row in rows if isinstance(rows, list) else [rows]:
            for port in row.get("Publishers") or []:
                if port.get("PublishedPort"):
                    out[row["Service"]] = port["PublishedPort"]
    return out, "\n".join(other)


def choose(asked, now, before, first=8080, taken=()):
    """The port, and the one that it could not get."""
    if asked:
        if not 1024 <= asked <= 65535:
            raise SystemExit(f"[FAILURE] {asked} cannot be the page's port: choose one from 1024 to 65535")
        if asked != now and not free(asked):
            raise SystemExit(f"[FAILURE] port {asked} is taken by {holder(asked)}. Without a number, a free one is chosen")
        return asked, 0
    if now:
        return now, 0
    wanted = next(iter(before), first)
    port = next((p for p in [*before, *range(first, first + 100)] if p not in taken and free(p)), 0)
    if not port:
        raise SystemExit(f"[FAILURE] every port from {first} to {first + 99} is taken")
    return port, 0 if port == wanted else wanted


def save(ports, env, note):
    new = read(env)
    for service, port in ports.items():
        entry = f"{NAMES[service]}={port}"
        old = line(NAMES[service])
        new = old.sub(entry, new) if old.search(new) else new + ("" if new.endswith("\n") or not new else "\n") + entry + "\n"
    for file, text in ((env, new), (note, f"{ports['frontend']}\n")):
        if read(file) != text:
            file.parent.mkdir(exist_ok=True)
            file.write_text(text)
        if read(file) != text:
            raise SystemExit(f"[FAILURE] read-after-write mismatch: {file}")


def main(words):
    if len(words) > 1 or (words and not words[0].isdigit()):
        raise SystemExit(__doc__)
    env, note = ROOT / ".env", ROOT / "data/page.port"
    now, other = running(said("docker", "compose", "ps", "--format", "json"))
    if other:
        print(other, file=sys.stderr)
    before = {s: [int(n) for n in line(name).findall(read(env))] for s, name in NAMES.items()}
    before["frontend"] += [int(n) for n in re.findall(r"^(\d+)$", read(note).strip())]
    ports = {}
    for service, what in (("frontend", "page"), ("backend", "storage")):
        ports[service], missed = choose(int(words[0]) if words and service == "frontend" else 0, now.get(service, 0), before[service], FIRST[service], ports.values())
        if missed:
            more = ". Only the public site asks for it there; its button for your own copy still works" if service == "backend" else ""
            print(f"[INFO] port {missed} is taken by {holder(missed)}, so the {what} gets {ports[service]}{more}", file=sys.stderr)
    save(ports, env, note)
    print(ports["frontend"])


if __name__ == "__main__":
    main(sys.argv[1:])
# END page_port.py
