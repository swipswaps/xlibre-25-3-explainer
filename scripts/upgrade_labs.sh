#!/usr/bin/env bash
# scripts/upgrade_labs.sh: guided, source-grounded labs for xlibre-25-3-explainer.
#
# BASE: commit 57f150d (2026-12-25 21:22 -0500). The chat logs stop about 20 commits earlier.
#   If src/App.jsx has changed since then, this script stops instead of overwriting your work.
#
# WHAT WAS WRONG, WITH EVIDENCE (tag xlibre-xserver-25.3.0 = commit b8d1e1174d00)
#  1 "superPower is unrestricted" is incomplete. hookReceive() has no superPower exemption and
#    selections are renamed per namespace. Confirmed on Xvfb built from the tag.
#    https://github.com/X11Libre/xserver/blob/xlibre-xserver-25.3.0/Xext/namespace/hook-receive.c
#  2 superpower was a per-client checkbox. In the server it belongs to the namespace:
#    "Bool superPower;" in struct Xnamespace, Xext/namespace/namespace.h
#  3 The 85/75/45/55 % maturity chart had no source. Removed.
#  4 Xsixel "encoded KB" was raw size times 0.55 or 0.92. Now real bytes are encoded.
#    "Include whole sixel bands so padding cannot overwrite undamaged pixels."  hw/xsixel/present.c
#  5 "Execute" ran nothing; it saved the settings. Tasks now complete on observed results.
#  6 Xmodesetting was shown as an explicit-sync target. hw/kdrive never sets the fenced flush:
#    "Synced copies need the driver's fenced flush for the release point"  Xext/present/present_scmd.c
#  7 The Xmodesetting quote credited to PR 3695 is from the wiki and had been altered:
#    "makes use of the kernel's modesetting facilities (DRM/KMS)"
#    https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
#  8 Notes saved offline were overwritten when the backend came online. They are now sent first.
#  9 Every self-check left a row in SQLite. There is now a DELETE endpoint and an FTS5 delete trigger.
#    https://www.sqlite.org/fts5.html#external_content_tables
# 10 README blamed mixed content. Chrome's own words: "The Local Network Access permission prompt
#    is launching in Chrome 142."  https://developer.chrome.com/blog/local-network-access
# 11 vite 6.0.7 had 2 npm audit findings (1 critical). 6.4.6 has 0.
#
# RULES: set -u only. No in-place stream editor, no discarded stderr.
# Implements rules 3 6 7 9 15 20 21 28 29 30 37 39 40 43 46 48 53 55 56 57 58 of your list.
set -u

STAMP="$(date -u +%Y%m%d%H%M%S)"
BACKUP=".backups/${STAMP}"
RESULTS="${BACKUP}/results.tsv"
LOG="${BACKUP}/run.txt"
NOTE="notes/upgrade_labs_${STAMP}.txt"
API="http://127.0.0.1:8000"
VITE="6.4.6"
FILES=(.gitignore README.txt package.json package-lock.json backend/main.py src/App.jsx src/labs.js
  src/Buffers3D.jsx scripts/host_probe.py scripts/test_xnamespace_logic.mjs tests/xnamespace.spec.ts)

log_result() { # name PASS|FAIL|SKIP detail
  printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$RESULTS"
  printf '[%s] %s %s: %s\n' "$2" "$(date -u +%FT%TZ)" "$1" "$3" >&2
}

gate() { # name command...
  local name="$1"; shift
  printf '\n--- %s\n' "$name"
  "$@"; local rc=$?
  if [ "$rc" -eq 0 ]; then log_result "$name" PASS "exit 0"; else log_result "$name" FAIL "exit $rc: $*"; fi
  return "$rc"
}

put() { # path, content on stdin; verified by reading back
  mkdir -p "$(dirname "$1")"
  python3 -c '
import pathlib, sys
data, path = sys.stdin.buffer.read(), pathlib.Path(sys.argv[1])
path.write_bytes(data)
if not data or path.read_bytes() != data: raise SystemExit("write mismatch: " + sys.argv[1])
print("wrote", path, len(data), "bytes")' "$1"
}

backup() {
  local f
  for f in "${FILES[@]}"; do
    [ -e "$f" ] || continue
    mkdir -p "${BACKUP}/$(dirname "$f")" && cp -p "$f" "${BACKUP}/${f}" && cmp "$f" "${BACKUP}/${f}" || return 2
  done
}

restore() {
  local f
  for f in "${FILES[@]}"; do
    if [ -e "${BACKUP}/${f}" ]; then cp -p "${BACKUP}/${f}" "$f" && cmp "$f" "${BACKUP}/${f}"; else rm -f "$f"; fi
  done
  log_result restore PASS "files restored from ${BACKUP}; nothing was committed"
}

preflight() {
  local t missing=0
  for t in git python3 node npm curl; do
    command -v "$t" >/dev/null || { printf 'missing: %s (sudo dnf install %s)\n' "$t" "$t"; missing=2; }
  done
  [ "$missing" -eq 0 ] || return 2
  [ "$(git branch --show-current)" = main ] || { echo "switch to main first"; return 2; }
  git diff --cached --quiet || { echo "you have staged changes; commit or unstage them first"; return 2; }
  git fetch origin main || return 2
  git merge-base --is-ancestor origin/main HEAD || { echo "origin/main is ahead; run: git pull --ff-only"; return 2; }
  git push --dry-run origin main || { echo "cannot push; run: gh auth login && gh auth setup-git"; return 2; }
  local dirty; dirty="$(git diff --name-only HEAD)"
  if [ -n "$dirty" ]; then printf 'uncommitted edits. Files this script changes get their own commit; the rest stay as they are:\n%s\n' "$dirty"; fi
  python3 - <<'PY'
import hashlib, pathlib
base = "3faba8c649d945b1881d151100198c159c515e073c072b21d58710e9faee476f"
new = "211f0a648e5008b842b763ac681b84572afd59a8d6f0468a7b8aeb3f6ad6d354"
got = hashlib.sha256(pathlib.Path("src/App.jsx").read_bytes()).hexdigest()
if got not in (base, new):
    raise SystemExit("src/App.jsx is newer than this script expects (" + got[:12] + "). Nothing changed.")
print("src/App.jsx is", "already upgraded" if got == new else "the expected base")
PY
}

