import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import * as d3 from 'd3';
import * as L from './labs.js';
import { sure } from './sure.js';
import Desk from './Desk.jsx';

const Buffers3D = lazy(() => import('./Buffers3D.jsx'));
const NOTES_KEY = 'xlibre_25_3_checkpoints_v1';
const PAGE_KEY = 'xlibre_25_3_local_page';
const TOUR_KEY = 'xlibre_25_3_tour_v3';
const WIKI = 'https://github.com/X11Libre/xserver/wiki/XLibre-XServer-25.3-Changes';

// A step is complete when its tasks are done, not when a button says so.
const STEPS = [
  { id: 'use', title: 'Use it', goal: 'Run programs you already have on real XLibre 25.3.0. Your desktop keeps its own X server.',
    tasks: { window: 'Open one of your programs in a 25.3.0 window', terminal: 'Run one inside a terminal' } },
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

// "Show me" points at the control that completes a task. Values are the control's label or text.
const SHOW = {
  'use.window': 'Copy command to run', 'use.terminal': 'What do you want to do?',
  'sync.bad': 'Synchronization', 'sync.good': 'Synchronization', 'sixel.patch': 'What changed on screen', 'sixel.take': 'Download .six file',
  'ns.deny': 'A client in', 'ns.root': 'A client in', 'ns.conf': 'Copy test', 'kms.rotate': 'Rotation', 'kms.cmd': 'Copy command',
  'backend.online': 'Connect now', 'backend.probe': 'Copy install command', 'notes.save': 'Note', 'notes.search': 'Search notes'
};
const show = (key) => {
  const el = [...document.querySelectorAll('section button, section select, section input')].find((e) => (e.getAttribute('aria-label') || e.textContent) === SHOW[key]);
  if (!el) return;
  document.querySelectorAll('.here').forEach((old) => old.classList.remove('here'));
  el.scrollIntoView({ block: 'center' });
  el.focus();
  el.classList.add('here');
  setTimeout(() => el.classList.remove('here'), 4000);
};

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
// Your own copy passes this on to its storage (nginx.conf). The public site has to ask your computer.
const API = LOCAL ? '' : 'http://127.0.0.1:8000';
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
// Names written by this repository's own scripts/exp*.sh, profile, nocow and self-check runs.
const isTestNote = (n) => /^((exp\d|nocow|profile|selfcheck)[\w-]*-\d+(-\d+)?|warmup(-[\w-]+)?|(selfcheck|apicheck|e2e|offline) \d{13,})$/.test(n.note);

// An open tab keeps the old page after an update. The file name of the script changes with every build.
function NewVersion() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const mine = document.querySelector('script[src*="assets/index-"]')?.getAttribute('src');
    if (!mine) return undefined; // development server
    const look = async () => {
      if (document.hidden) return;
      try {
        const now = /assets\/index-[\w-]+\.js/.exec(await (await fetch(window.location.pathname, { cache: 'no-store' })).text());
        if (now && !mine.endsWith(now[0])) setReady(true);
      } catch { /* offline: ask again later */ }
    };
    const id = setInterval(look, 60000);
    document.addEventListener('visibilitychange', look);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', look); };
  }, []);
  return ready ? <p className="update" role="status">A newer version of this page is ready. <button type="button" onClick={() => window.location.reload()}>Reload</button></p> : null;
}

function Save({ onSave }) {
  const [state, setState] = useState('Save result');
  const save = async () => { setState('Saving'); await onSave(); setState('Saved, see Record and search'); setTimeout(() => setState('Save result'), 2500); };
  return <button type="button" onClick={save} disabled={state === 'Saving'}>{state}</button>;
}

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

function SyncLab({ done, record, card, x }) {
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
  const support = L.explicitSyncSupport(card, x);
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
      <p data-testid="sync-host">Explicit sync on your computer: <strong>{card || x?.present ? support.text : 'not checked yet. The Backend step checks it'}</strong>.</p>
      <Save onSave={() => record(`Explicit Sync: mode=${mode} gpu=${gpuMs}ms buffers=${buffers} incomplete=${sim.incomplete} overwritten=${sim.overwrite}`)} />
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
        <Save onSave={() => record(`Xsixel: ${kind} plus=${plus} bytes=${bytes} link=${mbps}Mbit/s rtt=${rtt}ms`)} />
      </div>
      <p className="dim">In a SIXEL terminal, for example <code>xterm -ti vt340</code>, run <code>{cat}</code>. The file is always plain SIXEL.</p>
      <details><summary>Run the real Xsixel 25.3.0</summary>
        <p>Step 1, Use it, runs one of your own programs this way. Choose “Run it inside a terminal” there.</p>
      </details>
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
  const [where, setWhere] = useState('docker');
  const commands = L.namespaceCommands(table, cookies, where);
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
      <p className="warn" data-testid="ns-real">For everyday use, not yet. On a real 25.3.0 server xterm works, but GTK 3 programs stop with BadAccess (<a href={`${L.TAG}Xext/namespace/hook-device.c`} target="_blank" rel="noreferrer">hook-device.c</a>) and a window manager cannot see windows of other namespaces (<a href={`${L.TAG}Xext/namespace/hook-receive.c`} target="_blank" rel="noreferrer">hook-receive.c</a>). To keep programs apart today, give each its own server: see “Keep two things apart” in step 1.</p>
      <details open><summary>Test it on a real 25.3.0 server</summary>
        <Choice label="Run it in" value={where} onChange={setWhere} options={{ docker: 'Docker (works with any X server)', host: 'This computer (needs XLibre 25.3 Xvfb)' }} />
        {where === 'docker' && <p>Run this in the repository folder. The first build takes 2 to 20 minutes.</p>}
        <pre data-testid="ns-commands">{commands}</pre>
      </details>
      <p className="dim">It prints how many restricted extensions each namespace sees: 3 for root, 0 for the others unless you grant superpower. The keys were made in your browser just now.</p>
      <div className="row">
        <Copy text={`${commands}\n`} label="Copy test" onDone={() => done('conf')} />
        <Save onSave={() => record(`Xnamespace: ${from} to ${to}: ${results.map(([op, r]) => `${op}=${r.allowed ? 'yes' : 'no'}`).join(' ')}`)} />
      </div>
    </>
  );
}

