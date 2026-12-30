#!/usr/bin/env python3
"""Results of `scripts/xlab.sh test`, kept in data/program_tests.json (ignored by git).

  program_tests.py look FILE                               number of colors, and a short name for the picture
  program_tests.py save PROGRAM STATUS SECONDS TEXT FILE COMMAND NEEDS KEYS   keep one result, with a small picture; KEYS is saves, lost, yes, no, moves or empty
  program_tests.py unexplained                             failures that xlab.sh compare has not looked at
  program_tests.py failed                                  commands that failed, or that work only with an extra option
  program_tests.py cause PROGRAM server|setup|program|varies|service   what xlab.sh found out
  program_tests.py summary                                 all results in a few lines
  program_tests.py needs PROGRAM                           the options without which it crashed, if any

FILE is the output of xwd, or an empty file when no window appeared. No packages needed.
Ref: https://gitlab.freedesktop.org/xorg/proto/xorgproto/-/blob/master/include/X11/XWDFile.h
Ref: https://www.w3.org/TR/png-3/
"""
import base64
import datetime
import json
import os
import pathlib
import struct
import sys
import zlib

STORE = pathlib.Path(__file__).resolve().parent.parent / "data/program_tests.json"
PICTURES, WIDTH = 24, 240  # every result is kept, but only the newest have a picture


def picture(path):
    """Width, height, bytes per line and pixels of an xwd file with 32 bits per pixel, or None."""
    raw = pathlib.Path(path).read_bytes()
    if len(raw) < 100:
        return None
    head = struct.unpack(">25I", raw[:100])
    if head[11] != 32 or head[7] != 0:  # only the format that Xephyr uses: 32 bits, least significant byte first
        return None
    return head[4], head[5], head[12], raw[head[0] + head[19] * 12:]


def colors(path):
    pic = picture(path)
    if not pic:
        return 0
    width, height, stride, data = pic
    seen = set()
    for y in range(height):
        seen.update(p & 0xFFFFFF for p in struct.unpack_from(f"<{width}I", data, y * stride))
        if len(seen) > 99:
            break
    return len(seen)


def thumbnail(path):
    """A PNG as a data: address. Fewer shades make it about 10 kB."""
    pic = picture(path)
    if not pic:
        return ""
    width, height, stride, data = pic
    step = max(1, -(-width // WIDTH))
    rows = []
    for y in range(0, height - step + 1, step):
        row = bytearray(b"\0")
        for x in range(0, width - step + 1, step):
            total = [0, 0, 0]
            for dy in range(step):
                for dx in range(step):
                    at = (y + dy) * stride + (x + dx) * 4
                    for c in range(3):
                        total[c] += data[at + 2 - c]
            row += bytes(min(255, round(t / step ** 2 / 17) * 17) for t in total)
        rows.append(bytes(row))
    if not rows:
        return ""

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]) // 3, len(rows), 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def load():
    try:
        return json.loads(STORE.read_text())
    except FileNotFoundError:
        return []


def write(results):
    body = json.dumps(results)
    STORE.parent.mkdir(exist_ok=True)
    part = STORE.with_name(f"{STORE.name}.{os.getpid()}")
    part.write_text(body)
    if part.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(part))
    os.replace(part, STORE)


def save(program, status, seconds, text, path, command, needs, keys):
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    new = {"program": program, "status": status, "seconds": int(seconds), "text": text, "command": command, "needs": needs, "keys": keys, "when": now, "picture": thumbnail(path)}
    old = next((r for r in load() if r["program"] == program), {})
    if status in ("failed", "empty") and old.get("status") == status and old.get("cause"):
        new["cause"] = old["cause"]  # it fails as before, so what "xlab.sh compare" found still stands
    results = [new] + [r for r in load() if r["program"] != program]
    write(results[:PICTURES] + [{**r, "picture": ""} for r in results[PICTURES:]])


CAUSES = {"server": "25.3.0 itself", "setup": "the settings of xlab.sh", "program": "the program, not 25.3.0", "varies": "it comes and goes", "service": "this computer, not 25.3.0"}


def summary(results):
    """What works, and for the rest each reason in its own words."""
    good = [r for r in results if r["status"] == "opened"]
    out = [f"{len(results)} programs were tested on 25.3.0, {len(good)} of them opened"]
    if saved := sum(r.get("keys") == "saves" for r in good):
        out[0] += f", and {saved} also typed and saved a text"
    for r in good:
        if r.get("needs"):
            out.append(f"  {r['program']}: opens only with {r['needs']}")
    for r in results:
        if r["status"] != "opened":
            cause = CAUSES.get(r.get("cause"), "")
            out.append(f"  {r['program']}: {r['status']}, {r['text'].strip() or 'without a message'}{f'. The cause: {cause}' if cause else ''} ({r['when'][:10]})")
    return "\n".join(out)


if __name__ == "__main__":
    if sys.argv[1:2] == ["look"] and len(sys.argv) == 3:
        print(colors(sys.argv[2]), zlib.crc32(pathlib.Path(sys.argv[2]).read_bytes()))
    elif sys.argv[1:2] == ["save"] and len(sys.argv) == 10:
        save(*sys.argv[2:])
    elif sys.argv[1:] == ["unexplained"]:
        print("\n".join(r["program"] for r in load() if r["status"] in ("failed", "empty") and not r.get("cause")))
    elif sys.argv[1:] == ["summary"]:
        print(summary(load()))
    elif sys.argv[1:] == ["failed"]:
        for r in load():
            if r["status"] in ("failed", "empty") or r.get("needs"):
                print(r.get("command") or r["program"])
    elif sys.argv[1:2] == ["cause"] and len(sys.argv) == 4 and sys.argv[3] in CAUSES:
        if not any(r["program"] == sys.argv[2] for r in load()):
            raise SystemExit(f"{sys.argv[2]} has not been tested on 25.3.0 yet: xlab.sh test {sys.argv[2]}")
        write([{**r, "cause": sys.argv[3]} if r["program"] == sys.argv[2] else r for r in load()])
    elif sys.argv[1:2] == ["needs"] and len(sys.argv) == 3:
        print(next((r["needs"] for r in load() if r["program"].split()[0] == sys.argv[2] and r.get("needs")), ""))
    else:
        raise SystemExit(__doc__)
# END program_tests.py
