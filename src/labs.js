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

// The lab container (lab/Dockerfile) is the 25.3.0 tag, so this works whatever X server you run.
export const LAB_BUILD = 'docker build -t xlibre-lab lab';
// Ways to use 25.3.0 with the reader's own programs. Ref: scripts/xlab.sh
export const quote = (s) => (/^[\w@%+=:,./-]+$/.test(s) ? s : `'${s.replaceAll("'", "'\\''")}'`);
export const USES = {
  window: { label: 'Try a program on 25.3', why: 'Find out whether a program you rely on works before you upgrade your desktop.',
    see: 'A new window titled “try (XLibre 25.3.0)” with your program inside. Resize it like any window.' },
  file: { label: 'Open a file', why: 'Opens a document, picture or video in a 25.3 window, with the program that your desktop uses for it.',
    see: 'A window titled “open (XLibre 25.3.0)” with your file in it. Changes that you save go to the real file.' },
  menu: { label: 'Start it from my menu', why: 'Adds an entry to your desktop’s menu, so that you can use the program on 25.3 every day without a terminal. Your normal entry stays.',
    see: '“added to your menu”. Then open your menu and look for the program’s name followed by “(XLibre 25.3.0)”. If it cannot start, a notification says why.' },
  copyin: { label: 'Copy text into a window', why: 'Every window has its own clipboard, so Ctrl+V does not reach it from your desktop. This command carries the text across once.',
    see: 'Copy text on your desktop (Ctrl+C), run the command, then paste in the window (Ctrl+V). To do it often, give the command a keyboard shortcut in your desktop’s settings. It needs the package xclip.' },
  copyout: { label: 'Copy text out of a window', why: 'The other direction: from a window to your desktop.',
    see: 'Copy text in the window (Ctrl+C), run the command, then paste on your desktop (Ctrl+V). It needs the package xclip.' },
  many: { label: 'Test several programs', why: 'Opens your programs one after another, notes which ones show a picture, and closes them. Programs that are open on your desktop are left alone.',
    see: 'A window titled “test (XLibre 25.3.0)” in which programs appear and close. Leave it alone until it closes. The results appear below, with a picture of each.' },
  apart: { label: 'Keep two things apart', why: 'Two windows, two clipboards. What you copy in “work” cannot be pasted or read in “private”.',
    see: 'Two windows. Copy text in one, paste in the other: nothing arrives. The last line proves it: “private key on work: refused”.' },
  terminal: { label: 'Run it inside a terminal', why: 'A graphical program drawn as text-terminal output (SIXEL), with keyboard and mouse.',
    see: 'The program appears inside the terminal. If yours cannot show pictures, a terminal that can opens by itself. Close the program to get your prompt back.' },
  ssh: { label: 'Use it from another computer', why: 'Run a program that is on this computer from any terminal that shows pictures. No remote desktop needed.',
    see: 'Type this on the other computer. The program runs here and appears there. This computer must accept ssh logins, and the terminal there must support SIXEL (Konsole, foot, WezTerm, xterm -ti vt340).' }
};
export function useCommands(use, program, { repo = '', login = 'you@this-computer', xlab } = {}, several = [], window = xlab?.windows?.[0]?.name || '') {
  const run = program.trim();
  const tool = repo ? quote(`${repo}/scripts/xlab.sh`) : 'scripts/xlab.sh';
  return {
    window: `${tool} run try ${run}`,
    file: `${tool} open ${quote(run)}`,
    menu: `${tool} menu ${run}`,
    copyin: `${tool} copy-in ${window}`,
    copyout: `${tool} copy-out ${window}`,
    many: `${tool} test ${several.map(quote).join(' ')}`,
    apart: `${tool} run work ${run}\n${tool} run private ${run}\n${tool} check work private`,
    terminal: `${tool} sixel ${run}`,
    ssh: `ssh -t ${login} ${quote(`${tool} sixel ${run}`)}`
  }[use].trimEnd();
}
// Your verdicts are notes in this fixed form. Notes come newest first, so the first one per program counts.
export const TESTED = { opened: ['ok', 'opened'], empty: ['bad', 'opened, but stayed empty'], failed: ['bad', 'did not open'], missing: ['warn', 'not installed'], admin: ['warn', 'did not get the administrator password'] };
// The name of a result: the program, plus its first option when that starts with -- (libreoffice --draw).
export const testLabel = (command) => {
  const [first, second = ''] = command.split(/\s+/);
  return first.split('/').pop() + (second.startsWith('--') ? ` ${second}` : '');
};
// The tools of the control desk: name, whether it needs a program, label, explanation.
export const DESK_TOOLS = [
  ['test', true, 'Test it on 25.3.0', 'Opens it, tries the keyboard, takes a picture, closes it'],
  ['compare', true, 'Is 25.3.0 to blame?', 'Opens it on your own desktop too, and compares'],
  ['menu', true, 'Add to my menu', 'Adds an entry that starts it on 25.3.0'],
  ['unmenu', true, 'Take out of my menu', 'Removes that entry. Your normal one stays'],
  ['test', false, 'Test the next 6', 'Programs that were not tested yet'],
  ['again', false, 'Test the failed ones again', 'Repeats every test that failed'],
  ['editors', false, 'Test typing and saving', 'In text editors and LibreOffice Writer, with a file made for it'],
  ['leftovers', false, 'Check after GParted', 'Did it undo its temporary changes to your system?'],
  ['deskmenu', false, 'Put this desk in my menu', 'Then you can open it without a terminal']
];
// What the desk says about another node: scripts/nodes.py finds it out.
export const NODE = { here: ['ok', 'this computer'], ok: ['ok', 'ready'], checking: ['dim', 'connecting'], new: ['warn', 'sign-in needed'], key: ['warn', 'sign-in needed'], changed: ['bad', 'key changed'], off: ['dim', 'no answer'], python: ['bad', 'needs python3'], failed: ['bad', 'failed'] };
export const duration = (seconds) => {
  const [n, unit] = seconds >= 172800 ? [seconds / 86400, 'days'] : seconds >= 7200 ? [seconds / 3600, 'hours'] : [Math.max(1, seconds / 60), 'minutes'];
  return `${Math.floor(n)} ${Math.floor(n) === 1 ? unit.slice(0, -1) : unit}`;
};
// The command that does the same as a button of the control desk.
export function deskCommand(want, tool) {
  const { command = '', screen = '' } = want;
  if (want.do === 'control') return `${tool} control${want.site ? ' site' : ''}`;
  if (want.do === 'audit') return `${tool} node audit ${want.node}`;
  if (want.do === 'copy') return `${tool} node copy ${quote(want.from)} ${quote(want.to)}`;
  // FROM runs it, TO shows it: "desktop" is the desktop of this computer, "@name" that of another node.
  const to = want.do !== 'run' ? '' : /^@/.test(want.where) ? want.where.slice(1) : want.node && want.where === 'desktop' ? 'here' : '';
  if (to) return `${tool} node open ${want.node || 'here'} ${to} ${command}`;
  if (want.node && want.do !== 'window') return `${tool} node ${{ theirs: 'run', text: 'text' }[want.where] || (want.do === 'run' ? 'show' : 'run')} ${want.node} ${want.do === 'run' && !['theirs', 'text'].includes(want.where) ? `${want.where} ` : ''}${command}`;
  if (want.do === 'setting') return command;
  if (want.do === 'open') return `${tool} open ${quote(want.file)}`;
  if (want.do === 'run') {
    if (want.where === 'desktop') return command;
    if (want.where === 'terminal') return `${tool} sixel ${command}`;
    return `${want.size && want.size !== '1100x700' ? `XLAB_SIZE=${want.size} ` : ''}${tool} run ${want.where} ${command}`;
  }
  const words = { test: command ? `test ${quote(command)}` : 'test next', again: 'test again', editors: 'test editors', compare: `compare ${command && quote(command)}`, leftovers: 'leftovers', deskmenu: 'control menu',
    menu: `menu ${command}`, unmenu: `menu --remove ${command}`, stopall: 'stop', stop: `stop ${screen}`, copyin: `copy-in ${screen}`, copyout: `copy-out ${screen}` }[want.tool];
  return `${tool} ${words}`.trimEnd();
}
// What fits the text in the desk's box, best first, and always what was typed itself: as a file or as a command.
// Every word must occur. The start of the name counts most, then the start of a word, then any other place.
export function deskFind(text, items, node = '', most = 8) {
  const typed = text.trim();
  const words = typed.toLowerCase().split(/\s+/);
  const score = ({ label, more = '' }) => {
    const name = label.toLowerCase();
    if (!words.every((w) => `${name} ${more.toLowerCase()}`.includes(w))) return 0;
    if (name.startsWith(words[0])) return 3;
    return name.split(/[^\p{L}\p{N}]+/u).some((part) => part.startsWith(words[0])) ? 2 : 1;
  };
  const fits = items.map((item) => [score(item), item]).filter(([s]) => s).sort((a, b) => b[0] - a[0]).slice(0, most).map(([, item]) => item);
  const own = /^(\/|~\/)/.test(typed) ? { kind: 'file', label: typed, more: '', want: { do: 'open', file: typed } } : { kind: 'command', label: typed, more: '', want: { do: 'run', command: typed } };
  // Another node finds the right program for a file by itself.
  if (node) own.want = { do: 'run', node, command: own.kind === 'file' ? `xdg-open ${quote(typed)}` : typed };
  // "gimp photo.png" is meant as a command, also if something fits.
  return fits.length ? [...fits, own] : [own];
}
// Kinds of programs with their number, by name; last, what was never tried on 25.3.0. One kind alone would be no choice.
export const UNTRIED = 'Not tested yet';
export function groupsOf(programs, tested) {
  const count = {};
  programs.forEach((p) => p.kinds.forEach((k) => { count[k] = (count[k] || 0) + 1; }));
  const names = Object.keys(count).sort((a, b) => (a === 'Other') - (b === 'Other') || a.localeCompare(b));
  const untried = tested ? programs.filter((p) => !p.tested).length : 0;
  return [...(names.length > 1 ? names.map((k) => [k, count[k]]) : []), ...(untried ? [[UNTRIED, untried]] : [])];
}
// By name, because nobody can know another order.
export const inGroup = (programs, name) => programs.filter((p) => !name || (name === UNTRIED ? !p.tested : p.kinds.includes(name))).sort((a, b) => a.label.localeCompare(b.label));
// What the test of the keyboard found out, strongest first.
export const KEYS = {
  saves: ['ok', 'Typing and saving work: checked in the saved file'],
  lost: ['warn', 'The typed sentence did not reach the saved file'],
  yes: ['ok', 'Answers the keyboard'],
  no: ['dim', 'No reaction to F10 or Shift+Tab seen'],
  moves: ['dim', 'Keyboard not tested: the picture changes all the time']
};
// What xlab.sh compare found out: the same program on your own X server.
export const CAUSES = {
  server: ['bad', 'Works on your own X server: 25.3.0, or running in a window, is the cause'],
  setup: ['warn', 'Works on your desktop with its normal settings: the settings of these windows are the cause, not 25.3.0'],
  program: ['warn', 'Does not work on your own desktop either: 25.3.0 is not the cause'],
  varies: ['warn', 'Failed once and worked the second time: the failure comes and goes'],
  service: ['warn', 'A service that it needs is switched off on this computer: 25.3.0 is not the cause']
};
// Text to paste elsewhere, for example when you report a problem.
export const testReport = (tests, verdictsList) => [
  `XLibre 25.3.0: ${tests.filter((t) => t.status === 'opened').length} of ${tests.length} programs opened`,
  ...tests.map((t) => {
    const said = verdictsList.find((v) => v.name === t.program);
    return `${t.program}: ${t.status === 'opened' ? `opened in ${t.seconds} s${t.needs ? ` with ${t.needs}` : ''}` : `${TESTED[t.status]?.[1] || t.status}, ${t.text}`}${KEYS[t.keys] ? `. ${KEYS[t.keys][1]}` : ''}${CAUSES[t.cause] ? `. ${CAUSES[t.cause][1]}` : ''}${said ? `; I say: ${said.text}` : ''}`;
  })
].join('\n');
export const verdictNote = (name, text) => `On XLibre 25.3.0: ${name} ${text}`;
export function verdicts(notes) {
  const seen = new Map();
  for (const n of notes) {
    const m = /^On XLibre 25\.3\.0: (.+?) (works$|has a problem.*$)/s.exec(n.note);
    if (m && !seen.has(m[1])) seen.set(m[1], { name: m[1], text: m[2], works: m[2] === 'works', when: n.created_at });
  }
  return [...seen.values()];
}
export function namespaceCommands(table, cookies, where = 'host') {
  const names = Object.keys(table);
  const body = [
    'umask 077; mkdir -p ~/xns && cd ~/xns',
    "cat > ns.conf <<'NS'", namespaceConfig(table, cookies).trimEnd(), 'NS',
    ...names.map((n) => `touch ${n}.xauth; xauth -f ${n}.xauth add :77 . ${cookies[n]}`),
    '# Xvfb draws off-screen, so your desktop is not touched. It must be XLibre 25.3.',
    'Xvfb :77 -screen 0 800x600x24 -nolisten tcp -namespace ns.conf & sleep 2',
    ...names.map((n) => `printf '%s: ' ${n}; XAUTHORITY=$PWD/${n}.xauth xdpyinfo -display :77 | grep -c -E 'X-NAMESPACE|XTEST|RECORD'`),
    'kill %1'
  ].join('\n');
  return where === 'docker' ? `${LAB_BUILD}\ndocker run --rm -i --network none xlibre-lab <<'LAB'\n${body}\nLAB` : body;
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
// The X server's own answer wins: PresentCapabilitySyncobj, read by scripts/host_probe.py.
// Ref: Xext/present/present_scmd.c, present_scmd_query_capabilities()
export function explicitSyncSupport(card, x) {
  if (x?.present) {
    const says = `your running X server ${x.present.syncobj ? 'offers' : 'does not offer'} it (Present ${x.present.version})`;
    if (!x.present.syncobj && card?.timeline && card?.eventfd) return { ok: false, text: `${says}, although the kernel side is ready` };
    return { ok: x.present.syncobj, text: says };
  }
  if (!card || !card.opened) return { ok: null, text: 'Run the host probe to find out.' };
  if (!card.timeline) return { ok: false, text: 'disabled (no timeline syncobjs)' };
  if (!card.eventfd) return { ok: false, text: 'disabled (no syncobj eventfd)' };
  return { ok: true, text: 'kernel side ready (timeline syncobjs and eventfd)' };
}