function KmsLab({ done, record, cards, x }) {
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
      {x && !x.binaries?.Xmodesetting && <p className="warn" data-testid="kms-missing">Xmodesetting is not installed on this computer{x.vendor ? `, which runs ${x.vendor} ${release(x)}` : ''}. It is new in 25.3, so the command fails until you install that version.</p>}
      <p className="warn">Run this from a text console (Ctrl+Alt+F3), not inside your desktop. It takes over the display.</p>
      <div className="row">
        <Copy text={plan.command} label="Copy command" onDone={() => done('cmd')} />
        <Save onSave={() => record(`Xmodesetting: driver=${card?.driver || 'unknown'} ${plan.command}`)} />
      </div>
    </>
  );
}

// Your verdict on one program, saved as an ordinary note so that you can search for it later.
function Verdict({ name, record, said }) {
  const [asking, setAsking] = useState(false);
  const [detail, setDetail] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async (text) => { setBusy(true); await record(L.verdictNote(name, text)); setBusy(false); setAsking(false); setDetail(''); };
  if (asking) {
    return (
      <form onSubmit={(e) => { e.preventDefault(); save(`has a problem${detail.trim() ? `: ${detail.trim()}` : ''}`); }}>
        <input autoFocus aria-label={`What is wrong with ${name}?`} placeholder="What went wrong? For example: menus stay blank" value={detail} onChange={(e) => setDetail(e.target.value)} />
        <button disabled={busy}>Save problem</button><button type="button" onClick={() => setAsking(false)}>Cancel</button>
      </form>
    );
  }
  return <span className="row">{said ? <>You said: <span className={said.works ? 'ok' : 'bad'}>{said.text}</span></> : `Does ${name} work?`} <button type="button" className="small" disabled={busy} onClick={() => save('works')}>It works</button> <button type="button" className="small" disabled={busy} onClick={() => setAsking(true)}>It has a problem</button></span>;
}

