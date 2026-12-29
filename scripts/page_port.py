"""Which port the page has: python3 scripts/page_port.py [PORT]

Keeps the port that the page has now or had before; otherwise it takes the first free one from 8080 on. The choice is
saved in .env, where "docker compose up" finds it, and in data/page.port, where the control desk does. Prints the port.
Ref: https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/
"""
import pathlib
import re
import socket
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LINE = re.compile(r"^FRONTEND_PORT=[\"']?(\d+)[\"']?[ \t]*$", re.M)


def read(file):
    return file.read_text() if file.exists() else ""


def free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # a connection that ended a moment ago does not count
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def running():
    """The port of the page's container, if it runs."""
    said = subprocess.run(["docker", "compose", "port", "frontend", "80"], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False).stdout
    found = re.search(r":([1-9]\d*)\s*$", said)
    if not found and "is not running" not in said:
        print(said.strip(), file=sys.stderr)
    return int(found[1]) if found else 0


def choose(asked, now, before):
    """The port, and what to tell you about it."""
    if asked:
        if not 1024 <= asked <= 65535:
            raise SystemExit(f"[FAILURE] {asked} cannot be the page's port: choose one from 1024 to 65535")
        if asked != now and not free(asked):
            raise SystemExit(f"[FAILURE] port {asked} is taken by another program. Without a number, a free one is chosen")
        return asked, ""
    if now:
        return now, ""
    wanted = next(iter(before), 8080)
    port = next((p for p in [*before, *range(8080, 8180)] if free(p)), 0)
    if not port:
        raise SystemExit("[FAILURE] every port from 8080 to 8179 is taken")
    return port, "" if port == wanted else f"[INFO] port {wanted} is taken by another program, so the page gets {port}"


def save(port, env, note):
    line, old = f"FRONTEND_PORT={port}", read(env)
    new = LINE.sub(line, old) if LINE.search(old) else old + ("" if old.endswith("\n") or not old else "\n") + line + "\n"
    for file, text in ((env, new), (note, f"{port}\n")):
        if read(file) != text:
            file.parent.mkdir(exist_ok=True)
            file.write_text(text)
        if read(file) != text:
            raise SystemExit(f"[FAILURE] read-after-write mismatch: {file}")


def main(words):
    if len(words) > 1 or (words and not words[0].isdigit()):
        raise SystemExit(__doc__)
    env, note = ROOT / ".env", ROOT / "data/page.port"
    before = [int(n) for n in LINE.findall(read(env)) + re.findall(r"^(\d+)$", read(note).strip())]
    port, said = choose(int(words[0]) if words else 0, running(), before)
    save(port, env, note)
    if said:
        print(said, file=sys.stderr)
    print(port)


if __name__ == "__main__":
    main(sys.argv[1:])
# END page_port.py
