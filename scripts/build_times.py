"""Why a build took its time: python3 scripts/build_times.py FILE, where FILE holds what "docker compose build" printed.

Prints its longest steps and, because a step cannot say whether it waited for the disk or for the network, how long a
small write takes here and how long Docker Hub takes to answer. Says nothing about a build of less than 20 s.
Ref: https://docs.docker.com/build/building/variables/#buildkit_progress  https://docs.python.org/3/library/os.html#os.fsync
"""
import os
import pathlib
import re
import socket
import statistics
import sys
import tempfile
import time

DATA = pathlib.Path(__file__).resolve().parent.parent / "data"
STEP = re.compile(r"^#(\d+) (\[.+|exporting to image)$")
DONE = re.compile(r"^#(\d+) DONE ([\d.]+)s$")
PART = re.compile(r"^#(\d+) (resolve|exporting|unpacking|naming|extracting) .*?([\d.]+)s done$")


def steps(text):
    """(seconds, step), the longest first. A step that was not built again can still have waited for a part of itself."""
    names, took = {}, {}
    for line in text.splitlines():
        line = line.strip()
        if found := STEP.match(line):
            names.setdefault(found[1], re.sub(r"@sha256:[0-9a-f]+", "", found[2]))
        elif found := DONE.match(line):
            took[found[1]] = max(took.get(found[1], 0), float(found[2]))
        elif found := PART.match(line):
            took[found[1]] = max(took.get(found[1], 0), float(found[3]))
    return sorted(((s, names.get(n, f"step {n}")) for n, s in took.items()), reverse=True)


def disk():
    """Milliseconds until 4 kB are safely on the disk of data/: the middle one of five."""
    out = []
    with tempfile.TemporaryFile(dir=DATA) as f:
        for _ in range(5):
            began = time.perf_counter()
            f.write(bytes(4096))
            f.flush()
            os.fsync(f.fileno())
            out.append((time.perf_counter() - began) * 1000)
    return statistics.median(out)


def hub(host="registry-1.docker.io"):
    began = time.perf_counter()
    try:
        with socket.create_connection((host, 443), timeout=5):
            return f"Docker Hub answers after {(time.perf_counter() - began) * 1000:.0f} ms"
    except OSError as exc:
        return f"Docker Hub cannot be reached directly: {exc}"


def main(file):
    rows = steps(pathlib.Path(file).read_text(errors="replace"))
    if sum(s for s, _ in rows) < 20:
        return
    print("[INFO] the longest steps of this build (several run at the same time):")
    for seconds, name in rows[:4]:
        print(f"  {seconds:6.1f} s  {name}")
    ms = disk()
    print(f"[INFO] a small write to the disk takes {ms:.0f} ms{', which is slow: under 10 is usual for an SSD' if ms > 40 else ''}; {hub()}")


if __name__ == "__main__":
    main(sys.argv[1])
# END build_times.py
