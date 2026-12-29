"""Why something took its time. Around it:
  before="$(python3 scripts/build_times.py --before)";  ... 2>&1 | tee FILE;  python3 scripts/build_times.py FILE "$before"
With --since instead of FILE it says only what was waited for, in one line.

A step of a build does not say whether it waited for the disk, for memory, for a processor or for the network. The kernel
counts the first three, so what they do not explain is the network, or something that waits for itself. A lookup that is
quick the second time had to read its data from the disk first.
Prints nothing for less than 20 s. Ref: https://docs.kernel.org/accounting/psi.html
"""
import os
import pathlib
import re
import socket
import statistics
import subprocess
import sys
import tempfile
import time

DATA = pathlib.Path(__file__).resolve().parent.parent / "data"
STEP = re.compile(r"^#(\d+) (\[.+|exporting to image)$")
DONE = re.compile(r"^#(\d+) DONE ([\d.]+)s$")
PART = re.compile(r"^#(\d+) (resolve|exporting|unpacking|naming|extracting) .*?([\d.]+)s done$")
WAITS = {"io": "the disk", "memory": "memory", "cpu": "a processor"}
# Who answers when an image is looked up: the list, the permission, and the files behind it.
HOSTS = ("registry-1.docker.io", "auth.docker.io", "production.cloudfront.docker.com")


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


def slowest(text):
    """The image whose lookup took longest, if that was slow, and how long."""
    found = re.findall(r"^#(\d+) \[.*load metadata for (\S+)$", text, re.M)
    took = {n: float(s) for n, s in re.findall(r"^#(\d+) DONE ([\d.]+)s$", text, re.M)}
    rows = sorted(((took.get(n, 0), image) for n, image in set(found)), reverse=True)
    return (rows[0][1], rows[0][0]) if rows and rows[0][0] >= 5 else None


def again(image):
    """Look the same image up once more, now that everything about it was just read: seconds."""
    began = time.monotonic()
    done = subprocess.run(["docker", "build", "--quiet", "--output", "type=cacheonly", "-"], input=f"FROM {image}\n", text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    return time.monotonic() - began, done.stdout.strip().splitlines()[-1] if done.returncode and done.stdout.strip() else ""


def pressure(folder="/proc/pressure"):
    """Seconds since the start of this computer in which at least one program waited for the disk, for memory, for a processor."""
    out = {"at": time.monotonic()}
    for kind in WAITS:
        try:
            out[kind] = int(re.search(r"^some .*total=(\d+)", pathlib.Path(folder, kind).read_text(), re.M)[1]) / 1e6
        except (OSError, TypeError):  # not every kernel counts this
            pass
    return out


def shares(before, after):
    """How much of the time in between, in percent."""
    time_ = max(after["at"] - before["at"], 0.001)
    return {k: min(100, round(100 * (after[k] - before[k]) / time_)) for k in WAITS if k in before and k in after}


def verdict(share):
    if not share:
        return "this kernel does not count what programs wait for"
    said = ", ".join(f"for {WAITS[k]} in {v} %" for k, v in share.items())
    worst = max(share, key=share.get)
    why = f"mostly {WAITS[worst]}" if share[worst] >= 50 else "so it waited for the network, or on purpose" if share[worst] < 20 else "no single cause"
    return f"of that time, something waited {said}: {why}"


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


def reach(host):
    """How long its name takes, and a connection over each kind of address: a dead kind makes others wait for it."""
    began = time.perf_counter()
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        return f"its name is not found: {exc}"
    out = [f"name {(time.perf_counter() - began) * 1000:.0f} ms"]
    for family, label in ((socket.AF_INET6, "IPv6"), (socket.AF_INET, "IPv4")):
        address = next((a for f, *_, a in found if f == family), None)
        if not address:
            continue
        with socket.socket(family, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            began = time.perf_counter()
            try:
                s.connect(address)
                out.append(f"{label} {(time.perf_counter() - began) * 1000:.0f} ms")
            except OSError as exc:
                out.append(f"{label} no: {exc}")
    return ", ".join(out)


def main(words):
    if words == ["--before"]:
        print(" ".join(f"{k}={v:.3f}" for k, v in pressure().items()))
        return
    after = pressure()
    file, before = words
    before = {k: float(v) for k, v in (w.split("=") for w in before.split())}
    if after["at"] - before["at"] < 20:
        return
    if file == "--since":
        print(f"[INFO] {verdict(shares(before, after))}")
        return
    print(f"[INFO] this took {after['at'] - before['at']:.0f} s. Its longest steps (several run at the same time):")
    text = pathlib.Path(file).read_text(errors="replace")
    for seconds, name in steps(text)[:4]:
        print(f"  {seconds:6.1f} s  {name}")
    print(f"[INFO] {verdict(shares(before, after))}")
    ms = disk()
    print(f"[INFO] a small write to the disk takes {ms:.0f} ms{', which is slow: under 10 is usual for an SSD' if ms > 40 else ''}")
    if found := slowest(text):
        middle = pressure()
        took, error = again(found[0])
        print(f"[INFO] looking up {found[0].split('@')[0]} took {found[1]:.1f} s; the same again takes {took:.1f} s{': ' + error if error else ''}")
        if took >= 5:
            print(f"[INFO] {verdict(shares(middle, pressure()))}")
    for host in HOSTS:
        print(f"[INFO] {host}: {reach(host)}")


if __name__ == "__main__":
    main(sys.argv[1:])
# END build_times.py