write_files() {
  put README.txt <<'FILE_1' || return 2
XLIBRE 25.3 GUIDED EXPLAINER

Try XLibre 25.3's four new graphics features in a browser before you try
them on your desktop. XLibre 25.3.0 is a beta.

Live site:  https://swipswaps.github.io/xlibre-25-3-explainer/


QUICK START

  python3 scripts/host_probe.py
  docker compose up -d --build
  xdg-open http://127.0.0.1:8080/

Port 8080 taken?  FRONTEND_PORT=8081 docker compose up -d --build
The upgrade script reuses whichever port your frontend already has.


THE SIX STEPS

Each step lists tasks. They tick themselves off when you do them.

1. Explicit Sync
   Remove the fence and watch an unfinished frame reach the screen. Then
   switch to PresentPixmapSynced at the same GPU load.
2. Xsixel
   Encodes real SIXEL bytes. Download the file and view it in a SIXEL
   terminal:   xterm -ti vt340     then     cat xsixel-window.six
3. Xnamespace
   Shows what one client may do to another, and generates a test you can
   run on an off-screen XLibre Xvfb.
4. Xmodesetting
   Builds a launch command from what your card supports. Run it from a text
   console, never inside your desktop.
5. Backend
   Connects SQLite storage and your host probe.
6. Record and search
   Notes go to SQLite. Without a backend they stay in the browser and are
   sent when it next connects.


WHAT IS REAL AND WHAT IS A MODEL

Real:   the SIXEL and RGB24 bytes, the ns.conf file, the host probe, SQLite.
Model:  sync timing, link speed, the Xmodesetting plan.
Tested: the Xnamespace answers match Xvfb built from the 25.3.0 tag. The
        frame pacing matches traces recorded from upstream pacing.c.

Facts that surprise people
  root is not fully unrestricted. Events from other namespaces are dropped
  and its clipboard is separate.
  Xmodesetting 25.3.0 cannot offer explicit sync. Use Xorg with the
  modesetting or amdgpu driver for that.


TROUBLESHOOTING

Site says "not connected" on GitHub Pages
  Firefox and Chrome ask before a site may reach your computer. Press
  Connect, then Allow. If you chose Block, change it first:
    Firefox  Settings, Privacy & Security, Permissions,
             Device apps and services
    Chrome   the icon left of the address, Site settings
  Or use your local copy, which never needs to ask. Its address:
    docker compose port frontend 80

Site says "not connected" on your local copy
  It retries by itself. Check:  docker compose ps

Xmodesetting step says "No card detected"
  Run  python3 scripts/host_probe.py  on the host, then press Connect now.
  "Permission denied" means your user cannot open /dev/dri.

"port is already allocated"
  See which program has it:   ss -ltnp 'sport = :8080'

"vite: command not found"
  Run  npm ci  first.

Pages returns 404
  gh api repos/OWNER/REPO/pages --jq .build_type       must say: workflow
  gh run list -R OWNER/REPO --limit 3                  must say: success

Undo the last upgrade
  Restore the files from .backups/ (newest folder), or run  git revert HEAD


CHECKS

  node scripts/test_xnamespace_logic.mjs     lab engines
  npm run build                              production bundle
  LOCAL_URL=http://127.0.0.1:8080/ npx playwright test


OTHER SCRIPTS

  scripts/explainer_deps.sh   check, install or verify this project's tools
  scripts/xlibre_deps.sh      install or remove XLibre on Fedora. This
                              replaces your X server. Read it first.


PRIVACY

data/host_probe.json describes your hardware. It is ignored by git and is
served only on 127.0.0.1.


SOURCES

  https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes
  https://github.com/X11Libre/xserver/tree/xlibre-xserver-25.3.0
  https://developer.chrome.com/blog/local-network-access
  https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
  https://www.sqlite.org/fts5.html
FILE_1
  put src/labs.js <<'FILE_2' || return 2
// Pure lab engines: no React, no DOM, so node can test exactly what the page runs.
// Every rule below was read from tag xlibre-xserver-25.3.0 (commit b8d1e1174d00).
export const TAG = 'https://github.com/X11Libre/xserver/blob/xlibre-xserver-25.3.0/';
export const VBLANK = 1000 / 60;

// ---------------------------------------------------------------- Explicit Sync
// Ref: Xext/present/present_execute.c, present_execute_wait():
//   "Defer execution of explicitly synchronized presents until the acquire point has signalled."
// Ref: Xext/present/present_scmd.c, present_flip_idle():
//   "Synced presents get their release point signalled, not IdleNotify"
// honorRelease=false models a buggy client that recycles a buffer before its release point.
export function simulateSync({ mode, gpuMs, buffers, honorRelease = true, count = 10 }) {
  const waits = mode !== 'unfenced';
  const retired = Array(buffers).fill(0);
  const load = [1, 1.15, 0.9, 1.7, 1];
  const frames = [];
  let gpuFree = 0;
  let lastVblank = 0;
  for (let n = 0; n < count; n += 1) {
    const buffer = n % buffers;
    const start = Math.max(gpuFree, honorRelease ? retired[buffer] : 0);
    const end = start + gpuMs * load[n % load.length];
    const request = start + 0.5; // the CPU submits, then presents without waiting for the GPU
    const ready = waits ? Math.max(request, end) : request;
    const vblank = Math.max(Math.ceil(ready / VBLANK), lastVblank + 1);
    const flip = vblank * VBLANK;
    frames.push({
      n, buffer, start, end, request, flip, release: null,
      deferred: waits && Math.ceil(request / VBLANK) < vblank,
      incomplete: flip < end,
      overwrite: start < retired[buffer]
    });
    if (n > 0) {
      frames[n - 1].release = flip; // the flip that replaces a buffer retires it
      retired[frames[n - 1].buffer] = flip;
    }
    gpuFree = end;
    lastVblank = vblank;
  }
  const total = (key) => frames.filter((f) => f[key]).length;
  return { frames, incomplete: total('incomplete'), overwrite: total('overwrite'), deferred: total('deferred') };
}

// Ref: Xext/present/present_request.c, the BadValue checks of PresentPixmapSynced.
export function validateSynced({ acquire, release, sameSyncobj }) {
  if (acquire === 0 || release === 0) return 'BadValue: timeline points must be non-zero';
  if (sameSyncobj && acquire >= release) return 'BadValue: on one syncobj, acquire must be lower than release';
  return 'Success';
}

// ----------------------------------------------------------------------- Xsixel
export const CELL = { w: 8, h: 16 };
export const FB = { w: 320, h: 192 };

export function drawDesktop(tick) {
  const px = new Uint8Array(FB.w * FB.h * 3);
  const rect = (x, y, w, h, color) => {
    for (let j = Math.max(0, y); j < Math.min(FB.h, y + h); j += 1) {
      for (let i = Math.max(0, x); i < Math.min(FB.w, x + w); i += 1) px.set(color(i, j), (j * FB.w + i) * 3);
    }
  };
  const flat = (r, g, b) => () => [r, g, b];
  rect(0, 0, FB.w, FB.h, (i, j) => [20 + (i >> 2), 40 + (j >> 1), 110]);
  rect(0, 0, FB.w, 14, flat(35, 35, 45));
  rect(20, 28, 150, 100, flat(12, 14, 18));
  rect(20, 28, 150, 12, flat(70, 110, 170));
  for (let l = 0; l < 6; l += 1) rect(26, 46 + l * 12, 40 + ((l * 37) % 90), 5, flat(120, 220, 140));
  rect(26, 116, 7, 9, tick % 2 ? flat(230, 230, 230) : flat(12, 14, 18));
  const x = 180 + (tick % 5) * 8;
  rect(x, 60, 90, 80, (i, j) => [(i * 5) & 255, (j * 7) & 255, 160]);
  rect(x, 60, 90, 12, flat(170, 90, 70));
  return px;
}

export const DAMAGE = {
  caret: { label: 'Caret blink', box: { x1: 26, y1: 116, x2: 33, y2: 125 } },
  window: { label: 'Window drag', box: { x1: 180, y1: 60, x2: 302, y2: 140 } },
  full: { label: 'Full repaint', box: { x1: 0, y1: 0, x2: FB.w, y2: FB.h } }
};

// Port of encodeDamage() in hw/xsixel/present.c. The upstream comment explains the loop:
//   "Include whole sixel bands so padding cannot overwrite undamaged pixels."
export function alignDamage(box) {
  const x1 = box.x1 - (box.x1 % CELL.w);
  const y1 = box.y1 - (box.y1 % CELL.h);
  const x2 = Math.min(FB.w, Math.ceil(box.x2 / CELL.w) * CELL.w);
  let y2 = Math.ceil(box.y2 / CELL.h) * CELL.h;
  while ((y2 - y1) % 6 && y2 < FB.h) y2 += CELL.h;
  if (y2 + CELL.h <= FB.h) return { x1, y1, x2, y2, patch: true };
  return { x1: 0, y1: 0, x2: FB.w, y2: FB.h, patch: false };
}

export function cropRgb(px, b) {
  const w = b.x2 - b.x1;
  const out = new Uint8Array(w * (b.y2 - b.y1) * 3);
  for (let y = b.y1; y < b.y2; y += 1) {
    out.set(px.subarray((y * FB.w + b.x1) * 3, (y * FB.w + b.x2) * 3), (y - b.y1) * w * 3);
  }
  return out;
}

const cube = (v) => Math.round(v / 51);
const run = (ch, n) => (n > 3 ? `!${n}${ch}` : ch.repeat(n));

// Real SIXEL encoder with a fixed 6x6x6 palette: the string is what a terminal consumes.
export function encodeSixel(rgb, w, h) {
  const index = new Uint8Array(w * h);
  const used = new Set();
  for (let i = 0; i < index.length; i += 1) {
    index[i] = cube(rgb[i * 3]) * 36 + cube(rgb[i * 3 + 1]) * 6 + cube(rgb[i * 3 + 2]);
    used.add(index[i]);
  }
  let out = `\x1bP0;1;0q"1;1;${w};${h}`;
  for (const c of used) out += `#${c};2;${Math.floor(c / 36) * 20};${(Math.floor(c / 6) % 6) * 20};${(c % 6) * 20}`;
  for (let y = 0; y < h; y += 6) {
    const bands = new Map();
    for (let dy = 0; dy < 6 && y + dy < h; dy += 1) {
      for (let x = 0; x < w; x += 1) {
        const c = index[(y + dy) * w + x];
        if (!bands.has(c)) bands.set(c, new Uint8Array(w));
        bands.get(c)[x] |= 1 << dy;
      }
    }
    out += [...bands].map(([c, bits]) => {
      let line = `#${c}`;
      for (let x = 0; x < w;) {
        let n = 1;
        while (x + n < w && bits[x + n] === bits[x]) n += 1;
        if (x + n < w || bits[x]) line += run(String.fromCharCode(63 + bits[x]), n);
        x += n;
      }
      return line;
    }).join('$');
    out += '-';
  }
  return `${out}\x1b\\`;
}

export function decodeSixel(text) {
  const [, w, h] = text.match(/"1;1;(\d+);(\d+)/).map(Number);
  const rgb = new Uint8Array(w * h * 3);
  const palette = {};
  let color = [0, 0, 0];
  let x = 0;
  let y = 0;
  const body = text.slice(text.indexOf('"') + `"1;1;${w};${h}`.length, -2);
  for (const m of body.matchAll(/#(\d+)(?:;2;(\d+);(\d+);(\d+))?|(?:!(\d+))?([?-~])|\$|-/g)) {
    if (m[1] !== undefined) {
      if (m[2] !== undefined) palette[m[1]] = [m[2], m[3], m[4]].map((v) => Math.round(v * 2.55));
      color = palette[m[1]];
    } else if (m[6]) {
      const bits = m[6].charCodeAt(0) - 63;
      for (let n = Number(m[5] || 1); n > 0; n -= 1, x += 1) {
        for (let dy = 0; dy < 6; dy += 1) if (bits & (1 << dy)) rgb.set(color, ((y + dy) * w + x) * 3);
      }
    } else {
      x = 0;
      if (m[0] === '-') y += 6;
    }
  }
  return { rgb, w, h };
}

// SIXEL+ RGB24 rectangle. Ref: hw/xsixel/SIXEL-PLUS.md, section "RGB24 rectangles":
//   "Compress the raw bytes as one zlib stream, including its wrapper and Adler-32 checksum."
export async function encodeRgb24(rgb, b) {
  const stream = new Blob([rgb]).stream().pipeThrough(new CompressionStream('deflate'));
  const zip = new Uint8Array(await new Response(stream).arrayBuffer());
  let bin = '';
  for (const v of zip) bin += String.fromCharCode(v);
  return `\x1bP=1;${b.x1};${b.y1};${b.x2 - b.x1};${b.y2 - b.y1};${zip.length}r${btoa(bin).replace(/=+$/, '')}\x1b\\`;
}

// Line-for-line port of hw/xsixel/pacing.c: 34 ms fast, 67 ms slow, two frames in flight.
export function simulatePacing(ackMs, count = 120) {
  const p = { last: 0, interval: 0, recovery: 0, inflight: [] };
  const trace = [];
  let acks = [];
  for (let now = 1000; trace.length < count && now < 200000; now += 1) {
    for (const a of acks.filter((k) => k.at <= now)) {
      const i = p.inflight.findIndex((f) => f.id === a.id);
      if (i >= 0) p.inflight.splice(0, i + 1);
    }
    acks = acks.filter((k) => k.at > now);
    const elapsed = now - p.last;
    if (elapsed < p.interval) continue;
    if (p.inflight.length === 2) {
      p.interval = 67;
      p.recovery = 0;
      if (now - p.inflight[0].started < 3000) continue;
      p.inflight.shift();
      if (elapsed < p.interval) continue;
    }
    p.last = now;
    p.interval = p.interval || 34;
    if (p.interval > 34) {
      p.recovery += 1;
      if (p.recovery === 8) {
        p.interval = Math.max(34, p.interval - 4);
        p.recovery = 0;
      }
    }
    const id = trace.length + 1;
    p.inflight.push({ id, started: now });
    acks.push({ id, at: now + ackMs });
    trace.push({ at: now, interval: p.interval });
  }
  return { trace, fps: ((trace.length - 1) * 1000) / (trace[trace.length - 1].at - trace[0].at) };
}

// ------------------------------------------------------------------- Xnamespace
// superPower and the allow flags belong to a NAMESPACE, not to a client
// (struct Xnamespace in Xext/namespace/namespace.h).
export const NS_DEFAULT = {
  root: { superpower: true, shape: true, xinput: true, builtin: true },
  work: { superpower: false, shape: true, xinput: false },
  ssh: { superpower: false, shape: false, xinput: false }
};

export const NS_OPS = {
  resource: 'Read its window (GetImage)',
  send: 'Send it an event (SendEvent)',
  receive: 'Watch its window for events',
  clipboard: 'Paste from its CLIPBOARD'
};

export function checkNamespace(op, from, to, table = NS_DEFAULT) {
  const power = table[from].superpower;
  const same = from === to;
  if (op === 'receive' && !same && power) {
    return { allowed: false, result: 'Dropped', hook: 'hook-receive.c',
      why: 'hookReceive() only tests for the same namespace. superPower is not exempt, so the event is silently dropped.' };
  }
  if (op === 'clipboard') {
    const name = (ns) => (table[ns].superpower ? 'CLIPBOARD' : `<${ns}>CLIPBOARD`);
    const allowed = name(from) === name(to);
    return { allowed, result: `${name(from)} vs ${name(to)}`, hook: 'hook-selection.c',
      why: allowed ? 'Both names resolve to the same selection.'
        : 'The server renames selections per namespace, so these are two different clipboards. This applies to root too.' };
  }
  const hook = op === 'send' ? 'hook-send.c' : 'hook-resource.c';
  if (power) return { allowed: true, result: 'Success', hook, why: `Namespace "${from}" has superPower.` };
  if (same) return { allowed: true, result: 'Success', hook, why: 'Both clients are in the same namespace.' };
  return { allowed: false, result: op === 'send' ? 'BadWindow' : 'BadAccess', hook,
    why: 'Different namespaces, and the caller has no superPower.' };
}

// Ref: Xext/namespace/hook-ext-access.c
export function checkExtension(ext, ns, table = NS_DEFAULT) {
  if (table[ns].superpower) return true;
  if (ext === 'SHAPE') return table[ns].shape;
  if (ext === 'XInputExtension') return table[ns].xinput;
  return !['X-NAMESPACE', 'RECORD', 'XTEST'].includes(ext);
}

// Grammar from parseLine() in Xext/namespace/config.c.
export function namespaceConfig(table, cookies) {
  const auth = (ns) => `auth MIT-MAGIC-COOKIE-1 ${cookies[ns]}`;
  const lines = ['# auth lines before the first namespace belong to root', auth('root')];
  for (const [ns, f] of Object.entries(table)) {
    if (f.builtin) continue;
    lines.push('', `namespace ${ns} root`, `  ${auth(ns)}`);
    if (f.shape) lines.push('  allow shape');
    if (f.xinput) lines.push('  allow xinput');
    if (f.superpower) lines.push('  superpower');
  }
  return `${lines.join('\n')}\n`;
}

export function namespaceCommands(table, cookies) {
  const names = Object.keys(table);
  return [
    'umask 077; mkdir -p ~/xns && cd ~/xns',
    "cat > ns.conf <<'NS'", namespaceConfig(table, cookies).trimEnd(), 'NS',
    ...names.map((n) => `touch ${n}.xauth; xauth -f ${n}.xauth add :77 . ${cookies[n]}`),
    '# Needs an XLibre 25.3 Xvfb. It is off-screen, so your desktop is not touched.',
    'Xvfb :77 -screen 0 800x600x24 -nolisten tcp -namespace ns.conf & sleep 2',
    ...names.map((n) => `printf '%s: ' ${n}; XAUTHORITY=$PWD/${n}.xauth xdpyinfo -display :77 | grep -c -E 'X-NAMESPACE|XTEST|RECORD'`),
    'kill %1'
  ].join('\n');
}

// ----------------------------------------------------------------- Xmodesetting
// Ref: hw/kdrive/modesetting/{modesetting.c,msinit.c,Xmodesetting.man}
export function planXmodesetting({ node, dumb, glamor, rotation, shadow }) {
  const mapped = rotation !== 0 || !glamor;
  const args = [':1'];
  if (node) args.push('-dev', node);
  if (!glamor) args.push('-dumb');
  if (rotation) args.push('-notile');
  if (!shadow) args.push('-noshadow');
  if (rotation) args.push('-screen', `0x0@${rotation}`);
  const facts = [
    [dumb !== false, dumb === false
      ? 'DRM_CAP_DUMB_BUFFER is missing: auto-detection skips this card.'
      : dumb ? 'DRM_CAP_DUMB_BUFFER is present: auto-detection accepts this card.' : 'Dumb-buffer support unknown until the host probe runs.'],
    [true, mapped ? 'Front buffer: CPU-mapped.' : 'Front buffer: tiled if the driver allows it, otherwise CPU-mapped.'],
    [true, rotation ? 'ShadowFB is forced on, because rotation needs it.'
      : mapped ? `ShadowFB: ${shadow ? 'on' : 'off'}.` : 'ShadowFB is forced off while the front buffer is tiled.'],
    [false, 'Explicit sync: not available here. hw/kdrive never registers the fenced flush that Present 1.4 requires; use Xorg with the modesetting or amdgpu driver.']
  ];
  return { command: `xinit -- /usr/bin/Xmodesetting ${args.join(' ')}`, facts };
}

// Same three tests, in the same order, as glamor_egl_syncobj_supported() in glamor/glamor_egl.c.
export function explicitSyncSupport(card) {
  if (!card || !card.opened) return { ok: null, text: 'Run the host probe to find out.' };
  if (!card.timeline) return { ok: false, text: 'disabled (no timeline syncobjs)' };
  if (!card.eventfd) return { ok: false, text: 'disabled (no syncobj eventfd)' };
  return { ok: true, text: 'kernel side ready (timeline syncobjs and eventfd)' };
}
FILE_2
  put src/Buffers3D.jsx <<'FILE_3' || return 2
import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';

// Loaded lazily, so three.js costs nothing until the Explicit Sync lab opens.
// Ref: https://threejs.org/docs/#api/en/renderers/WebGLRenderer
const COLORS = [0x38bdf8, 0xa78bfa, 0xf472b6];

export default function Buffers3D({ frames, buffers, time }) {
  const mount = useRef(null);
  const view = useRef(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch (e) {
      setError(e.message);
      return undefined;
    }
    renderer.setSize(320, 150);
    mount.current.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 320 / 150, 0.1, 50);
    camera.position.set(0, 1, 4.6);
    camera.lookAt(0, 0, 0);
    scene.add(new THREE.AmbientLight(0xffffff, 1.4));
    const light = new THREE.DirectionalLight(0xffffff, 2);
    light.position.set(2, 4, 5);
    scene.add(light);
    const geometry = new THREE.BoxGeometry(1.3, 0.85, 0.12);
    const meshes = COLORS.map((color) => new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color })));
    meshes.forEach((m) => scene.add(m));
    view.current = { renderer, scene, camera, meshes };
    return () => {
      geometry.dispose();
      meshes.forEach((m) => m.material.dispose());
      renderer.dispose();
      renderer.domElement.remove();
      view.current = null;
    };
  }, []);

  useEffect(() => {
    if (!view.current) return;
    const { renderer, scene, camera, meshes } = view.current;
    meshes.forEach((mesh, b) => {
      mesh.visible = b < buffers;
      const f = frames.filter((x) => x.buffer === b && x.start <= time).pop();
      const scanout = f && time >= f.flip && (f.release === null || time < f.release);
      const x = !f || (f.release !== null && time >= f.release) ? -2.4 : scanout ? 2.4 : time < f.end ? -0.8 : 0.8;
      mesh.position.set(x, (b - 1) * 0.35, -b * 0.4);
      mesh.material.emissive.setHex(f && ((scanout && f.incomplete) || f.overwrite) ? 0xb91c1c : 0);
    });
    renderer.render(scene, camera);
  }, [frames, buffers, time]);

  if (error) return <p className="dim">WebGL unavailable ({error}). The timeline shows the same data.</p>;
  return (
    <figure>
      <div ref={mount} role="img" aria-label="Buffers moving from free to rendering, queued and on screen" />
      <figcaption style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', width: 320, maxWidth: '100%', textAlign: 'center' }}>
        {['free', 'rendering', 'queued', 'on screen'].map((s) => <span key={s}>{s}</span>)}
      </figcaption>
    </figure>
  );
}
FILE_3
  put src/App.jsx <<'FILE_4' || return 2
