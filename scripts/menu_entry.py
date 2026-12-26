#!/usr/bin/env python3
"""Menu entries that start a program in a 25.3.0 window. Used by `scripts/xlab.sh menu`.

  menu_entry.py add COMMAND      for example: menu_entry.py add kate
  menu_entry.py remove COMMAND
  menu_entry.py list

Entries are files named xlab-*.desktop in ~/.local/share/applications. Nothing else is changed.
Ref: https://specifications.freedesktop.org/desktop-entry-spec/latest/exec-variables.html
"""
import configparser
import os
import pathlib
import re
import shlex
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import host_probe

FOLDER = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share") / "applications"


def quote(word):
    """One argument of an Exec line: double quotes, then the escapes of the file format itself."""
    if re.fullmatch(r"[\w@+=:,./-]+", word):
        return word
    word = re.sub(r'(["`$\\])', r"\\\1", word).replace("%", "%%")
    return '"' + word.replace("\\", "\\\\") + '"'


def window_name(command):
    words = shlex.split(command)
    return re.sub(r"[^a-z0-9]+", "-", " ".join([os.path.basename(words[0])] + words[1:]).lower()).strip("-")[:40]


def add(command):
    source = next((p for p in host_probe.programs(files=True) if p["command"] == command), None)
    if not source:
        raise SystemExit(f"not in your menus: {command} (see scripts/xlab.sh apps)")
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read_string(pathlib.Path(source["file"]).read_text(errors="replace"))
    old = ini["Desktop Entry"]
    name = window_name(command)
    run = [str(host_probe.REPO / "scripts/xlab.sh"), "run", name] + shlex.split(command)
    files = re.search(r"%[fFuU]", old.get("Exec", ""))  # so that "Open with" can hand over a file
    lines = ["[Desktop Entry]", "Type=Application", f"Name={old.get('Name', command)} (XLibre 25.3.0)",
             "Comment=Runs in its own X server window", f"Icon={old.get('Icon', '')}",
             f"Categories={old.get('Categories', '')}", "Terminal=false",
             "Exec=" + " ".join(quote(w) for w in run) + (f" {files[0]}" if files else "")]
    body = "\n".join(lines) + "\n"
    target = FOLDER / f"xlab-{name}.desktop"
    FOLDER.mkdir(parents=True, exist_ok=True)
    target.write_text(body)
    if target.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(target))
    print(f"{old.get('Name', command)} (XLibre 25.3.0)")


def remove(command):
    target = FOLDER / f"xlab-{window_name(command)}.desktop"
    if not target.exists():
        raise SystemExit("no such menu entry: " + str(target))
    target.unlink()
    print(target.name)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("add", "remove"):
        {"add": add, "remove": remove}[sys.argv[1]](sys.argv[2])
    elif sys.argv[1:] == ["list"]:
        print("\n".join(p.name for p in sorted(FOLDER.glob("xlab-*.desktop"))) or "none")
    else:
        raise SystemExit(__doc__)
# END menu_entry.py