function UseLab({ done, probe, online, refresh, goTo, notes, record }) {
  const top = useRef(null);
  const programs = probe?.programs || [];
  const [use, setUse] = useState('window');
  const [picked, setPicked] = useState(null);
  const [typed, setTyped] = useState('');
  const [several, setSeveral] = useState([]);
  const { windows = [], used = [], log = [], tests = [], menu = [] } = probe?.xlab || {};
  const verdicts = L.verdicts(notes);
  const [all, setAll] = useState(false);
  const failedFirst = [...tests.filter((t) => t.status !== 'opened'), ...tests.filter((t) => t.status === 'opened')];
  const shown = all ? failedFirst : failedFirst.slice(0, 12);
  const untested = programs.filter((p) => !tests.some((t) => t.program === L.testLabel(p.command))).length;
  const again = tests.filter((t) => ['failed', 'empty', 'admin'].includes(t.status)).map((t) => t.command || t.program);
  const built = used.length > 0 || log.some(([, , text]) => /^(servers built|window .* is open)/.test(text));
  // scripts/xlab.sh reports what it opened; look every 3 s while this step is on screen.
  useEffect(() => {
    if (!online) return undefined;
    refresh();
    const id = setInterval(() => { if (!document.hidden) refresh(); }, 3000);
    return () => clearInterval(id);
  }, [online, refresh]);
  useEffect(() => { used.forEach((k) => done(k)); }, [used.join(), done]);
  // From a test result to using the program: fill in the form and go to its command.
  const useIt = (command) => {
    setUse('window'); setTyped(command); setPicked(programs.some((p) => p.command === command) ? command : 'other');
    top.current?.scrollIntoView({ block: 'center' }); top.current?.focus({ preventScroll: true });
  };
  const choice = picked ?? programs[0]?.command ?? '';
  const program = choice === 'other' ? typed : choice;
  const [target, setTarget] = useState('');
  const copies = use === 'copyin' || use === 'copyout';
  const picks = use !== 'many' && use !== 'file' && !copies;
  const [file, setFile] = useState('');
  const command = L.useCommands(use, use === 'file' ? file : program, probe || {}, several, windows.some((w) => w.name === target) ? target : undefined);
  const stop = L.useCommands('window', '', probe || {}).replace(/ run try$/, ' stop');
  const compare = stop.replace(/ stop$/, ' compare');
  const editors = stop.replace(/ stop$/, ' test editors');
  const needs = use === 'terminal' || use === 'ssh' || use === 'menu';
  const ready = use === 'file' ? Boolean(file.trim()) : !needs || Boolean(program.trim());
  return (
    <>
      <div className="row">
        <Choice label="What do you want to do?" value={use} onChange={setUse} options={Object.fromEntries(Object.entries(L.USES).map(([k, v]) => [k, v.label]))} />
        {copies && windows.length > 1 && <Choice label="Window" value={windows.some((w) => w.name === target) ? target : windows[0].name} onChange={setTarget} options={Object.fromEntries(windows.map((w) => [w.name, w.name]))} />}
        {use === 'file' && <label>File<input aria-label="File" value={file} onChange={(e) => setFile(e.target.value)} placeholder="for example /home/you/photo.jpg" spellCheck="false" /></label>}
        {picks && (programs.length > 0
          ? <Choice label="Your program" value={choice} onChange={setPicked} options={{ ...Object.fromEntries(programs.map((p) => [p.command, p.name])), other: 'Another command' }} />
          : <label>Your program<input aria-label="Command" value={typed} onChange={(e) => { setPicked('other'); setTyped(e.target.value); }} placeholder={needs ? 'for example kate' : 'empty: picks one you have'} spellCheck="false" /></label>)}
        {picks && programs.length > 0 && choice === 'other' && <label>Command<input aria-label="Command" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="for example kate notes.txt" spellCheck="false" /></label>}
      </div>
      {use === 'menu' && program.trim() && <p className="dim">To take it out again: <code>{command.replace(/ menu /, ' menu --remove ')}</code></p>}
      {use === 'menu' && menu.length > 0 && <p data-testid="use-menu" className="ok">In your menu now: {menu.join(', ')}</p>}
      {copies && !windows.length && <p className="warn">No window is open. Open a program with “Try a program on 25.3” first.</p>}
      {!programs.length && <p className="warn">{online ? 'Your list of programs is not loaded. Run python3 scripts/host_probe.py in the repository folder, or type a command.' : 'Connect the backend to choose from the programs on this computer. '}{!online && <button type="button" className="small" onClick={goTo}>Go to Backend</button>}</p>}
      <p>{L.USES[use].why}</p>
      {use === 'many' && programs.length > 0 && <fieldset><legend>Programs to test ({several.length || 'the next 6 that were not tested yet'})</legend>
        <div className="row pick">{programs.map((p) => <label key={p.command} className="check"><input type="checkbox" checked={several.includes(p.command)}
          onChange={(e) => setSeveral(e.target.checked ? [...several, p.command] : several.filter((c) => c !== p.command))} />{p.name}</label>)}</div>
        <p className="dim">Settings and log-out entries are left out, because they control your own desktop.</p>
      </fieldset>}
      <ol className="how">
        <li>{use === 'ssh' ? 'Paste this into a terminal on the other computer:' : `Paste this into a terminal${probe?.repo ? '' : ', in the repository folder'}:`}
          <pre className="wrap" data-testid="use-command" ref={top} tabIndex={-1}>{ready ? command : use === 'file' ? 'Type the path of a file first.' : 'Choose or type a program first.'}</pre>
          {ready && <Copy text={command} label="Copy command to run" />}</li>
        {!built && <li>The first time, wait while it builds the 25.3.0 servers. That happens once and takes 2 to 20 minutes, depending on your connection.</li>}
        <li>What you should see: {L.USES[use].see}</li>
      </ol>
      <div data-testid="use-status" role="status">
        {windows.length > 0 ? <>
          <p className="ok">Running now on XLibre 25.3.0:</p>
          <ul>{windows.map((w) => <li key={w.name}><strong>{w.name}</strong>: {w.title.replaceAll('|', ', ') || 'no program open'} <span className="dim">(display :{w.display})</span>{(w.program || w.title) && <Verdict key={w.program || w.title} name={w.program || w.title} record={record} said={verdicts.find((v) => v.name === (w.program || w.title))} />}</li>)}</ul>
          <p>To close them: <code>{stop}</code> <Copy text={stop} label="Copy stop" /> <span className="dim">A program with unsaved work asks you first.</span></p>
        </> : <p className="dim">{online ? 'Nothing is running yet. This page notices within a few seconds when a window opens.' : 'With the backend connected, this page shows what is running.'}</p>}
      </div>
      {tests.length > 0 && <div data-testid="use-tests"><p>Tested on XLibre 25.3.0: {tests.filter((t) => t.status === 'opened').length} of {tests.length} opened. Look at the pictures and say whether they are right.{programs.length > 0 && ` Not tested yet: ${untested} of the ${programs.length} programs in your menus.`}</p>
        <ul className="cards">{shown.map((t) => <li key={t.program}>
          {t.picture ? <img src={t.picture} alt={`${t.program} on XLibre 25.3.0`} /> : <div className="none">No picture</div>}
          <div><strong>{t.program}</strong> <span className={L.TESTED[t.status]?.[0]}>{L.TESTED[t.status]?.[1] || t.status}{t.status === 'opened' ? ` in ${t.seconds} s` : ''}</span></div>
          <small>{t.text}{t.needs && `. It crashed without ${t.needs}, so xlab.sh now adds that by itself.`}</small>
          {L.KEYS[t.keys] && <div className={L.KEYS[t.keys][0]}>{L.KEYS[t.keys][1]}.</div>}
          {L.CAUSES[t.cause] && <div className={L.CAUSES[t.cause][0]}>{L.CAUSES[t.cause][1]}.</div>}
          {['opened', 'admin'].includes(t.status) && <div><button type="button" className="small" aria-label={`Use ${t.program} on 25.3`} onClick={() => useIt(t.command || t.program)}>Use it</button></div>}
          {t.status === 'opened' && <Verdict name={t.program} record={record} said={verdicts.find((v) => v.name === t.program)} />}
        </li>)}</ul>
        <div className="row">{tests.length > 12 && <button type="button" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${tests.length}`}</button>}<Copy text={L.testReport(failedFirst, verdicts)} label="Copy results as text" /></div>
        {again.length > 0 && <p>To test the {again.length === 1 ? 'one' : again.length} that failed again: <Copy text={L.useCommands('many', '', probe || {}, again)} label="Copy command for the failed ones" /></p>}
        {tests.some((t) => !t.cause && (['failed', 'empty'].includes(t.status) || t.needs)) && <p data-testid="use-compare">Is 25.3.0 to blame? This opens them on your own desktop for a moment, to compare: <Copy text={compare} label="Copy command to compare" /></p>}
        {!tests.some((t) => ['saves', 'lost'].includes(t.keys)) && <p data-testid="use-editors">Does typing and saving work? This types a sentence in each of your text editors, in a file made for it, and checks the saved file: <Copy text={editors} label="Copy command to test editors" /></p>}</div>}
      {verdicts.length > 0 && <div data-testid="use-verdicts"><p>Your results so far:</p>
        <ul>{verdicts.map((v) => <li key={v.name}><strong>{v.name}</strong> <span className={v.works ? 'ok' : 'bad'}>{v.text}</span> <span className="dim">{new Date(v.when).toLocaleDateString()}</span></li>)}</ul></div>}
      {log.length > 0 && <details open={log[log.length - 1][1] === 'FAILURE' || undefined}><summary>What happened, newest first</summary>
        <ul className="log" data-testid="use-log">{[...log].reverse().map(([when, status, text], i) => <li key={`${when}${i}`}><time dateTime={when}>{new Date(when).toLocaleTimeString()}</time> <span className={{ SUCCESS: 'ok', FAILURE: 'bad' }[status]}>{{ SUCCESS: 'Done', FAILURE: 'Failed' }[status] || 'Info'}</span> {text}</li>)}</ul>
        <Copy text={log.map((line) => line.join('  ')).join('\n')} label="Copy log" /></details>}
      <details><summary>What this does and does not do</summary>
        <ul>
          <li>Your programs run as you, with your files and settings. Only the X server is different.</li>
          <li>Chrome and others may ask to unlock your login keyring, because each window has its own message bus. Type your login password in that box, or press Cancel to go on without saved passwords.</li>
          <li>GParted and other system tools ask for the administrator password in a box on your desktop, and a test waits up to 5 minutes for it. They then change your real disks and settings, also from a window here. After GParted, <code>xlab.sh leftovers</code> checks that it has undone its temporary changes.</li>
          <li>Programs that need a terminal, such as htop, get one inside the window.</li>
          <li>Links and sign-in pages open in the browser on your desktop.</li>
          <li>It separates windows, keys and clipboards. It is not a sandbox for malware.</li>
          <li>3D works (OpenGL 4.5) but is drawn by the processor, so Blender, games and video are slow.</li>
          {probe?.x?.present?.syncobj && <li>Explicit sync needs nothing from here: your own {probe.x.vendor} {release(probe.x)} already offers it to programs.</li>}
          <li>Xnamespace is not used, because GTK programs crash in it on 25.3.0. Xmodesetting takes over the whole display, so it needs 25.3 installed.</li>
        </ul>
      </details>
    </>
  );
}

// Shown while the site cannot reach this computer. The address was saved the last time it could.
function Blocked() {
  const local = load(PAGE_KEY, '');
  if (LOCAL) return null;
  return (
    <div data-testid="blocked"><p>If the backend is running, something in this browser stops the request:</p>
      <ul>
        <li>The browser asks before a site may reach your computer. Choose Allow.</li>
        <li>An ad blocker can stop it too. In uBlock Origin that is the filter list “Block Outsider Intrusion into LAN”. Turn uBlock off for this site, then press Connect.</li>
        <li>Or use your local copy, which is never blocked: {/^http:\/\/127\.0\.0\.1:\d+\/$/.test(local) ? <a href={local}>{local}</a> : <><code>docker compose port frontend 80</code> prints its address.</>}</li>
      </ul></div>
  );
}

function BackendStep({ backend, probe, connect }) {
  // On the public site, the script comes from the repository that this site belongs to, also for a fork.
  const { hostname, pathname } = window.location;
  const commands = LOCAL ? 'bash install.sh' : `bash -c "$(curl -fsSL https://raw.githubusercontent.com/${hostname.split('.')[0]}/${pathname.split('/')[1]}/main/install.sh)"`;
  return (
    <>
      <p>{LOCAL ? 'Run this in the repository folder.' : 'Run this in a terminal on your Linux computer.'} It needs Docker, never uses sudo, and says what is missing. Run it again to update.</p>
      <pre>{commands}</pre>
      <div className="row"><Copy text={commands} label="Copy install command" /><button type="button" onClick={connect}>Connect now</button></div>
      <p className={backend.online ? 'ok' : 'warn'}>{backend.online ? 'Connected.' : `Not connected${backend.error ? `: ${backend.error}` : ''}.`}</p>
      {!backend.online && <Blocked />}
      {probe && <pre data-testid="probe">{JSON.stringify(probe, (k, v) => (k === 'picture' && v ? `${v.length} characters` : v), 2)}</pre>}
    </>
  );
}

function NotesStep({ notes, online, record, remove, done, saving }) {
  const latest = useRef(null);
  latest.current = { notes, online };
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [found, setFound] = useState(null);
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState('');
  const writing = useRef(false);
  const listed = found ? found.items : notes;
  const junk = notes.filter(isTestNote);
  const erase = async (items, question) => {
    if (!await sure(`${question} This cannot be undone.`)) return;
    try {
      for (const [i, n] of items.entries()) {
        setBusy(`Deleting ${i + 1} of ${items.length}.`);
        await remove(n);
        setFound((f) => f && { ...f, items: f.items.filter((k) => k.id !== n.id) });
      }
      setBusy('');
    } catch (e) { setBusy(`Stopped: ${e.message}`); }
  };
  const save = async (e) => {
    e.preventDefault();
    if (!text.trim() || writing.current) return; // a second click during a slow save would store the note twice
    writing.current = true;
    setBusy('Saving.');
    await record(text.trim());
    setText('');
    setBusy('');
    writing.current = false;
  };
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
      {busy && <p className="warn" role="status">{busy}</p>}
      {junk.length > 0 && !busy && <p>{junk.length} of these were left by this project's own tests. <button type="button" className="small" onClick={() => erase(junk, `Delete ${junk.length} test notes?`)}>Delete test notes</button></p>}
      <ul className="notes">{(all ? listed : listed.slice(0, 20)).map((n) => (
        <li key={n.id}><button type="button" className="small" aria-label={`Delete note: ${n.note}`} onClick={() => erase([n], `Delete "${n.note.slice(0, 60)}"?`)}>Delete</button>
          {n.note}<small>{new Date(n.created_at).toLocaleString()}{unsent(n) ? ', not sent yet' : ''}</small></li>))}
      </ul>
      {listed.length > 20 && <button type="button" onClick={() => setAll(!all)}>{all ? 'Show the newest 20' : `Show all ${listed.length}`}</button>}
    </>
  );
}

export default function App() {
  const [tour, setTour] = useState(() => load(TOUR_KEY, { step: 0, done: load('xlibre_25_3_tour_v2', {}).done || {} }));
  const [notes, setNotes] = useState(() => load(NOTES_KEY, []));
  const [backend, setBackend] = useState({ online: false, phase: 'checking', tries: 0 });
  const [probe, setProbe] = useState(null);
  const [checks, setChecks] = useState(null);
  const [live, setLive] = useState(false); // the desk works directly
  const [learn, setLearn] = useState(null); // the steps: open until the desk works, or as you left them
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
      const { items: known } = await api('/api/checkpoints?limit=500');
      const has = (n) => known.some((k) => k.note === n.note && Math.abs(Date.parse(k.created_at) - Date.parse(n.created_at)) < 120000);
      for (const n of load(NOTES_KEY, []).filter(unsent).reverse()) {
        if (!has(n)) await postNote(n.note);
        store(NOTES_KEY, load(NOTES_KEY, []).filter((x) => x.id !== n.id));
        setNotes((prev) => prev.filter((x) => x.id !== n.id));
      }
      const { items } = await api('/api/checkpoints?limit=500');
      setNotes((prev) => [...prev.filter(unsent), ...items]); // keep one written during this sync
      setBackend({ ...health, online: true, phase: 'online', tries: 0 });
      mark('backend.online');
      try {
        const host = await api('/api/host/probe');
        if (host.page) store(PAGE_KEY, host.page);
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

  const refresh = useCallback(async () => {
    // Same answer, same object: React then has nothing to redraw.
    try { const host = await api('/api/host/probe'); if (host.probed_at) setProbe((old) => (JSON.stringify(old) === JSON.stringify(host) ? old : host)); } catch { /* the header shows a lost backend */ }
  }, []);
  const saveNote = async (note) => {
    let item = { id: `local-${Date.now()}`, note, created_at: new Date().toISOString(), pending: true };
    if (backend.online) try { item = await postNote(note); } catch (e) { setBackend({ online: false, phase: 'offline', retry: true, tries: 0, error: e.message }); }
    setNotes((prev) => [item, ...prev]);
    mark('notes.save');
  };
  const remove = async (n) => {
    if (!unsent(n)) await api(`/api/checkpoints/${n.id}`, { method: 'DELETE', timeout: 15000 });
    setNotes((prev) => prev.filter((k) => k.id !== n.id));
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
  // After the last step, go back to whatever was skipped.
  const after = STEPS.findIndex((s, i) => i > tour.step && !stepDone(s));
  const next = after >= 0 ? after : STEPS.findIndex((s, i) => i !== tour.step && !stepDone(s));
  const todo = Object.keys(step.tasks).find((t) => !taskDone(step, t));
  const cards = probe?.cards || [];
  const goTo = (i) => setTour((t) => ({ ...t, step: i }));
  return (
    <main>
      <style>{CSS}</style>
      <NewVersion />
      <header className={live ? 'slim' : ''}>
        <h1>XLibre 25.3 Guided Explainer</h1>
        {!live && <p>XLibre 25.3.0 is a beta. Use it with your own programs, and see how its four new graphics features work, before you put it on your desktop.</p>}
        <p className="dim" data-testid="status">
          Backend: <strong className={backend.online ? 'ok' : 'warn'}>{STATUS[backend.phase]}</strong>
          {!backend.online && backend.phase !== 'checking' && <> <button type="button" onClick={connect}>Connect</button></>}
          {probe && <> · Your X server: <strong>{probe.x.vendor || 'not detected'} {release(probe.x)}</strong> · Graphics: <strong>{cards.map((c) => c.driver).join(', ') || 'none found'}</strong></>}
        </p>
      </header>
      <Desk probe={probe} onLive={setLive} />
      <details className="learn" open={learn ?? !live} onToggle={(e) => { if (e.currentTarget.open !== (learn ?? !live)) setLearn(e.currentTarget.open); }}>
        <summary>Learn and test XLibre 25.3.0: guided steps, labs and self-check ({finished} of {STEPS.length} done)</summary>
      <nav aria-label="Steps">{STEPS.map((s, i) => (
        <button key={s.id} type="button" aria-current={i === tour.step ? 'step' : undefined} onClick={() => goTo(i)}>{stepDone(s) ? '✓' : i + 1} {s.title}</button>))}
      </nav>
      <section>
        <h2>{step.title}</h2>
        <p>{step.goal}</p>
        <ul className="tasks">{Object.entries(step.tasks).map(([t, label]) => <li key={t} className={taskDone(step, t) ? 'ok' : ''}>{taskDone(step, t) ? '✓' : '○'} {label}{t === todo && <> <button type="button" className="small" onClick={() => show(`${step.id}.${t}`)}>Show me</button></>}</li>)}</ul>
        {step.id === 'use' && <UseLab done={done} probe={probe} online={backend.online} refresh={refresh} notes={notes} record={record} goTo={() => goTo(STEPS.findIndex((s) => s.id === 'backend'))} />}
        {step.id === 'sync' && <SyncLab done={done} record={record} card={cards[0]} x={probe?.x} />}
        {step.id === 'sixel' && <SixelLab done={done} record={record} />}
        {step.id === 'ns' && <NamespaceLab done={done} record={record} />}
        {step.id === 'kms' && <KmsLab done={done} record={record} cards={cards} x={probe?.x} />}
        {step.id === 'backend' && <BackendStep backend={backend} probe={probe} connect={connect} />}
        {step.id === 'notes' && <NotesStep notes={notes} online={backend.online} record={record} remove={remove} done={done} saving={saving} />}
        <div className="row end">
          <span>{finished === STEPS.length ? 'All steps complete' : `${finished} of ${STEPS.length} steps complete`}</span>
          {next >= 0 && <button type="button" className="primary" onClick={() => goTo(next)}>{next < tour.step ? 'Go back to' : stepDone(step) ? 'Next' : 'Skip to'}: {STEPS[next].title}</button>}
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
      </details>
    </main>
  );
}

const CSS = `
main{max-width:980px;margin:0 auto;padding:1.5rem 1rem;line-height:1.5}main:has(.desk.live){max-width:1240px}.learn>summary{cursor:pointer;padding:.6rem .2rem;color:#cbd5e1}
h1{margin:0;font-size:1.7rem}h2{margin:0;font-size:1.25rem}
section{background:#111827;border-radius:10px;padding:1.1rem;margin:1rem 0}
.row{display:flex;flex-wrap:wrap;gap:.8rem 1.2rem;align-items:center;margin:.8rem 0}.end{justify-content:flex-end}
label{display:grid;gap:.25rem;font-size:.92rem}.check{display:flex;align-items:center;gap:.4rem}
button,select,input{font:inherit;color:#e2e8f0;background:#1e293b;border:1px solid #64748b;border-radius:6px;padding:.4rem .7rem}
input[type=range]{padding:0;width:190px;accent-color:#38bdf8}input[type=checkbox]{width:1.1rem;height:1.1rem;accent-color:#38bdf8}
button{cursor:pointer}button:hover{background:#334155}button:disabled{opacity:.6;cursor:default}
:focus-visible,.here{outline:2px solid #fbbf24;outline-offset:2px}.here{outline-width:4px}.small{padding:.1rem .5rem;font-size:.82rem}.notes .small{float:right}
nav{display:flex;flex-wrap:wrap;gap:.5rem}nav [aria-current],.primary{background:#0369a1;border-color:#38bdf8}
form{display:flex;gap:.5rem;margin:.6rem 0}form input{flex:1;min-width:0}
pre{background:#0b101b;border-radius:6px;padding:.8rem;overflow:auto;max-height:320px;font-size:.85rem}
pre.wrap{white-space:pre-wrap;overflow-wrap:anywhere}table{width:100%;border-collapse:collapse;margin:.8rem 0;font-size:.9rem;display:block;overflow-x:auto}
th,td{text-align:left;padding:.4rem .6rem .4rem 0;border-bottom:1px solid #334155;vertical-align:top}
svg{width:100%;height:auto;color:#cbd5e1}svg text{fill:#cbd5e1;font-size:12px}
canvas{max-width:100%;border-radius:4px;image-rendering:pixelated}figure{margin:0}figcaption,.dim,small{color:#a3b1c6;font-size:.88rem}
.tasks,.notes{list-style:none;padding:0}.notes li{padding:.4rem 0;border-bottom:1px solid #334155}.notes small{display:block}
.log{list-style:none;padding:0;font-size:.88rem;overflow-wrap:anywhere}.log time{color:#a3b1c6}.cards{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:.8rem}.cards li{background:#0b101b;border-radius:6px;padding:.6rem;overflow-wrap:anywhere}.cards img,.none{width:100%;height:130px;object-fit:contain;background:#1e293b;border-radius:4px}.none{display:grid;place-items:center;color:#a3b1c6}.cards .row{gap:.4rem;margin:.4rem 0 0}fieldset{border:1px solid #334155;border-radius:6px}.pick{max-height:190px;overflow:auto}.update{background:#0369a1;border-radius:6px;padding:.6rem .8rem}.how li{margin:.6rem 0}
.desk{border:1px solid #38bdf8;padding:0 1.1rem 1.1rem;background:linear-gradient(180deg,#12233d,#111827 45%)}.desk h3{margin:0;font-size:1rem}.desk .bar{justify-content:space-between;margin:0}.desk>.bar{padding:.8rem 0}.desk .said:empty{display:none}.said{overflow-wrap:anywhere;color:#fde68a}
.two{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:1.4rem}@media(max-width:760px){.two{grid-template-columns:minmax(0,1fr)}}.two select,.two label input{max-width:100%;min-width:0}.two .row{gap:.6rem .8rem}.two label input{width:8rem}
.groups{gap:.35rem;margin-top:.5rem}.groups button small{opacity:.75;margin-left:.15rem}.groups [aria-pressed=true]{background:#0369a1;border-color:#38bdf8}.groups [aria-pressed=true] small{color:inherit;opacity:1}
.tabs [aria-pressed=true]{background:#0369a1;border-color:#38bdf8}.items{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:.5rem;max-height:max(330px,calc(100vh - 560px));overflow:auto;padding:4px;margin:.5rem 0}.slim{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:.2rem 1.4rem;margin-bottom:.6rem}.slim h1{font-size:1.25rem;margin:0}.slim p{margin:0}.slim button{padding:.1rem .5rem;font-size:.82rem}.live>.bar{padding:.5rem 0 0}.live>.bar h2{font-size:1rem;margin:0}.live>.row.nodes{margin:.6rem 0}.items small,.jobs small{display:block;font-size:.78rem;overflow-wrap:anywhere}small.ok{color:#4ade80}small.bad{color:#f87171}small.warn{color:#fbbf24}
.tile{display:flex}.tile>button:first-child{flex:1;min-width:0;display:flex;align-items:center;gap:.5rem;text-align:left;overflow-wrap:anywhere;border-radius:6px 0 0 6px}.tile span{min-width:0}.star{padding:.4rem .5rem;border-left:0;border-radius:0 6px 6px 0;color:#94a3b8}.star[aria-pressed=true]{color:#fbbf24}.desk img,.letter{flex:none;width:24px;height:24px}.letter{display:inline-grid;place-items:center;border-radius:5px;background:#334155;font-size:.8rem}
.find{display:block;position:relative;margin:0}.find input{width:100%;box-sizing:border-box;font-size:1.1rem;padding:.7rem .9rem;border-color:#38bdf8;background:#0b101b}.find ul{position:absolute;z-index:5;left:0;right:0;margin:.2rem 0 0;padding:.3rem;list-style:none;background:#0b101b;border:1px solid #38bdf8;border-radius:8px;box-shadow:0 12px 30px #000a}.find li{display:flex;align-items:center;gap:.6rem;padding:.45rem .6rem;border-radius:5px;cursor:pointer}.find li>span:not(.letter){flex:1;min-width:0;overflow-wrap:anywhere}.find [aria-selected=true]{background:#0369a1}.find [aria-selected=true] small{color:#e2e8f0}
.network{border:1px solid #334155;border-radius:8px;padding:.8rem 1rem;margin:.8rem 0}.network h3{margin-top:0}.network ul{padding-left:0;list-style:none;margin:.4rem 0}.network .netnode{border-top:1px solid #334155;padding:.6rem 0}.network h4{margin:.2rem 0 .5rem}.network .lanes{display:grid;grid-template-columns:minmax(9rem,15rem) minmax(8rem,1fr) minmax(8rem,19rem);gap:.45rem .9rem;align-items:center;font-size:.88rem}.network .lane{width:100%;height:30px;background:#0f172a;border-radius:3px;display:block}.network .way,.network .num{overflow-wrap:anywhere;line-height:1.3}.network .num{min-height:1.3em}.network .head{cursor:pointer}.network .head:hover .fold{text-decoration:underline}.network .row>.tools{margin-left:auto}.network .axis{display:flex;justify-content:space-between;font-size:.78rem;color:#94a3b8;gap:.5rem}.network .legend{display:flex;gap:1rem;flex-wrap:wrap;font-size:.82rem;color:#cbd5e1}.network .legend i{display:inline-block;width:.75rem;height:.75rem;margin-right:.35rem;border-radius:2px;vertical-align:-1px}.network .legend .line{height:3px;background:#7dd3fc;vertical-align:3px}.netcards>li{margin:.45rem 0;padding:.35rem .6rem;background:#0f172a;border-radius:6px}.netcards p{margin:.2rem 0}.netcards .top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:.2rem 1rem}.ladder{display:flex;flex-wrap:wrap;gap:.35rem;padding:0;margin:.3rem 0;list-style:none}.ladder li{border:1px solid currentColor;border-radius:999px;padding:.1rem .65rem;font-size:.82rem}@media(max-width:640px){.network .lanes{grid-template-columns:1fr}}
.ways p{margin:.5rem 0}.network summary{cursor:pointer}.network .head{align-items:center}.network .head h4{margin:0}.network .fold{background:none;border-color:transparent;padding:.2rem .3rem;font-weight:700;text-align:left}.network .head+.lanes{margin-top:.6rem}.network .rest{grid-column:1/-1;margin:.1rem 0}.said-by{display:inline}.said-by summary{display:inline-block}.said-by code{overflow-wrap:anywhere}.needs{display:flex;flex-wrap:wrap;gap:.3rem 1rem;align-items:center;justify-content:space-between;margin:0 0 .8rem}.viewtabs{gap:.3rem;margin:1rem 0 .8rem;border-bottom:1px solid #334155}.viewtabs [role=tab]{border:0;border-bottom:3px solid transparent;border-radius:6px 6px 0 0;background:none}.viewtabs [role=tab]:hover{background:#1e293b}.viewtabs [aria-selected=true]{border-bottom-color:#38bdf8;color:#fff;font-weight:600}.menu{position:relative}.menu summary{cursor:pointer;font-size:.82rem;padding:.1rem .5rem;border:1px solid #64748b;border-radius:6px;background:#1e293b}.menu>span{position:absolute;right:0;z-index:4;display:grid;gap:.4rem;min-width:12rem;padding:.5rem;margin-top:.2rem;background:#0b101b;border:1px solid #64748b;border-radius:8px}.ways q{display:block;overflow-wrap:anywhere;opacity:.85}
.nodes button{display:flex;align-items:center;gap:.5rem}.nodes button:disabled{opacity:.5;cursor:not-allowed}.nodes strong{min-width:9.5rem}.nodes [aria-pressed=true]{background:#0369a1;border-color:#38bdf8}.nodes small{color:inherit;opacity:.85}.dot{width:.7rem;height:.7rem;border-radius:50%;background:currentColor;flex:none}.dot.dim{color:#94a3b8}.far{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center;justify-content:space-between;margin:0 0 .8rem;padding:.5rem .8rem;background:#0b101b;border-radius:8px}.jobs pre{margin:.3rem 0;max-height:220px}.screen{margin:0 0 .8rem;padding:.6rem;background:#0b101b;border-radius:8px}.screen canvas{display:block;width:100%;height:auto;margin-top:.5rem;image-rendering:auto;touch-action:none;outline-offset:2px}.screen canvas.using{outline:2px solid #4ade80}.screen:fullscreen{display:flex;flex-direction:column}.screen:fullscreen canvas{flex:1;min-height:0;width:auto;max-width:100%;margin:.5rem auto 0;object-fit:contain}.copy{display:flex;flex-wrap:wrap;gap:.6rem;align-items:end;margin:0 0 .8rem}.copy small{flex-basis:100%}.manager{margin:0 0 .8rem;padding:.6rem .8rem;background:#0b101b;border-radius:8px}.manager>*{margin:.4rem 0}.manager input:not([type=checkbox]){flex:1;min-width:14rem}.manager .pick{display:flex;gap:.5rem;align-items:center}.picks{background:#12304a;border-radius:6px;padding:.4rem .6rem}.manager [aria-pressed=true]{background:#0369a1;border-color:#38bdf8}.whole{display:flex;flex-direction:column;gap:.3rem}.whole>div{display:grid;grid-template-columns:6.4rem repeat(3,minmax(0,1fr));gap:.3rem 1rem;align-items:center}.whole>div>span{display:flex;gap:.5rem;align-items:center;font-size:.88rem;line-height:1.25}.whole b{font-weight:400}.whole>div>small,.whole>div>.warn{grid-column:2/-1}.manager .whole svg{width:84px}@media(max-width:700px){.whole>div{grid-template-columns:minmax(0,1fr)}.whole>div>small,.whole>div>.warn{grid-column:1}}.manager svg{width:120px;height:30px;color:#38bdf8;background:#111a2e;border-radius:4px;flex:none}.manager .more svg{background:#0b101b}.manager .more .row{margin:.4rem 0}.wide{overflow-x:auto}.manager table{display:table;width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}.manager th,.manager td{text-align:right;padding:.15rem .5rem;border-bottom:1px solid #1e293b;white-space:nowrap;vertical-align:middle}.manager td:first-child{width:60%}.manager th:first-child,.manager td:first-child,.manager th:last-child,.manager td:last-child{text-align:left}.manager th button,.manager td .title{background:none;border:0;padding:.2rem 0;color:inherit;font-weight:inherit;text-align:left}.manager td .title{max-width:26rem;overflow:hidden;text-overflow:ellipsis}.manager tr.active{background:#12304a}.manager .more td{white-space:normal;background:#111a2e}.manager .more code{overflow-wrap:anywhere}.manager h4{margin:.8rem 0 .3rem;font-size:.92rem}.views{display:inline-flex;gap:.3rem;padding:0 .3rem;border:solid #475569;border-width:0 1px}.city,.over{position:relative;overflow:hidden}.city canvas{display:block;image-rendering:auto;border-radius:8px;background:linear-gradient(#0f1a30,#0b101b)}.on3d,.tip{position:absolute;top:0;left:0;pointer-events:none;font-size:.78rem;white-space:nowrap}.on3d{padding:0 .3rem;border-radius:4px;background:#0b101bcc}.on3d.strong{font-weight:600;font-size:.85rem}.tip{z-index:3;padding:.35rem .6rem;border:1px solid #475569;border-radius:6px;background:#0b101bf2;max-width:30rem}.over .tip{left:auto}.keys i,.tip i{display:inline-block;width:.7rem;height:.7rem;border-radius:2px;margin:0 .3rem 0 .6rem}.keys i.line,.tip i.line{height:2px;vertical-align:middle}.tip i{margin:0 .1rem}.manager svg.time{width:100%;height:auto;background:none;color:#cbd5e1;cursor:crosshair;touch-action:pan-y;user-select:none}.manager input[type=range]{padding:0}.manager .more{background:#111a2e;border-radius:6px;padding:.2rem .8rem .6rem}.bars{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:.1rem 1.6rem}.bars li{display:grid;grid-template-columns:minmax(0,11rem) 1fr auto 3.4rem;gap:.6rem;align-items:center;font-variant-numeric:tabular-nums}.bars .title{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.bars .bar{display:block;height:10px}.bars .bar i{display:block;height:100%;min-width:2px;background:#338ced;border-radius:0 4px 4px 0}.bars li>:last-child{text-align:right;grid-column:4}.said-list{margin:.4rem 0}.said-list li{padding:.4rem 0;border-bottom:1px solid #1e293b}.said-list .bar{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.2rem .8rem}.said-list pre{margin:.25rem 0 0;padding:.35rem .6rem;max-height:220px;background:#111a2e}.more .said-list pre{background:#0b101b}.manager svg.links{cursor:default}.manager svg.spread{width:192px;height:24px;background:#111a2e}.said-list .bar:has(.spread){display:grid;grid-template-columns:minmax(0,1fr) 192px 15.5rem;align-items:center}.said-list .bar:has(.spread) .tools{justify-self:end}@media(max-width:800px){.said-list .bar:has(.spread){grid-template-columns:minmax(0,1fr)}.said-list .bar:has(.spread) .tools{justify-self:start}}.said-list pre+pre{margin-top:.15rem}.service{margin:.4rem 0;padding:.2rem .8rem .5rem;border-left:3px solid #38bdf8}.service code{overflow-wrap:anywhere}.service pre{max-height:320px}.loops{overflow-wrap:anywhere}.links .box[tabindex="0"],.links g path{cursor:pointer}.both{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:0 1.4rem}dialog{max-width:32rem;background:#111a2e;color:#e2e8f0;border:1px solid #38bdf8;border-radius:10px;padding:1rem 1.2rem}dialog::backdrop{background:#000a}
.screen .note{min-height:2rem;display:flex;align-items:center;margin-top:.3rem}.screen .note p,.screen .rate{margin:0}.screen .rate{min-height:1.4em;margin-top:.4rem;font-size:.82rem;font-weight:600}
.screen:fullscreen{display:block;padding:0;margin:0;border-radius:0;background:#000;overflow:hidden}
.screen:fullscreen canvas{position:absolute;inset:0;width:100%;height:100%;margin:0;border-radius:0;outline:0}
.screen:fullscreen :is(.above,.note,.rate){position:absolute;z-index:2;left:50%;transform:translateX(-50%);width:max-content;max-width:96vw;min-height:0;margin:0;padding:.4rem .8rem;background:#0b101bf0;border:1px solid #64748b;border-radius:8px}
.screen:fullscreen .above{top:.4rem}.screen:fullscreen .note{top:3.6rem}.screen:fullscreen .rate{bottom:.4rem}.screen:fullscreen :is(.away,.note:empty,.rate:empty){display:none}
.stalls{margin:.4rem 0;padding:.3rem .7rem;border-left:3px solid #64748b}.stalls:has(.warn){border-color:#f59e0b}.stalls h4{margin:.6rem 0 .2rem}.stalls p{margin:.3rem 0}.stalls select,.more select{padding:.2rem .4rem}
.screen .why{margin:.5rem 0 0}.screen .why pre{margin:.3rem 0 0;max-height:24rem;overflow:auto}
.screen .pull{position:absolute;z-index:2;top:0;left:50%;transform:translateX(-50%);padding:0 1.6rem;line-height:1.1rem;font-size:.8rem;border-radius:0 0 8px 8px;opacity:.55}.screen .pull:is(:hover,:focus-visible){opacity:1}
.place select,.place input{max-width:100%}.place input{width:7rem}.place>.dim{align-self:end;padding-bottom:.4rem}kbd{border:1px solid #64748b;border-radius:4px;padding:0 .35rem;font-size:.8rem;background:#0b101b}.pins button{display:flex;align-items:center;gap:.45rem}.active{border-left:3px solid #38bdf8;padding-left:.5rem!important}.title{flex:1;min-width:8rem;text-align:left;background:none;border-color:transparent;padding:.1rem .3rem;overflow-wrap:anywhere}.hidden{gap:.4rem;margin:0;padding:.4rem .6rem;border-top:1px dashed #475569}
article{border:1px solid #475569;border-radius:8px;margin:.7rem 0;overflow:hidden}article .bar{background:#1e3a5f;padding:.4rem .6rem}article ul,.jobs{list-style:none;margin:0;padding:.4rem .6rem}article li{display:flex;align-items:center;flex-wrap:wrap;justify-content:space-between;gap:.3rem .6rem;padding:.3rem 0}article li>span:first-child{overflow-wrap:anywhere}.tools{display:flex;flex-wrap:wrap;gap:.3rem}.jobs{padding:0}.jobs li{padding:.3rem 0;border-bottom:1px solid #334155}.ok{color:#4ade80}.bad{color:#f87171}.warn{color:#fbbf24}a{color:#7dd3fc}
`;