import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import * as L from './labs.js';

const Buffers3D = lazy(() => import('./Buffers3D.jsx'));
const API = 'http://127.0.0.1:8000';
const NOTES_KEY = 'xlibre_25_3_checkpoints_v1';
const TOUR_KEY = 'xlibre_25_3_tour_v2';
const WIKI = 'https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes';

// A step is complete when its tasks are done, not when a button says so.
const STEPS = [
  { id: 'sync', title: 'Explicit Sync', goal: 'A GPU can still be drawing when the screen needs the frame. Break it, then fix it.',
    tasks: { bad: 'Choose "No fence" and get an incomplete frame on screen', good: 'Switch to "Explicit" at the same GPU load: zero incomplete frames' } },
  { id: 'sixel', title: 'Xsixel', goal: 'Encode real SIXEL bytes from a framebuffer, then view them in your own terminal.',
    tasks: { patch: 'Encode a partial update (caret or window)', take: 'Copy or download the bytes for your terminal' } },
  { id: 'ns', title: 'Xnamespace', goal: 'Try real cross-namespace operations. The answers match a running 25.3.0 server.',
    tasks: { deny: 'Find an operation that is refused', root: 'Find one that is refused even for root', conf: 'Copy the working ns.conf test' } },
  { id: 'kms', title: 'Xmodesetting', goal: 'Build a launch command from what your graphics card really supports.',
    tasks: { rotate: 'Rotate the screen and see what changes', cmd: 'Copy the launch command' } },
  { id: 'backend', title: 'Backend', goal: 'Connect the local Docker backend and your host probe.',
    tasks: { online: 'Backend answers', probe: 'Host probe loaded' } },
  { id: 'notes', title: 'Record and search', goal: 'Save what you found, then find it again.',
    tasks: { save: 'Save a note', search: 'Search for it' } }
];

const SOURCES = [
  ['25.3 changes', WIKI, 'We released 25.3.0 on 2026-12-21 as the first beta of the 25.3 series.'],
  ['Explicit sync source', `${L.TAG}Xext/present/present_execute.c`, 'Defer execution of explicitly synchronized presents until the acquire point has signalled.'],
  ['Xsixel README', `${L.TAG}hw/xsixel/README.md`, 'Xsixel runs an X11 display inside a SIXEL terminal.'],
  ['Xnamespace', `${L.TAG}doc/Xnamespace.md`, 'This extension separates clients into several namespaces'],
  ['Xmodesetting manual', `${L.TAG}hw/kdrive/modesetting/Xmodesetting.man`, 'is a generic X server for KMS devices.'],
  ['HDR status', WIKI, "While this doesn't give you HDR output just yet, it provides one of the building blocks needed for it."]
];

const load = (key, fallback) => {
  try { return JSON.parse(window.localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
};
const store = (key, value) => {
  try { window.localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window: keep in memory */ }
};
const api = async (path, { timeout = 8000, cancel, ...options } = {}) => {
  const limit = AbortSignal.timeout(timeout);
  let res;
  try { res = await fetch(API + path, { ...options, signal: cancel ? AbortSignal.any([limit, cancel]) : limit }); } catch {
    throw new Error(`${path}: ${limit.aborted ? `no answer in ${timeout / 1000} s` : 'not running, or blocked by the browser'}`);
  }
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
};
const postNote = (note) => api('/api/checkpoints', { timeout: 15000, method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ note }) });
// Firefox and Chrome hold a request to 127.0.0.1 until you answer a permission prompt, so the
// request must outlive the prompt. A page that itself comes from 127.0.0.1 is never asked.
// Ref: https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
// Ref: https://developer.chrome.com/blog/local-network-access
const LOCAL = /^(127\.0\.0\.1|localhost)$/.test(window.location.hostname);
const permission = async () => {
  if (LOCAL) return { state: 'granted' };
  for (const name of ['loopback-network', 'local-network-access']) {
    try { return await navigator.permissions.query({ name }); } catch { /* name unknown to this browser */ }
  }
  return { state: 'granted' }; // no such permission here, so nothing to wait for
};
const STATUS = {
  checking: 'checking',
  asking: 'waiting for your browser. If it asks to reach your device, choose Allow',
  blocked: 'blocked by your browser. Allow this site to reach your device, then press Connect',
  offline: 'not connected, notes stay in this browser',
  online: 'connected'
};
// The previous version saved offline notes with a millisecond timestamp as id; treat those as unsent too.
const release = (x) => {
  const m = /^1(\d\d)(\d\d)(\d{3})$/.exec(x.release);
  return x.vendor === 'XLibre' && m ? m.slice(1).map(Number).join('.') : x.release;
};
const unsent = (n) => n.pending || n.id > 1e12;

function Copy({ text, label = 'Copy', onDone }) {
  const [state, setState] = useState(label);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setState('Copied'); onDone?.(); } catch { setState('Copy failed: select the text instead'); }
    setTimeout(() => setState(label), 2000);
  };
  return <button type="button" onClick={copy}>{state}</button>;
}

