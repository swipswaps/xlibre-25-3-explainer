"""Why something took its time. Around it:
  before="$(python3 scripts/build_times.py --before)";  ... 2>&1 | tee FILE;  python3 scripts/build_times.py FILE "$before"
With --since instead of FILE it says only what was waited for, in one line.

A step of a build does not say whether it waited for the disk, for memory, for a processor or for the network. The kernel
counts the first three, so what they do not explain is the network, or something that waits for itself. Where it was the
disk, it also says how busy that was, and who wrote most, if the kernel here counts that for each service.
Prints nothing for less than 20 s. Ref: https://docs.kernel.org/accounting/psi.html
Ref: https://docs.kernel.org/admin-guide/iostats.html  https://docs.kernel.org/admin-guide/cgroup-v2.html#io-interface-files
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


def own(text):
    """The longest step that only reads a small file of this project. It needs no network, so its time is this computer's."""
    return max((s for s, name in steps(text) if re.search(r"load (build definition|\.dockerignore)", name)), default=0)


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


def drive(folder=DATA, mounts="/proc/self/mountinfo", blocks="/sys/class/block"):
    """The disk that holds this project, below encryption and partitions: its name, or ""."""
    source, best = "", -1
    for line in pathlib.Path(mounts).read_text().splitlines():
        left, _, right = line.partition(" - ")
        point = re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), left.split()[4])  # a space is written as \\040
        if len(point) >= best and pathlib.Path(folder).is_relative_to(point):
            source, best = right.split()[1], len(point)
    name = os.path.basename(os.path.realpath(source)) if source.startswith("/dev/") else ""
    while name and (below := sorted(os.listdir(f"{blocks}/{name}/slaves")) if os.path.isdir(f"{blocks}/{name}/slaves") else []):
        name = below[0]
    if name and os.path.exists(f"{blocks}/{name}/partition"):
        name = os.path.basename(os.path.dirname(os.path.realpath(f"{blocks}/{name}")))
    return name if name and os.path.exists(f"{blocks}/{name}/stat") else ""


def kind(name, blocks="/sys/class/block"):
    """What it is: (is it an SSD, words for it)."""
    def read(part):
        try:
            return pathlib.Path(blocks, name, part).read_text().strip()
        except OSError:
            return ""
    ssd = read("queue/rotational") == "0"
    return ssd, f"{name} ({'SSD' if ssd else 'hard disk with moving parts'}{', ' + read('device/model') if read('device/model') else ''})"


def counted(name, blocks="/sys/class/block", groups="/sys/fs/cgroup"):
    """What the disk did since this computer started: times read and written, the milliseconds for that, and the bytes of each service."""
    if not name:
        return {}
    n = [int(v) for v in pathlib.Path(blocks, name, "stat").read_text().split()]
    out, number = {"reads": n[0], "read_ms": n[3], "writes": n[4], "write_ms": n[7], "busy_ms": n[9]}, pathlib.Path(blocks, name, "dev").read_text().strip()
    for folder, below, files in os.walk(groups):
        unit = os.path.basename(folder)
        # user@1000.service holds the services of your desktop, and its number counts them all once more.
        if "io.stat" not in files or not unit.endswith((".service", ".scope")) or any(b.endswith((".slice", ".service", ".scope")) for b in below):
            continue
        try:
            wrote = re.search(rf"^{number} .*?wbytes=(\d+)", pathlib.Path(folder, "io.stat").read_text(), re.M)
        except OSError:  # it has just ended
            continue
        if wrote:
            unit = "by:" + re.sub(r"^docker-([0-9a-f]{12})[0-9a-f]+\.scope$", r"container-\1", unit)
            out[unit] = out.get(unit, 0) + int(wrote[1])
    return out


def disk_said(name, before, after):
    """One or two lines: how busy it was, and who wrote."""
    if not name or "busy_ms" not in before:
        return []
    more = {k: after[k] - before.get(k, 0) for k in after}
    each = [f"{word} took {more[ms] / more[n]:.0f} ms on average" for word, n, ms in (("a write", "writes", "write_ms"), ("a read", "reads", "read_ms")) if more[n]]
    out = [f"the disk {kind(name)[1]} was at work in {min(100, round(more['busy_ms'] / 10 / max(more['at'], 0.001)))} % of that time; " + ", ".join(each)]
    wrote = sorted(((v, k[3:]) for k, v in more.items() if k.startswith("by:") and v > 0), reverse=True)
    if wrote:
        out.append("most was written by " + ", ".join(f"{unit} ({v / 1e6:.1f} MB)" for v, unit in wrote[:4]))
    return out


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
    """How long its name and a connection take together."""
    began = time.perf_counter()
    try:
        with socket.create_connection((host, 443), timeout=5):
            return f"{(time.perf_counter() - began) * 1000:.0f} ms"
    except OSError as exc:
        return f"no ({exc})"


def main(words):
    name = drive()
    after = {**pressure(), **counted(name)}
    if words == ["--before"]:
        print(" ".join(f"{k}={v:.3f}" for k, v in after.items()))
        return
    file, before = words
    before = {k: float(v) for k, v in (w.rsplit("=", 1) for w in before.split())}
    if after["at"] - before["at"] < 20:
        return
    share = shares(before, after)
    waited = [verdict(share)] + (disk_said(name, before, after) if share.get("io", 0) >= 20 else [])
    if file == "--since":
        print("\n".join(f"[INFO] {line}" for line in waited))
        return
    print(f"[INFO] this took {after['at'] - before['at']:.0f} s. Its longest steps (several run at the same time):")
    text = pathlib.Path(file).read_text(errors="replace")
    for seconds, name in steps(text)[:4]:
        print(f"  {seconds:6.1f} s  {name}")
    print("\n".join(f"[INFO] {line}" for line in waited))
    ms = disk()
    print(f"[INFO] a small write to the disk takes {ms:.0f} ms{', which is slow: under 10 is usual for an SSD' if ms > 40 and (not name or kind(name)[0]) else ''}")
    if own(text) >= 1:
        print(f"[INFO] a step that only reads a small file of this project took {own(text):.1f} s. That needs no network, so Docker waited for the disk of this computer")
    print("[INFO] Docker Hub answers after " + ", ".join(reach(host) for host in HOSTS) + " (list, sign-in, files)")


if __name__ == "__main__":
    main(sys.argv[1:])
# END build_times.py
