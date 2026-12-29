#!/usr/bin/env python3
"""The programs and settings in the menus of this computer, with their pictures.

Used by control.py here, and by node_agent.py on your other nodes.
"""
import base64
import configparser
import hashlib
import os
import pathlib
import re

import host_probe


def data_dirs():
    return [pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")] + \
        [pathlib.Path(d) for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]


def icon(entry, themes):
    """The picture of a menu entry as a data: address, or an empty text. 48 dots are enough for a button.
    Ref: https://specifications.freedesktop.org/icon-theme-spec/latest/"""
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        ini.read_string(pathlib.Path(entry).read_text(errors="replace"))
        name = ini["Desktop Entry"].get("Icon", "")
    except (OSError, KeyError, configparser.Error):
        return ""
    if not name:
        return ""
    name = re.sub(r"\.(png|svg|xpm)$", "", name) if "/" not in name else name
    places = [pathlib.Path(name)] if name.startswith("/") else [
        t / part / f"{name}.{kind}" for t in themes for size in ("48x48", "64x64", "scalable", "128x128", "256x256", "32x32", "48", "64")
        for part in ((f"{size}/apps", f"{size}/categories", f"apps/{size}") if t.name != "pixmaps" else (".",)) for kind in ("png", "svg")]
    for place in places:
        kind = {".png": "png", ".svg": "svg+xml"}.get(place.suffix)
        try:
            if kind and place.stat().st_size < 60000:
                return f"data:image/{kind};base64," + base64.b64encode(place.read_bytes()).decode()
        except OSError:
            continue
    return ""


def stamp():
    """Changes when a program is installed or removed."""
    out = []
    for d in data_dirs():
        try:
            out.append((d / "applications").stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return hashlib.sha256(repr(out).encode()).hexdigest()[:12]


def read(icons=True):
    settings = []
    lists = {"programs": host_probe.programs(files=True, settings=settings), "settings": settings}
    if not icons:
        return lists
    folders = [d / "icons" for d in data_dirs()]
    themes = [f / "hicolor" for f in folders] + [d / "pixmaps" for d in data_dirs()]
    themes += [t for f in folders if f.is_dir() for t in sorted(f.iterdir()) if t.name not in ("hicolor", "default") and t.is_dir()]
    for row in lists["programs"] + settings:
        row["icon"] = icon(row["file"], themes)
    return lists


def plain(lists):
    return {kind: [{k: r[k] for k in ("name", "command", "icon", "kinds") if k in r} for r in rows] for kind, rows in lists.items()}
# END menus.py