function Choice({ label, value, onChange, options }) {
  return (
    <label>{label}
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        {Object.entries(options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
    </label>
  );
}

function Timeline({ sim, buffers, time }) {
  const ref = useRef(null);
  useEffect(() => {
    const end = sim.frames[sim.frames.length - 1].flip + L.VBLANK;
    const x = d3.scaleLinear([0, end], [70, 900]);
    const y = (b) => 10 + b * 44;
    const svg = d3.select(ref.current).attr('viewBox', `0 0 910 ${buffers * 44 + 40}`);
    svg.selectAll('*').remove();
    svg.append('g').selectAll('line').data(d3.range(0, end, L.VBLANK)).join('line')
      .attr('x1', x).attr('x2', x).attr('y1', 4).attr('y2', buffers * 44 + 6).attr('stroke', '#334155');
    svg.append('g').selectAll('text').data(d3.range(buffers)).join('text')
      .attr('x', 0).attr('y', (b) => y(b) + 20).text((b) => `Buffer ${b + 1}`);
    const g = svg.append('g').selectAll('g').data(sim.frames).join('g');
    const bar = (from, to, dy, h, fill) => g.append('rect').attr('x', (f) => x(from(f)))
      .attr('width', (f) => Math.max(0, x(to(f)) - x(from(f)))).attr('y', (f) => y(f.buffer) + dy).attr('height', h).attr('fill', fill);
    bar((f) => f.start, (f) => f.end, 0, 14, (f) => (f.overwrite ? '#f87171' : '#38bdf8'));
    bar((f) => f.flip, (f) => f.release ?? end, 16, 14, (f) => (f.incomplete ? '#f87171' : '#4ade80'));
    svg.append('g').attr('transform', `translate(0,${buffers * 44 + 10})`).call(d3.axisBottom(x).ticks(8).tickFormat((d) => `${d} ms`));
    svg.append('line').attr('x1', x(time)).attr('x2', x(time)).attr('y1', 0).attr('y2', buffers * 44 + 8).attr('stroke', '#fbbf24').attr('stroke-width', 2);
  }, [sim, buffers, time]);
  return <svg ref={ref} role="img" aria-label="Render and scanout timeline" />;
}

function SyncLab({ done, record, card }) {
  const [mode, setMode] = useState('fenced');
  const [gpuMs, setGpuMs] = useState(22);
  const [buffers, setBuffers] = useState(3);
  const [honorRelease, setHonor] = useState(true);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [points, setPoints] = useState({ acquire: 1, release: 2, sameSyncobj: true });
  const sim = useMemo(() => L.simulateSync({ mode, gpuMs, buffers, honorRelease }), [mode, gpuMs, buffers, honorRelease]);
  const end = Math.round(sim.frames[sim.frames.length - 1].flip + L.VBLANK);
  const brokenAt = useRef(null);
  useEffect(() => {
    if (mode === 'unfenced' && sim.incomplete) { brokenAt.current = gpuMs; done('bad'); }
    if (mode === 'explicit' && !sim.incomplete && brokenAt.current === gpuMs) done('good');
  }, [mode, sim, gpuMs, done]);
  useEffect(() => {
    if (!playing) return undefined;
    const id = setInterval(() => setTime((t) => (t >= end ? 0 : t + 2)), 40);
    return () => clearInterval(id);
  }, [playing, end]);
  const support = L.explicitSyncSupport(card);
  const verdict = L.validateSynced(points);
  const ok = !sim.incomplete && !sim.overwrite;
  return (
    <>
      <div className="row">
        <Choice label="Synchronization" value={mode} onChange={setMode} options={{ unfenced: 'No fence (nothing waits)', fenced: 'Implicit (the driver attaches a fence)', explicit: 'Explicit (PresentPixmapSynced)' }} />
        <label>GPU time per frame: {gpuMs} ms<input type="range" min="4" max="40" value={gpuMs} onChange={(e) => setGpuMs(Number(e.target.value))} /></label>
        <Choice label="Buffers" value={String(buffers)} onChange={(v) => setBuffers(Number(v))} options={{ 2: '2', 3: '3' }} />
        <label className="check"><input type="checkbox" checked={honorRelease} onChange={(e) => setHonor(e.target.checked)} />Client waits for the release point</label>
      </div>
      <Timeline sim={sim} buffers={buffers} time={time} />
      <p className="dim">Blue: GPU rendering. Green: on screen. Red: a frame shown before it was finished, or drawn over while in use.</p>
      <div className="row">
        <Suspense fallback={<p className="dim">Loading 3D view</p>}><Buffers3D frames={sim.frames} buffers={buffers} time={time} /></Suspense>
        <label>Time: {time} ms<input type="range" min="0" max={end} value={Math.min(time, end)} onChange={(e) => setTime(Number(e.target.value))} /></label>
        <button type="button" onClick={() => setPlaying(!playing)}>{playing ? 'Pause' : 'Play'}</button>
      </div>
      <p className={ok ? 'ok' : 'bad'} data-testid="sync-verdict">
        {sim.incomplete} incomplete, {sim.overwrite} overwritten, {sim.deferred} held back until ready (of {sim.frames.length} frames).
      </p>
      <p>Implicit and explicit give the same picture when the driver attaches a fence. Explicit makes the dependency part of the request, so it does not rely on the driver doing that.</p>
      <details>
        <summary>Check a PresentPixmapSynced request</summary>
        <div className="row">
          {['acquire', 'release'].map((k) => (
            <label key={k}>{k} point<input type="number" min="0" value={points[k]} onChange={(e) => setPoints({ ...points, [k]: Number(e.target.value) })} /></label>
          ))}
          <label className="check"><input type="checkbox" checked={points.sameSyncobj} onChange={(e) => setPoints({ ...points, sameSyncobj: e.target.checked })} />Same syncobj</label>
        </div>
        <p className={verdict === 'Success' ? 'ok' : 'bad'}>{verdict}</p>
      </details>
      <p>Your card: <strong>{card ? support.text : 'not detected yet. Step 5, Backend, finds it.'}</strong></p>
      <button type="button" onClick={() => record(`Explicit Sync: mode=${mode} gpu=${gpuMs}ms buffers=${buffers} incomplete=${sim.incomplete} overwritten=${sim.overwrite}`)}>Save result</button>
    </>
  );
}

function paint(canvas, rgb, w, h, box) {
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(w, h);
  for (let i = 0; i < w * h; i += 1) img.data.set([rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2], 255], i * 4);
  ctx.putImageData(img, box ? box.x1 : 0, box ? box.y1 : 0);
}

function SixelLab({ done, record }) {
  const [kind, setKind] = useState('full');
  const [tick, setTick] = useState(0);
  const [plus, setPlus] = useState(false);
  const [blocking, setBlocking] = useState(false);
  const [mbps, setMbps] = useState(20);
  const [rtt, setRtt] = useState(45);
  const [plusText, setPlusText] = useState('');
  const server = useRef(null);
  const terminal = useRef(null);
  const frame = useMemo(() => {
    const px = L.drawDesktop(tick);
    const box = L.alignDamage(L.DAMAGE[kind].box);
    const rgb = L.cropRgb(px, box);
    return { px, box, rgb, sixel: L.encodeSixel(rgb, box.x2 - box.x1, box.y2 - box.y1) };
  }, [tick, kind]);
  useEffect(() => {
    let live = true;
    L.encodeRgb24(frame.rgb, frame.box).then((t) => live && setPlusText(t));
    paint(server.current, frame.px, L.FB.w, L.FB.h);
    const { x1, y1, x2, y2 } = frame.box;
    const ctx = server.current.getContext('2d');
    ctx.strokeStyle = '#fbbf24';
    ctx.strokeRect(x1 + 0.5, y1 + 0.5, x2 - x1 - 1, y2 - y1 - 1);
    const out = L.decodeSixel(frame.sixel);
    paint(terminal.current, plus ? frame.rgb : out.rgb, out.w, out.h, frame.box);
    if (frame.box.patch) done('patch');
    return () => { live = false; };
  }, [frame, plus, done]);
  const bytes = (plus ? plusText : frame.sixel).length;
  const send = (bytes * 8) / (mbps * 1000);
  const pace = useMemo(() => L.simulatePacing(Math.max(1, Math.round(send + rtt))), [send, rtt]);
  const cat = `cat xsixel-${kind}.six`;
  const download = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([`${frame.sixel}\n`]));
    a.download = `xsixel-${kind}.six`;
    a.click();
    URL.revokeObjectURL(a.href);
    done('take');
  };
  return (
    <>
      <div className="row">
        <Choice label="What changed on screen" value={kind} onChange={setKind} options={Object.fromEntries(Object.entries(L.DAMAGE).map(([k, v]) => [k, v.label]))} />
        <button type="button" onClick={() => setTick(tick + 1)}>Send next frame</button>
        <label className="check"><input type="checkbox" checked={plus} onChange={(e) => setPlus(e.target.checked)} />SIXEL+ (lossless RGB24)</label>
        <label className="check"><input type="checkbox" checked={!blocking} onChange={(e) => setBlocking(!e.target.checked)} />Nonblocking writes</label>
        <label>Link: {mbps} Mbit/s<input type="range" min="1" max="200" value={mbps} onChange={(e) => setMbps(Number(e.target.value))} /></label>
        <label>Round trip: {rtt} ms<input type="range" min="1" max="250" value={rtt} onChange={(e) => setRtt(Number(e.target.value))} /></label>
      </div>
      <div className="row">
        <figure><canvas ref={server} width={L.FB.w} height={L.FB.h} /><figcaption>Server framebuffer. Yellow: area sent</figcaption></figure>
        <figure><canvas ref={terminal} width={L.FB.w} height={L.FB.h} /><figcaption>Your terminal, decoded from the bytes</figcaption></figure>
      </div>
      <p data-testid="sixel-stats">
        {frame.box.patch ? 'Partial update' : 'Full frame'}: {frame.box.x2 - frame.box.x1}×{frame.box.y2 - frame.box.y1} px, <strong>{bytes.toLocaleString()} bytes</strong>, {send.toFixed(1)} ms to send.
        {plus ? ` With acknowledgments Xsixel settles at ${pace.fps.toFixed(1)} frames/s.` : ''}
      </p>
      <p className={blocking ? 'bad' : 'ok'}>{blocking ? `A blocking write would freeze keyboard and mouse for ${send.toFixed(1)} ms per frame.` : 'Input stays live while the terminal catches up. This is how Xsixel works.'}</p>
      <div className="row">
        <button type="button" onClick={download}>Download .six file</button>
        <Copy text={`printf '%b' '${frame.sixel.replaceAll('\x1b\\', '\\033\\\\').replaceAll('\x1b', '\\033')}\\n'`} label="Copy as a printf command" onDone={() => done('take')} />
        <button type="button" onClick={() => record(`Xsixel: ${kind} plus=${plus} bytes=${bytes} link=${mbps}Mbit/s rtt=${rtt}ms`)}>Save result</button>
      </div>
      <p className="dim">In a SIXEL terminal, for example <code>xterm -ti vt340</code>, run <code>{cat}</code>. The file is always plain SIXEL.</p>
    </>
  );
}

function NamespaceLab({ done, record }) {
  const [table, setTable] = useState(L.NS_DEFAULT);
  const [from, setFrom] = useState('work');
  const [to, setTo] = useState('ssh');
  const [cookies] = useState(() => Object.fromEntries(Object.keys(L.NS_DEFAULT).map((n) => [n,
    [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('')])));
  const names = Object.fromEntries(Object.keys(table).map((n) => [n, n]));
  const results = Object.keys(L.NS_OPS).map((op) => [op, L.checkNamespace(op, from, to, table)]);
  const denied = results.some(([, r]) => !r.allowed);
  useEffect(() => {
    if (denied) done('deny');
    if (denied && from === 'root') done('root');
  }, [denied, from, done]);
  const commands = L.namespaceCommands(table, cookies);
  const flag = (ns, key) => (
    <input type="checkbox" aria-label={`${ns} ${key}`} disabled={table[ns].builtin} checked={table[ns][key]}
      onChange={(e) => setTable({ ...table, [ns]: { ...table[ns], [key]: e.target.checked } })} />
  );
  return (
    <>
      <div className="row">
        <Choice label="A client in" value={from} onChange={setFrom} options={names} />
        <Choice label="acts on a client in" value={to} onChange={setTo} options={names} />
      </div>
      <table>
        <thead><tr><th>Operation</th><th>Server answer</th><th>Why</th></tr></thead>
        <tbody>{results.map(([op, r]) => (
          <tr key={op} data-testid={`ns-${op}`}>
            <td>{L.NS_OPS[op]}</td><td className={r.allowed ? 'ok' : 'bad'}>{r.result}</td>
            <td>{r.why} <a href={`${L.TAG}Xext/namespace/${r.hook}`} target="_blank" rel="noreferrer">{r.hook}</a></td>
          </tr>))}</tbody>
      </table>
      <table>
        <thead><tr><th>Namespace</th><th>superpower</th><th>shape</th><th>xinput</th><th>Extensions it can see</th></tr></thead>
        <tbody>{Object.keys(table).map((n) => (
          <tr key={n}><td>{n}</td><td>{flag(n, 'superpower')}</td><td>{flag(n, 'shape')}</td><td>{flag(n, 'xinput')}</td>
            <td>{['X-NAMESPACE', 'RECORD', 'XTEST', 'SHAPE', 'XInputExtension'].filter((e) => L.checkExtension(e, n, table)).join(', ') || 'none of the restricted ones'}</td></tr>))}</tbody>
      </table>
      <p>This isolates X11 clients from each other. It does not restrict files, network or processes, and its management protocol <a href={WIKI} target="_blank" rel="noreferrer">is still a draft</a>.</p>
      <details open><summary>Test it on a real server</summary><pre>{commands}</pre></details>
      <p className="dim">It prints how many restricted extensions each namespace sees: 3 for root, 0 for the others unless you grant superpower. The keys were made in your browser just now.</p>
      <div className="row">
        <Copy text={`${commands}\n`} label="Copy test" onDone={() => done('conf')} />
        <button type="button" onClick={() => record(`Xnamespace: ${from} to ${to}: ${results.map(([op, r]) => `${op}=${r.allowed ? 'yes' : 'no'}`).join(' ')}`)}>Save result</button>
      </div>
    </>
  );
}

function KmsLab({ done, record, cards }) {
  const [node, setNode] = useState('');
  const [glamor, setGlamor] = useState(true);
  const [shadow, setShadow] = useState(true);
  const [rotation, setRotation] = useState('0');
  const card = cards.find((c) => c.node === node) || cards[0];
  const plan = L.planXmodesetting({ node: card?.node, dumb: card?.dumb, glamor, shadow, rotation: Number(rotation) });
  return (
    <>
      {card ? (
        <p data-testid="kms-card">Detected: <strong>{card.driver}</strong> at {card.node}, {card.outputs.map((o) => `${o.name} ${o.mode}`).join(', ') || 'no connected display'}.{card.error ? ` Could not open it: ${card.error}.` : ''}</p>
      ) : <p className="warn">No card detected yet. Run the host probe in the Backend step to use your real hardware.</p>}
      <div className="row">
        {cards.length > 1 && <Choice label="Card" value={card.node} onChange={setNode} options={Object.fromEntries(cards.map((c) => [c.node, `${c.node} (${c.driver})`]))} />}
        <Choice label="Rotation" value={rotation} onChange={(v) => { setRotation(v); if (v !== '0') done('rotate'); }} options={{ 0: 'None', 90: '90°', 180: '180°', 270: '270°' }} />
        <label className="check"><input type="checkbox" checked={glamor} onChange={(e) => setGlamor(e.target.checked)} />GLAMOR acceleration</label>
        <label className="check"><input type="checkbox" checked={shadow} onChange={(e) => setShadow(e.target.checked)} />ShadowFB</label>
      </div>
      <ul>{plan.facts.map(([ok, text]) => <li key={text} className={ok ? '' : 'warn'}>{text}</li>)}</ul>
      <pre data-testid="kms-command">{plan.command}</pre>
      <p className="warn">Run this from a text console (Ctrl+Alt+F3), not inside your desktop. It takes over the display.</p>
      <div className="row">
        <Copy text={plan.command} label="Copy command" onDone={() => done('cmd')} />
        <button type="button" onClick={() => record(`Xmodesetting: driver=${card?.driver || 'unknown'} ${plan.command}`)}>Save result</button>
      </div>
    </>
  );
}

function BackendStep({ backend, probe, connect }) {
  const commands = 'python3 scripts/host_probe.py\ndocker compose up -d --build\ncurl -fsS http://127.0.0.1:8000/api/health';
  return (
    <>
      <p>Run these in the repository folder:</p>
      <pre>{commands}</pre>
      <div className="row"><Copy text={commands} label="Copy commands" /><button type="button" onClick={connect}>Connect now</button></div>
      <p className={backend.online ? 'ok' : 'warn'}>{backend.online ? 'Connected.' : `Not connected${backend.error ? `: ${backend.error}` : ''}.`}</p>
      {!backend.online && !LOCAL && <p>Firefox and Chrome ask before a site may reach your own computer. Choose Allow. Your local copy never needs to ask; <code>docker compose port frontend 80</code> prints its address.</p>}
      {probe && <pre data-testid="probe">{JSON.stringify(probe, null, 2)}</pre>}
    </>
  );
}

function NotesStep({ notes, online, record, done, saving }) {
  const latest = useRef(null);
  latest.current = { notes, online };
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [found, setFound] = useState(null);
  const save = async (e) => { e.preventDefault(); if (text.trim()) { await record(text.trim()); setText(''); } };
  const search = async (e) => {
    e.preventDefault();
    const q = query.trim();
    if (!q) { setFound(null); return; }
    await saving.current; // a note being saved right now must be findable
    await new Promise((r) => { setTimeout(r); }); // let React apply it
    const now = latest.current;
    let result = { mode: 'this browser', items: now.notes.filter((n) => n.note.toLowerCase().includes(q.toLowerCase())) };
    if (now.online) try { result = await api(`/api/search?q=${encodeURIComponent(q)}`); } catch (err) { result.mode += ` (backend: ${err.message})`; }
    setFound(result);
    if (result.items.length) done('search');
  };
  return (
    <>
      <form onSubmit={save}><input aria-label="Note" maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} placeholder="What did you find?" /><button type="submit">Save note</button></form>
      <form onSubmit={search}><input aria-label="Search notes" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search notes" /><button type="submit">Search</button></form>
      <p className="dim" data-testid="notes-status">{found ? `${found.items.length} found, searched with ${found.mode}.` : `${notes.length} saved ${online ? 'in SQLite' : 'in this browser. They are sent to SQLite when the backend connects'}.`}</p>
      <ul className="notes">{(found ? found.items : notes).slice(0, 20).map((n) => <li key={n.id}>{n.note}<small>{n.created_at}{unsent(n) ? ', not sent yet' : ''}</small></li>)}</ul>
    </>
  );
}

export default function App() {
  const [tour, setTour] = useState(() => load(TOUR_KEY, { step: 0, done: {} }));
  const [notes, setNotes] = useState(() => load(NOTES_KEY, []));
  const [backend, setBackend] = useState({ online: false, phase: 'checking', tries: 0 });
  const [probe, setProbe] = useState(null);
  const [checks, setChecks] = useState(null);
  const busy = useRef(false);
  const asking = useRef(null);
  const turn = useRef(0);
  const saving = useRef(null);
  const step = STEPS[tour.step] || STEPS[0];
  useEffect(() => store(TOUR_KEY, tour), [tour]);
  useEffect(() => store(NOTES_KEY, notes), [notes]);

  const mark = useCallback((key) => setTour((t) => (t.done[key] ? t : { ...t, done: { ...t.done, [key]: true } })), []);
  const done = useCallback((task) => mark(`${step.id}.${task}`), [mark, step.id]);

  const connect = useCallback(async () => {
    if (asking.current) asking.current.abort(); // pressed again while a prompt is open: ask again
    else if (busy.current) return;
    busy.current = true;
    turn.current += 1;
    const mine = turn.current;
    const { state } = await permission();
    try {
      if (state === 'prompt') {
        asking.current = new AbortController();
        setBackend((b) => ({ ...b, online: false, phase: 'asking' }));
      }
      const health = await api('/api/health', asking.current ? { timeout: 300000, cancel: asking.current.signal } : {});
      asking.current = null;
      // Send notes written offline before reading the server list, so none are lost.
      const { items: known } = await api('/api/checkpoints');
      const has = (n) => known.some((k) => k.note === n.note && Math.abs(Date.parse(k.created_at) - Date.parse(n.created_at)) < 120000);
      for (const n of load(NOTES_KEY, []).filter(unsent).reverse()) {
        if (!has(n)) await postNote(n.note);
        store(NOTES_KEY, load(NOTES_KEY, []).filter((x) => x.id !== n.id));
        setNotes((prev) => prev.filter((x) => x.id !== n.id));
      }
      const { items } = await api('/api/checkpoints');
      setNotes((prev) => [...prev.filter(unsent), ...items]); // keep one written during this sync
      setBackend({ ...health, online: true, phase: 'online', tries: 0 });
      mark('backend.online');
      try {
        const host = await api('/api/host/probe');
        if (host.probed_at) { setProbe(host); mark('backend.probe'); }
      } catch (e) { setBackend((b) => ({ ...b, error: e.message })); } // the probe is optional
    } catch (e) {
      if (mine !== turn.current) return; // replaced by a newer attempt
      const now = (await permission()).state;
      setBackend((b) => ({ online: false, phase: now === 'denied' ? 'blocked' : 'offline', retry: now === 'granted', tries: b.tries + 1, error: e.message }));
    } finally {
      if (mine === turn.current) { busy.current = false; asking.current = null; }
    }
  }, [mark]);
  useEffect(() => { connect(); }, [connect]);
  // One failed request must not leave the page offline for good. Retry only where no prompt can appear.
  useEffect(() => {
    if (backend.phase !== 'offline' || !backend.retry) return undefined;
    const id = setTimeout(connect, Math.min(30000, 1000 * 2 ** backend.tries));
    return () => clearTimeout(id);
  }, [backend, connect]);
  // Allowed later in the browser's settings: connect without a reload.
  useEffect(() => {
    let status;
    const changed = () => { if (status.state === 'granted' && !busy.current) connect(); };
    permission().then((s) => { status = s; s.addEventListener?.('change', changed); });
    return () => status?.removeEventListener?.('change', changed);
  }, [connect]);

  const saveNote = async (note) => {
    let item = { id: `local-${Date.now()}`, note, created_at: new Date().toISOString(), pending: true };
    if (backend.online) try { item = await postNote(note); } catch (e) { setBackend({ online: false, phase: 'offline', retry: true, tries: 0, error: e.message }); }
    setNotes((prev) => [item, ...prev]);
    mark('notes.save');
  };
  const record = (note) => { saving.current = saveNote(note); return saving.current; };

  const selfCheck = async () => {
    const out = [];
    const run = async (name, fn) => {
      try { out.push([name, true, await fn()]); } catch (e) { out.push([name, false, e.message]); }
      setChecks({ running: true, rows: [...out] });
    };
    const expect = (ok, text) => { if (!ok) throw new Error(text); return text; };
    setChecks({ running: true, rows: [] });
    await run('Explicit sync never shows an unfinished frame', () => {
      const worst = [4, 14, 25, 40].map((gpuMs) => L.simulateSync({ mode: 'explicit', gpuMs, buffers: 3 }).incomplete);
      return expect(worst.every((n) => n === 0), `incomplete frames at 4, 14, 25, 40 ms: ${worst.join(', ')}`);
    });
    await run('SIXEL encodes and decodes to the same picture', () => {
      const rgb = L.cropRgb(L.drawDesktop(0), { x1: 0, y1: 0, x2: 64, y2: 48 });
      const back = L.decodeSixel(L.encodeSixel(rgb, 64, 48)).rgb;
      const worst = rgb.reduce((m, v, i) => Math.max(m, Math.abs(v - back[i])), 0);
      return expect(worst <= 26, `largest color error ${worst} of 255 (palette limit 26)`);
    });
    await run('Namespaces: other clients are refused', () => expect(!L.checkNamespace('resource', 'work', 'ssh').allowed, 'work to ssh: BadAccess'));
    await run('Backend answers', async () => {
      const t = performance.now();
      await api('/api/health');
      return `${Math.round(performance.now() - t)} ms`;
    });
    await run('Backend saves, finds and deletes a note', async () => {
      const saved = await postNote(`selfcheck ${Date.now()}`);
      const hit = (await api(`/api/search?q=${encodeURIComponent(saved.note)}`)).items.some((n) => n.id === saved.id);
      await api(`/api/checkpoints/${saved.id}`, { method: 'DELETE' });
      const left = (await api(`/api/search?q=${encodeURIComponent(saved.note)}`)).items.length;
      return expect(hit && left === 0, `found=${hit} left behind=${left}`);
    });
    setChecks({ running: false, rows: out });
  };

  const taskDone = (s, t) => Boolean(tour.done[`${s.id}.${t}`]);
  const stepDone = (s) => Object.keys(s.tasks).every((t) => taskDone(s, t));
  const finished = STEPS.filter(stepDone).length;
  const next = STEPS.findIndex((s, i) => i > tour.step && !stepDone(s));
  const cards = probe?.cards || [];
  const goTo = (i) => setTour((t) => ({ ...t, step: i }));
  return (
    <main>
      <style>{CSS}</style>
      <header>
        <h1>XLibre 25.3 Guided Explainer</h1>
        <p>XLibre 25.3.0 is a beta. Try its four new graphics features here before you try them on your desktop.</p>
        <p className="dim" data-testid="status">
          Backend: <strong className={backend.online ? 'ok' : 'warn'}>{STATUS[backend.phase]}</strong>
          {!backend.online && backend.phase !== 'checking' && <> <button type="button" onClick={connect}>Connect</button></>}
          {probe && <> · Your X server: <strong>{probe.x.vendor || 'not detected'} {release(probe.x)}</strong> · Graphics: <strong>{cards.map((c) => c.driver).join(', ') || 'none found'}</strong></>}
        </p>
      </header>
      <nav aria-label="Steps">{STEPS.map((s, i) => (
        <button key={s.id} type="button" aria-current={i === tour.step ? 'step' : undefined} onClick={() => goTo(i)}>{stepDone(s) ? '✓' : i + 1} {s.title}</button>))}
      </nav>
      <section>
        <h2>{step.title}</h2>
        <p>{step.goal}</p>
        <ul className="tasks">{Object.entries(step.tasks).map(([t, label]) => <li key={t} className={taskDone(step, t) ? 'ok' : ''}>{taskDone(step, t) ? '✓' : '○'} {label}</li>)}</ul>
        {step.id === 'sync' && <SyncLab done={done} record={record} card={cards[0]} />}
        {step.id === 'sixel' && <SixelLab done={done} record={record} />}
        {step.id === 'ns' && <NamespaceLab done={done} record={record} />}
        {step.id === 'kms' && <KmsLab done={done} record={record} cards={cards} />}
        {step.id === 'backend' && <BackendStep backend={backend} probe={probe} connect={connect} />}
        {step.id === 'notes' && <NotesStep notes={notes} online={backend.online} record={record} done={done} saving={saving} />}
        <div className="row end">
          <span>{finished} of {STEPS.length} steps complete</span>
          {next > 0 && <button type="button" className="primary" onClick={() => goTo(next)}>{stepDone(step) ? 'Next' : 'Skip to'}: {STEPS[next].title}</button>}
          <button type="button" onClick={() => setTour({ step: 0, done: {} })}>Start over</button>
        </div>
      </section>
      <section>
        <div className="row"><h2>Self-check</h2><button type="button" onClick={selfCheck} disabled={checks?.running}>{checks?.running ? 'Running' : 'Run self-check'}</button></div>
        {checks && <ul>{checks.rows.map(([name, ok, detail]) => <li key={name}><strong className={ok ? 'ok' : 'bad'}>{ok ? 'OK' : 'FAIL'}</strong> {name}: <span className="dim">{detail}</span></li>)}</ul>}
      </section>
      <footer>
        <p>The labs are models built from the 25.3.0 source. The namespace answers were also checked against a running 25.3.0 server.</p>
        <ul>{SOURCES.map(([label, url, quote]) => <li key={label}><a href={url} target="_blank" rel="noreferrer">{label}</a>: “{quote}”</li>)}</ul>
      </footer>
    </main>
  );
}

const CSS = `
main{max-width:980px;margin:0 auto;padding:1.5rem 1rem;line-height:1.5}
h1{margin:0;font-size:1.7rem}h2{margin:0;font-size:1.25rem}
section{background:#111827;border-radius:10px;padding:1.1rem;margin:1rem 0}
.row{display:flex;flex-wrap:wrap;gap:.8rem 1.2rem;align-items:center;margin:.8rem 0}.end{justify-content:flex-end}
label{display:grid;gap:.25rem;font-size:.92rem}.check{display:flex;align-items:center;gap:.4rem}
button,select,input{font:inherit;color:#e2e8f0;background:#1e293b;border:1px solid #64748b;border-radius:6px;padding:.4rem .7rem}
input[type=range]{padding:0;width:190px;accent-color:#38bdf8}input[type=checkbox]{width:1.1rem;height:1.1rem;accent-color:#38bdf8}
button{cursor:pointer}button:hover{background:#334155}button:disabled{opacity:.6;cursor:default}
:focus-visible{outline:2px solid #fbbf24;outline-offset:2px}
nav{display:flex;flex-wrap:wrap;gap:.5rem}nav [aria-current],.primary{background:#0369a1;border-color:#38bdf8}
form{display:flex;gap:.5rem;margin:.6rem 0}form input{flex:1;min-width:0}
pre{background:#0b101b;border-radius:6px;padding:.8rem;overflow:auto;max-height:320px;font-size:.85rem}
table{width:100%;border-collapse:collapse;margin:.8rem 0;font-size:.9rem;display:block;overflow-x:auto}
th,td{text-align:left;padding:.4rem .6rem .4rem 0;border-bottom:1px solid #334155;vertical-align:top}
svg{width:100%;height:auto;color:#cbd5e1}svg text{fill:#cbd5e1;font-size:12px}
canvas{max-width:100%;border-radius:4px;image-rendering:pixelated}figure{margin:0}figcaption,.dim,small{color:#a3b1c6;font-size:.88rem}
.tasks,.notes{list-style:none;padding:0}.notes li{padding:.4rem 0;border-bottom:1px solid #334155}.notes small{display:block}
.ok{color:#4ade80}.bad{color:#f87171}.warn{color:#fbbf24}a{color:#7dd3fc}
`;
FILE_4
  put scripts/host_probe.py <<'FILE_5' || return 2
#!/usr/bin/env python3
"""Probe the host's DRM cards and X server; write data/host_probe.json for the backend.

Read-only: it opens /dev/dri nodes, asks two capability questions, changes nothing.
Ref: the tests in glamor_egl_syncobj_supported(), glamor/glamor_egl.c, tag
     xlibre-xserver-25.3.0: "An invalid handle gives ENOENT only if eventfd is supported."
Ref: ioctl numbers and struct layouts: include/uapi/drm/drm.h (Linux UAPI header).
"""
import datetime
import errno
import fcntl
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys

GET_CAP = 0xC010640C          # DRM_IOWR(0x0c, struct drm_get_cap), 16 bytes
SYNCOBJ_EVENTFD = 0xC01864CF  # DRM_IOWR(0xCF, struct drm_syncobj_eventfd), 24 bytes
CAP_DUMB, CAP_TIMELINE = 0x1, 0x14


def capability(fd, cap):
    try:
        return struct.unpack("QQ", fcntl.ioctl(fd, GET_CAP, struct.pack("QQ", cap, 0)))[1] != 0
    except OSError:
        return False


def eventfd_supported(fd):
    try:
        fcntl.ioctl(fd, SYNCOBJ_EVENTFD, struct.pack("IIQiI", 0, 0, 0, -1, 0))
    except OSError as exc:
        return exc.errno == errno.ENOENT
    return False


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def probe_card(card):
    node = "/dev/dri/" + card.name
    driver = card / "device" / "driver"
    info = {"node": node, "driver": driver.resolve().name if driver.exists() else "unknown",
            "pci": f"{read(card / 'device/vendor')}:{read(card / 'device/device')}",
            "outputs": [], "opened": False}
    for out in sorted(card.parent.glob(card.name + "-*")):
        if read(out / "status") == "connected":
            modes = read(out / "modes").splitlines()
            info["outputs"].append({"name": out.name.split("-", 1)[1], "mode": modes[0] if modes else ""})
    try:
        fd = os.open(node, os.O_RDWR | os.O_CLOEXEC)
    except OSError as exc:
        info["error"] = exc.strerror
        return info
    try:
        info.update(opened=True, dumb=capability(fd, CAP_DUMB),
                    timeline=capability(fd, CAP_TIMELINE), eventfd=eventfd_supported(fd))
    finally:
        os.close(fd)
    return info


def command_lines(argv):
    if not shutil.which(argv[0]):
        return []
    lines = []
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
        for line in proc.stdout:
            lines.append(line.strip())
    return lines


def probe_x():
    info = {"display": os.environ.get("DISPLAY", ""), "session": os.environ.get("XDG_SESSION_TYPE", ""),
            "vendor": "", "release": "", "extensions": []}
    if info["display"]:
        for line in command_lines(["xdpyinfo"]):
            if line.startswith("vendor string:"):
                info["vendor"] = line.split(":", 1)[1].strip()
            elif line.startswith(("X.Org version:", "XLibre version:", "vendor release number:")):
                info["release"] = info["release"] or line.split(":", 1)[1].strip()
            elif line in ("Present", "DRI3", "X-NAMESPACE"):
                info["extensions"].append(line)
    info["binaries"] = {n: shutil.which(n) or "" for n in ("Xorg", "Xvfb", "Xsixel", "Xmodesetting")}
    return info


def main():
    target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data/host_probe.json")
    cards = [c for c in sorted(pathlib.Path("/sys/class/drm").glob("card*")) if c.name[4:].isdigit()]
    result = {"probed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "kernel": os.uname().release, "cards": [probe_card(c) for c in cards], "x": probe_x()}
    body = json.dumps(result, indent=2) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body)
    if target.read_text() != body:
        raise SystemExit("read-after-write mismatch: " + str(target))
    print(body, end="")


if __name__ == "__main__":
    main()
FILE_5
  put scripts/test_xnamespace_logic.mjs <<'FILE_6' || return 2
// Lab engine tests. The Pages workflow already runs this file before every build.
// Ref: https://nodejs.org/api/test.html
import test from 'node:test';
import assert from 'node:assert/strict';
import * as L from '../src/labs.js';

test('explicit sync never flips an unfinished frame; no fence does', () => {
  for (let gpuMs = 4; gpuMs <= 40; gpuMs += 1) {
    for (const buffers of [2, 3]) {
      for (const mode of ['explicit', 'fenced']) {
        const sim = L.simulateSync({ mode, gpuMs, buffers });
        assert.equal(sim.incomplete + sim.overwrite, 0, `${mode} ${gpuMs} ms, ${buffers} buffers`);
      }
    }
  }
  assert.ok(L.simulateSync({ mode: 'unfenced', gpuMs: 22, buffers: 3 }).incomplete > 0);
  assert.ok(L.simulateSync({ mode: 'explicit', gpuMs: 4, buffers: 2, honorRelease: false }).overwrite > 0);
});

test('PresentPixmapSynced argument checks', () => {
  assert.equal(L.validateSynced({ acquire: 1, release: 2, sameSyncobj: true }), 'Success');
  assert.equal(L.validateSynced({ acquire: 5, release: 2, sameSyncobj: false }), 'Success');
  assert.match(L.validateSynced({ acquire: 0, release: 2, sameSyncobj: false }), /BadValue/);
  assert.match(L.validateSynced({ acquire: 2, release: 2, sameSyncobj: true }), /BadValue/);
});

test('SIXEL round trip stays within the palette error; patches are cell aligned', () => {
  for (const { box } of Object.values(L.DAMAGE)) {
    const b = L.alignDamage(box);
    assert.equal(b.x1 % L.CELL.w + b.y1 % L.CELL.h, 0);
    if (b.patch) assert.equal((b.y2 - b.y1) % 6, 0);
    const rgb = L.cropRgb(L.drawDesktop(1), b);
    const back = L.decodeSixel(L.encodeSixel(rgb, b.x2 - b.x1, b.y2 - b.y1)).rgb;
    assert.ok(rgb.every((v, i) => Math.abs(v - back[i]) <= 26));
  }
  assert.equal(L.alignDamage(L.DAMAGE.caret.box).patch, true);
  assert.equal(L.alignDamage(L.DAMAGE.full.box).patch, false);
});

test('pacing matches traces recorded from upstream pacing.c', () => {
  const at = (ms, n) => L.simulatePacing(ms).trace.slice(0, n).map((t) => t.at);
  assert.deepEqual(at(10, 4), [1000, 1034, 1068, 1102]);
  assert.deepEqual(at(100, 12), [1000, 1034, 1101, 1168, 1235, 1302, 1369, 1436, 1503, 1570, 1633, 1696]);
  assert.deepEqual(at(200, 8), [1000, 1034, 1200, 1267, 1400, 1467, 1600, 1667]);
});

// Recorded from Xvfb built from tag xlibre-xserver-25.3.0 with -namespace, using python-xlib.
// Columns: resource, send, receive, clipboard. 1 = worked, 0 = refused, dropped or not shared.
const SERVER = {
  'root root': '1111', 'root work': '1100', 'root ssh': '1100', 'root admin': '1101',
  'work root': '0000', 'work work': '1111', 'work ssh': '0000', 'work admin': '0000',
  'ssh root': '0000', 'ssh work': '0000', 'ssh ssh': '1111', 'ssh admin': '0000',
  'admin root': '1101', 'admin work': '1100', 'admin ssh': '1100', 'admin admin': '1111'
};
const TABLE = { ...L.NS_DEFAULT, admin: { superpower: true, shape: false, xinput: false } };

test('namespace model matches a real 25.3.0 server', () => {
  for (const [pair, expected] of Object.entries(SERVER)) {
    const [from, to] = pair.split(' ');
    const got = ['resource', 'send', 'receive', 'clipboard'].map((op) => Number(L.checkNamespace(op, from, to, TABLE).allowed)).join('');
    assert.equal(got, expected, pair);
  }
  const sees = (ns) => ['X-NAMESPACE', 'RECORD', 'XTEST', 'SHAPE', 'XInputExtension'].filter((e) => L.checkExtension(e, ns, TABLE)).length;
  assert.deepEqual(['root', 'work', 'ssh', 'admin'].map(sees), [5, 1, 0, 5]);
});

test('generated ns.conf and Xmodesetting command', () => {
  const conf = L.namespaceConfig(TABLE, { root: '01', work: '02', ssh: '03', admin: '04' });
  assert.match(conf, /^auth MIT-MAGIC-COOKIE-1 01$/m);
  assert.match(conf, /namespace admin root\n {2}auth MIT-MAGIC-COOKIE-1 04\n {2}superpower/);
  const plan = L.planXmodesetting({ node: '/dev/dri/card1', dumb: true, glamor: true, shadow: true, rotation: 90 });
  assert.equal(plan.command, 'xinit -- /usr/bin/Xmodesetting :1 -dev /dev/dri/card1 -notile -screen 0x0@90');
  assert.equal(L.explicitSyncSupport({ opened: true, timeline: true, eventfd: false }).text, 'disabled (no syncobj eventfd)');
});
FILE_6
  put tests/xnamespace.spec.ts <<'FILE_7' || return 2
import { test, expect, Page } from '@playwright/test';

// Ref: https://playwright.dev/docs/test-assertions
const LOCAL_URL = process.env.LOCAL_URL || '';
const PAGES_URL = process.env.PAGES_URL || 'https://swipswaps.github.io/xlibre-25-3-explainer/';

async function open(page: Page, url: string) {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(url);
  await expect(page.locator('h1')).toHaveText('XLibre 25.3 Guided Explainer');
  await expect(page.getByTestId('status')).not.toContainText('checking');
  return errors;
}
// Tests write to your real database, so remove what they wrote.
test.afterEach(async ({ request }) => {
  if (!LOCAL_URL) return;
  const res = await request.get('http://127.0.0.1:8000/api/checkpoints');
  for (const n of (await res.json()).items) {
    if (/^(e2e|offline) \d{13}$/.test(n.note)) await request.delete(`http://127.0.0.1:8000/api/checkpoints/${n.id}`);
  }
});
const step = (page: Page, name: string) => page.locator('nav').getByRole('button', { name }).click();

async function tour(page: Page) {
  const verdict = page.getByTestId('sync-verdict');
  await page.getByLabel('Synchronization').selectOption('unfenced');
  await expect(verdict).not.toContainText(/^0 incomplete/);
  await page.getByLabel('Synchronization').selectOption('explicit');
  await expect(verdict).toContainText(/^0 incomplete, 0 overwritten/);

  await step(page, 'Xsixel');
  await page.getByLabel('What changed on screen').selectOption('caret');
  await expect(page.getByTestId('sixel-stats')).toContainText('Partial update');
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download .six file' }).click();
  expect((await download).suggestedFilename()).toBe('xsixel-caret.six');

  await step(page, 'Xnamespace');
  await expect(page.getByTestId('ns-resource')).toContainText('BadAccess');
  await page.getByLabel('A client in', { exact: true }).selectOption('root');
  await expect(page.getByTestId('ns-resource')).toContainText('Success');
  await expect(page.getByTestId('ns-receive')).toContainText('Dropped');

  await step(page, 'Xmodesetting');
  await page.getByLabel('Rotation').selectOption('90');
  await expect(page.getByTestId('kms-command')).toContainText('-notile -screen 0x0@90');
}

test('local: full tour, notes and self-check against the backend', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  const errors = await open(page, LOCAL_URL);
  await expect(page.getByTestId('status')).toContainText('Backend: connected'); // "not connected" also contains "connected"
  await tour(page);
  await step(page, 'Record and search');
  const note = `e2e ${Date.now()}`;
  await page.getByLabel('Note', { exact: true }).fill(note);
  await page.getByRole('button', { name: 'Save note' }).click();
  await page.getByLabel('Search notes').fill(note);
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByTestId('notes-status')).toHaveText('1 found, searched with fts5.');
  await page.getByRole('button', { name: 'Run self-check' }).click();
  await expect(page.getByText('OK', { exact: true })).toHaveCount(5);
  expect(errors).toEqual([]);
});

test('local: notes written offline reach the backend later', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await page.route('**/127.0.0.1:8000/**', (r) => r.abort());
  await open(page, LOCAL_URL);
  await step(page, 'Record and search');
  const note = `offline ${Date.now()}`;
  await page.getByLabel('Note', { exact: true }).fill(note);
  await page.getByRole('button', { name: 'Save note' }).click();
  await expect(page.locator('.notes li').first()).toContainText('not sent yet');
  await page.unroute('**/127.0.0.1:8000/**');
  await page.reload();
  const row = page.locator('.notes li', { hasText: note });
  await expect(row).toHaveCount(1);
  await expect(row).not.toContainText('not sent yet');
});

test('local: one failed request does not leave the page offline', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await page.route('**/api/health', (r) => r.abort(), { times: 1 });
  await open(page, LOCAL_URL);
  await expect(page.getByTestId('status')).toContainText('not connected');
  await expect(page.getByTestId('status')).toContainText('Backend: connected', { timeout: 15000 });
});

// The browser holds the request while its permission prompt is open. Stand in for a slow answer.
test('GitHub Pages: a slow answer to the permission prompt still connects', async ({ page }) => {
  const reply = (body: object) => ({ json: body, headers: { 'access-control-allow-origin': '*' } });
  await page.route('http://127.0.0.1:8000/**', async (r) => {
    if (r.request().url().endsWith('/api/health')) await new Promise((ok) => { setTimeout(ok, 10000); });
    await r.fulfill(reply(r.request().url().endsWith('/api/checkpoints') ? { items: [] } : {}));
  });
  await open(page, PAGES_URL);
  await expect(page.getByTestId('status')).toContainText('choose Allow');
  await expect(page.getByTestId('status')).toContainText('Backend: connected', { timeout: 15000 });
});

test('GitHub Pages: connects to the real backend once allowed', async ({ page, context }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await context.grantPermissions(['local-network-access'], { origin: new URL(PAGES_URL).origin });
  await open(page, PAGES_URL);
  await expect(page.getByTestId('status')).toContainText('Backend: connected');
});

test('GitHub Pages: tour works without a backend', async ({ page }) => {
  const errors = await open(page, PAGES_URL);
  await tour(page);
  expect(errors).toEqual([]);
});
FILE_7
  python3 - <<'PY' || return 2
import pathlib
path = pathlib.Path(".gitignore")
lines = path.read_text().splitlines()
lines += [x for x in ("data/host_probe.json", "__pycache__/", "test-results/", "playwright-report/") if x not in lines]
path.write_text("\n".join(lines) + "\n")
print("gitignore covers the host probe, caches and test output")
PY
  python3 - backend/main.py <<'PY' || return 2
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
text = path.read_text()
EDITS = [
    # Blank notes: "   " passed min_length and was then stripped to an empty row.
    # Ref: https://docs.pydantic.dev/latest/api/config/#pydantic.config.ConfigDict.str_strip_whitespace
    ("from pydantic import BaseModel, Field\n", "from pydantic import BaseModel, ConfigDict, Field\n"),
    ("class CheckpointIn(BaseModel):\n", "class CheckpointIn(BaseModel):\n    model_config = ConfigDict(str_strip_whitespace=True)\n"),
    # External-content FTS5 tables need a delete trigger, or deleted notes stay searchable.
    # Ref: https://www.sqlite.org/fts5.html#external_content_tables
    ("        conn.commit()\n    finally:\n        conn.close()\n\n\ninit_db()\n",
     '        conn.execute("""\n            CREATE TRIGGER IF NOT EXISTS checkpoints_ad\n            AFTER DELETE ON checkpoints\n'
     "            BEGIN\n                INSERT INTO checkpoints_fts(checkpoints_fts, rowid, note)\n"
     "                VALUES ('delete', old.id, old.note);\n            END;\n        \"\"\")\n"
     "        conn.commit()\n    finally:\n        conn.close()\n\n\ninit_db()\n"),
]
# Optional: any process with "Xorg" in its arguments (an editor, a grep) counted as an X server.
MATCH = ('        if "Xorg" in cmdline or "XLibre" in cmdline or "Xlibre" in cmdline:\n',
         '        if os.path.basename(cmdline.split(" ", 1)[0]) in ("X", "Xorg", "Xorg.bin", "XLibre", "Xlibre"):\n')
ROUTES = '''

# --- added by scripts/upgrade_labs.sh; imports are local so they cannot clash with those above
import json as _json
from pathlib import Path as _Path

from fastapi import HTTPException as _HTTPException


@app.delete("/api/checkpoints/{note_id}")
def delete_checkpoint(note_id: int):
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM checkpoints WHERE id = ?", (note_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise _HTTPException(status_code=404, detail="no such checkpoint")
        return {"deleted": note_id}
    finally:
        conn.close()


@app.get("/api/host/probe")
def host_probe():
    """Written on the host by scripts/host_probe.py; the container needs no device access."""
    try:
        return _json.loads(_Path(DB_PATH).with_name("host_probe.json").read_text())
    except (OSError, ValueError):
        return {"probed_at": None}
'''
if '@app.get("/api/host/probe")' in text:
    print("[SUCCESS] backend/main.py already patched")
    raise SystemExit(0)
for old, new in EDITS:
    if text.count(old) != 1:
        raise SystemExit(f"[FAILURE] expected one match, found {text.count(old)}: {old[:70]!r}")
    text = text.replace(old, new)
if text.count(MATCH[0]) == 1:
    text = text.replace(*MATCH)
else:
    print("[SKIP] X server process match: your version of that line differs, left as it is")
text = text.rstrip("\n") + "\n" + ROUTES
compile(text, str(path), "exec")
path.write_text(text)
if path.read_text() != text:
    raise SystemExit("[FAILURE] read-after-write mismatch")
print(f"[SUCCESS] backend/main.py: {len(EDITS)} edits and 2 routes applied")
PY
}

dependencies() {
  if grep -q "\"vite\": \"${VITE}\"" package.json; then npm ci --no-fund
  else npm install --save-dev --save-exact --no-fund "vite@${VITE}"; fi
}

bundle() { npm run build && test -s dist/index.html; }

free_port() {
  python3 - <<'PY'
import socket
for port in range(8080, 8180):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            continue
        print(port)
        break
PY
}

stack() {
  local current
  current="$(docker compose port frontend 80)"
  FRONTEND_PORT="${current##*:}"
  case "$FRONTEND_PORT" in ''|0|*[!0-9]*) FRONTEND_PORT="$(free_port)" ;; esac
  export FRONTEND_PORT
  mkdir -p data
  docker compose up -d --build || return 2
  curl -fsS --retry 30 --retry-delay 2 --retry-all-errors -o /dev/null "http://127.0.0.1:${FRONTEND_PORT}/" || return 2
  curl -fsS --retry 30 --retry-delay 2 --retry-all-errors "${API}/api/health" || return 2
  printf '\n'
  curl -fsS "${API}/api/host/probe" | python3 -c '
import json, sys
p = json.load(sys.stdin)
if not p["probed_at"]: raise SystemExit("backend cannot read data/host_probe.json")
for c in p["cards"]:
    print(c["node"], c["driver"], "timeline=%s eventfd=%s" % (c.get("timeline"), c.get("eventfd")), c.get("error", ""))
print("X server:", p["x"]["vendor"] or "not detected", p["x"]["release"])'
}

keep_local_edits() {
  local f blob mode n=0
  git config user.name >/dev/null || git config user.name "$(git log -1 --format=%an)"
  git config user.email >/dev/null || git config user.email "$(git log -1 --format=%ae)"
  for f in "${FILES[@]}"; do
    [ -e "${BACKUP}/${f}" ] || continue
    blob="$(git hash-object -w -- "${BACKUP}/${f}")" || return 2
    [ "$blob" = "$(git rev-parse -q --verify "HEAD:${f}")" ] && continue
    mode=100644; [ -x "${BACKUP}/${f}" ] && mode=100755
    git update-index --add --cacheinfo "${mode},${blob},${f}" || return 2
    n=$((n + 1)); printf 'keeping your edit: %s\n' "$f"
  done
  # backend/main.py reads /var/log/Xorg.*.log, so the compose file that mounts it must ship too.
  # Only when that mount is the whole edit; anything else stays yours to commit.
  f=docker-compose.yml
  if ! git diff --quiet HEAD -- "$f"; then
    if git diff -U0 HEAD -- "$f" | python3 -c '
import re, sys
changed = [l for l in sys.stdin.read().splitlines() if re.match(r"[+-](?![+-]{2} )", l)]
mount = re.compile(r"\+\s*- [\"\x27]?/var/log(/[\w.-]+)?:/var/log(/[\w.-]+)?:ro[\"\x27]?\s*(#.*)?$")
sys.exit(0 if any(mount.match(l) for l in changed) and all(mount.match(l) or re.match(r"\+\s*(#.*)?$", l) for l in changed) else 3)'
    then git add -- "$f" || return 2; n=$((n + 1)); printf 'keeping your edit: %s (read-only /var/log mount)\n' "$f"
    else printf 'left uncommitted: %s (more than the /var/log mount changed)\n' "$f"; fi
  fi
  [ "$n" -eq 0 ] || git commit -m "chore: keep local edits made before upgrade_labs"
}

notes_api() {
  python3 - "$API" <<'PY'
import json, sys, time, urllib.parse, urllib.request
base = sys.argv[1] + "/api/"


def call(path, method="GET", body=None):
    req = urllib.request.Request(base + path, method=method, headers={"Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body else None)
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res), round((time.perf_counter() - start) * 1000)


note = f"apicheck {time.time_ns()}"
saved, save_ms = call("checkpoints", "POST", {"note": note})
query = "search?q=" + urllib.parse.quote(note)
found, search_ms = call(query)
call(f"checkpoints/{saved['id']}", "DELETE")
left, _ = call(query)
print(f"save {save_ms} ms, search {search_ms} ms, mode {found['mode']}, found {len(found['items'])}, after delete {len(left['items'])}")
if (found["mode"], len(found["items"]), len(left["items"])) != ("fts5", 1, 0):
    raise SystemExit("save, search or delete is wrong in the backend itself")
PY
}

commit() {
  local f
  for f in "${FILES[@]}" scripts/upgrade_labs.sh; do
    if git check-ignore -v "$f"; then echo "ignored by git: $f"; return 2; fi
    git add -- "$f" || return 2
  done
  local n; n="$(git diff --cached --name-only | wc -l)"
  printf 'staged files: %s (at most %s expected)\n' "$n" "$(( ${#FILES[@]} + 1 ))"
  git diff --cached --stat
  [ "$n" -le "$(( ${#FILES[@]} + 1 ))" ] || return 2
  [ "$n" -eq 0 ] && { echo "nothing new to commit"; return 0; }
  git commit -m "fix: wait for the browser permission prompt, retry the backend, tests that can fail"
}

slug() {
  git remote get-url origin | python3 -c '
import re, sys
m = re.search(r"github\.com[:/]([^/]+)/(.+?)(?:\.git)?$", sys.stdin.read().strip())
if not m: raise SystemExit("origin is not a GitHub remote")
print(m[1] + "/" + m[2])'
}

# Ref: https://docs.github.com/en/rest/actions/workflow-runs
deploy() {
  local repo sha type id="" state="" i
  repo="$(slug)" || return 2
  sha="$(git rev-parse HEAD)"
  type="$(gh api "repos/${repo}/pages" --jq .build_type)" || { echo "Pages is not readable or not enabled"; return 2; }
  if [ "$type" != workflow ]; then gh api --method PUT "repos/${repo}/pages" -f build_type=workflow || return 2; fi
  for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
    id="$(gh api "repos/${repo}/actions/workflows/pages.yml/runs?head_sha=${sha}" --jq '.workflow_runs[0].id // empty')"
    case "$id" in ''|*[!0-9]*) id=""; sleep 5 ;; *) break ;; esac
  done
  if [ -z "$id" ]; then
    echo "no run for ${sha}; starting one"
    gh workflow run pages.yml -R "$repo" || return 2
    sleep 10
    id="$(gh api "repos/${repo}/actions/workflows/pages.yml/runs?head_sha=${sha}" --jq '.workflow_runs[0].id // empty')"
    case "$id" in ''|*[!0-9]*) return 2 ;; esac
  fi
  for i in $(seq 1 90); do
    state="$(gh api "repos/${repo}/actions/runs/${id}" --jq '.status + " " + (.conclusion // "-")')"
    printf 'run %s: %s\n' "$id" "$state"
    case "$state" in "completed success") return 0 ;; completed*) gh run view "$id" -R "$repo" --log-failed; return 2 ;; esac
    sleep 5
  done
  return 2
}

live() { # look for text that only this version has; grep -c reads to the end, so curl is not cut off
  local repo url i asset
  repo="$(slug)" || return 2
  url="https://${repo%%/*}.github.io/${repo##*/}/"
  for i in $(seq 1 24); do
    asset="$(curl -fsS "${url}?t=${STAMP}${i}" | grep -oE 'assets/index-[A-Za-z0-9_-]+\.js')"
    if [ -n "$asset" ] && curl -fsS "${url}${asset}" | grep -c 'loopback-network'; then printf 'live: %s%s\n' "$url" "$asset"; return 0; fi
    sleep 5
  done
  return 2
}

finish() { # hard gate: every required result must be PASS; SKIP is never PASS
  python3 - "$RESULTS" <<'PY'
import datetime, pathlib, sqlite3, sys
rows = [line.split("\t") for line in pathlib.Path(sys.argv[1]).read_text().splitlines()]
rules = {"preflight": 28, "backup": 21, "write": 9, "unit tests": 3, "build": 4, "docker stack": 32,
         "e2e local": 29, "commit": 43, "push": 47, "deploy": 33, "live site": 55, "e2e live": 29}
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
pathlib.Path("data").mkdir(exist_ok=True)
db = sqlite3.connect("data/audit.db")
db.execute("CREATE TABLE IF NOT EXISTS rule_compliance(rule_id, script_name, passed, evidence, ts)")
db.executemany("INSERT INTO rule_compliance VALUES (?,?,?,?,?)",
               [(rules.get(n, 48), "upgrade_labs.sh", s == "PASS", f"{n}: {s} {d}", now) for n, s, d in rows])
db.commit()
print("\nRESULT (read back from data/audit.db)")
for row in db.execute("SELECT rule_id, evidence FROM rule_compliance WHERE ts = ?", (now,)):
    print("  rule %-3s %s" % row)
status = {n: s for n, s, _ in rows}
bad = [n for n in rules if status.get(n) != "PASS"]
if bad:
    raise SystemExit("NOT DONE. Missing, skipped or failed: " + ", ".join(bad))
print("DONE. Every required gate passed.")
PY
}

work() {
  gate preflight preflight || return 2
  gate backup backup || return 2
  if ! gate write write_files || ! gate dependencies dependencies \
    || ! gate "unit tests" node scripts/test_xnamespace_logic.mjs \
    || ! gate "backend syntax" python3 -m py_compile backend/main.py scripts/host_probe.py \
    || ! gate build bundle; then restore; return 2; fi
  printf '\n--- host probe\n'
  if python3 scripts/host_probe.py data/host_probe.json >/dev/null; then log_result "host probe" PASS "data/host_probe.json"
  else log_result "host probe" FAIL "see the error above; the site still works"; fi
  if command -v docker >/dev/null; then
    gate "docker stack" stack || { restore; return 2; }
    gate "notes API" notes_api || { restore; return 2; }
    if gate "test browser" npx playwright install chromium; then
      LOCAL_URL="http://127.0.0.1:${FRONTEND_PORT}/" gate "e2e local" npx playwright test -g local || { restore; return 2; }
    fi
  else log_result "docker stack" SKIP "docker is not installed"; fi
  gate "keep local edits" keep_local_edits || return 2
  gate commit commit || return 2
  gate push git push origin main || return 2
  if command -v gh >/dev/null; then gate deploy deploy || return 2; else log_result deploy SKIP "gh is not installed"; fi
  gate "live site" live || return 2
  local repo; repo="$(slug)"
  [ -z "${FRONTEND_PORT:-}" ] || printf '\nLocal copy, never needs permission: http://127.0.0.1:%s/\n' "$FRONTEND_PORT"
  LOCAL_URL="${FRONTEND_PORT:+http://127.0.0.1:${FRONTEND_PORT}/}" PAGES_URL="https://${repo%%/*}.github.io/${repo##*/}/" gate "e2e live" npx playwright test -g "GitHub Pages"
}

evidence() {
  local repo sha url
  repo="$(slug)" || return 2
  mkdir -p notes && cp "$LOG" "$NOTE" && git add -f -- "$NOTE" || return 2
  git commit -q -m "docs: upgrade_labs evidence ${STAMP} [skip ci]" -- "$NOTE" && git push -q origin main || return 2
  sha="$(git rev-parse HEAD)"
  url="https://raw.githubusercontent.com/${repo}/${sha}/${NOTE}"
  curl -fsS --retry 12 --retry-delay 5 --retry-all-errors -o /dev/null "$url" || return 2
  printf '%s\n' "$url"
}

if [ "$(tail -n 1 "$0")" != "# END upgrade_labs.sh" ]; then echo "script is truncated; paste it again" >&2; exit 2; fi
cd "$(dirname "$0")/.." || exit 2
[ -d .git ] || { echo "not a git repository: $PWD" >&2; exit 2; }
mkdir -p "$BACKUP" && : > "$RESULTS"
{ work; finish; } 2>&1 | tee "$LOG"
RC="${PIPESTATUS[0]}"
if grep -q "$(printf 'push\tPASS')" "$RESULTS"; then
  if command -v xdg-open >/dev/null; then xdg-open "https://$(slug | tr / ' ' | awk '{print $1".github.io/"$2"/"}')"; fi
  evidence || { echo "evidence was not published; it is in ${LOG}" >&2; RC=2; }
fi
exit "$RC"
# END upgrade_labs.sh
