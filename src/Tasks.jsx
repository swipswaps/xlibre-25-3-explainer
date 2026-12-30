import React, { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react';
import { follow } from './stream.js';
import { sure } from './sure.js';
import Messages from './Messages.jsx';
import History, { SPANS } from './History.jsx';
import Links from './Links.jsx';
import Stalls, { Origin } from './Stalls.jsx';

const City = lazy(() => import('./City.jsx'));

// The task manager: what runs on this computer, on another node, or on all of them in one table. scripts/tasks.py on
// each node measures, and does what the buttons say; the first line has everything, the next ones only what changed.
// The table with the graphics card in it, its keys (s, p and the arrows), the charts and the inspector follow gputaskman.
// So do "grows" and "Compare from now". Acting on several programs, their windows and the other nodes are of this project.
// Ref: https://github.com/shanselman/gputaskman (license: MIT, see scripts/gpu_use.py)
const COLUMNS = [['cpu', 'CPU', '100 % is one processor'], ['mem', 'Memory', 'Its own memory, without what it shares with others'], ['gpu', 'GPU', 'The busiest part of the graphics card. ? means that the driver or the system does not tell'],
  ['gmem', 'GPU memory', 'Up to this much: some of it can be shared with other programs'], ['name', 'Name', '']];
const SINCE = ['since', 'Since then', 'Memory now, compared with the moment when you pressed Compare from now'];
const ENOUGH = 16; // MB. Smaller changes come and go in every program
const STATES = { R: 'running', S: 'waiting', D: 'waiting for a disk', T: 'paused', t: 'paused', Z: 'ended, not cleared away', I: 'idle' };
const MOST = 60;
const mb = (n) => (n >= 10240 ? `${(n / 1024).toFixed(0)} GB` : n >= 1024 ? `${(n / 1024).toFixed(1)} GB` : `${n} MB`);
const change = (n) => (n > 0 ? `+${mb(n)}` : n < 0 ? `−${mb(-n)}` : '');
const many = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const net = (n) => { const bits = n * 8; return bits >= 1e6 ? `${(bits / 1e6).toFixed(bits >= 1e7 ? 0 : 1)} Mbit/s` : bits >= 1000 ? `${Math.round(bits / 1000)} kbit/s` : bits >= 1 ? 'under 1 kbit/s' : 'quiet'; };
const share = (n) => (n < 0 ? '?' : `${n >= 10 ? Math.round(n) : Math.round(n * 10) / 10} %`);

const summed = (members, key) => members.reduce((s, r) => s + Math.max(0, r[key]), 0);
// The programs of one node, each with its processes.
function programs(rows) {
  const groups = new Map();
  rows.forEach((r) => { if (groups.has(r.group)) groups.get(r.group).push(r); else groups.set(r.group, [r]); });
  return [...groups].map(([pid, members]) => ({ top: members.find((r) => r.pid === pid) || members[0], pid, members }));
}

function Line({ values, label }) {
  const at = values.map((v, i) => `${(i + MOST - values.length) * (120 / (MOST - 1))},${29 - Math.max(0, Math.min(100, v)) * 0.28}`).join(' ');
  return <svg viewBox="0 0 120 30" width="120" height="30" role="img" aria-label={label}><polyline points={at} fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>;
}

export default function Tasks({ link, ask, node, nodes, screens, windows, recording }) {
  const [every, setEvery] = useState(false); // all nodes, not only the chosen one
  const [parts, setParts] = useState(false); // each process, not each program
  const [sort, setSort] = useState('cpu');
  const [up, setUp] = useState(false); // the smallest first
  const [own, setOwn] = useState(false); // only what runs as you
  const [chosen, setChosen] = useState(() => new Set());
  const [mark, setMark] = useState(null); // memory of each program at one moment, to compare with
  const [other, setOther] = useState('');
  const [words, setWords] = useState('');
  const [all, setAll] = useState(false);
  const [still, setStill] = useState(false);
  const [picked, setPicked] = useState('');
  const [said, setSaid] = useState('');
  const [busy, setBusy] = useState(false);
  const [, setTurn] = useState(0);
  const [view, setView] = useState('table'); // or city, links, or history
  const [span, setSpan] = useState(3600); // of the history, in seconds
  const [past, setPast] = useState(null); // the moment that the 3D picture shows; nothing is now
  const [then, setThen] = useState({ nodes: [], links: [] }); // what ran at that moment
  const [talk, setTalk] = useState([]); // connections between the nodes now, for the arcs
  const [playing, setPlaying] = useState(false);
  const [lately, setLately] = useState({}); // errors and warnings of each program in the last 10 minutes
  const [loops, setLoops] = useState([]); // what fails again and again in the last hour
  const [newer, setNewer] = useState(0); // grows when an error or warning has come
  const [dayAgo] = useState(() => Math.floor(Date.now() / 1000 - 86400));
  const mine = useRef({}).current;
  const seen = useRef({});
  const table = useRef(null);
  const trail = useRef({ id: '', points: [] }); // of the program that you look into
  const known = useRef(new Set()).current;
  // A node that is off stays in the picture, with what is known about it: that is when its last messages matter.
  nodes.forEach((n) => { if (['here', 'ok', 'off'].includes(n.state)) known.add(n.name); });
  const reached = nodes.filter((n) => known.has(n.name)).map((n) => (n.state === 'here' ? 'here' : n.name));
  const wanted = (every && reached.length ? reached : [node || 'here']).join();
  const called = (n) => (n === 'here' ? nodes.find((o) => o.state === 'here')?.name || 'this computer' : n);

  useEffect(() => {
    if (still) return undefined;
    const stop = new AbortController();
    const take = (now) => {
      if (!now.node) return;
      const old = seen.current[now.node] || { rows: new Map(), line: [] };
      if (now.end) { seen.current[now.node] = { ...old, rows: new Map(), end: now.end }; setTurn((n) => n + 1); return; }
      const rows = new Map(old.rows);
      now.gone.forEach((pid) => rows.delete(pid));
      now.new.forEach((row) => rows.set(row.pid, row));
      now.set.forEach((change) => { if (rows.has(change.pid)) rows.set(change.pid, { ...rows.get(change.pid), ...change }); });
      seen.current[now.node] = { rows, all: now.all, line: [...old.line, now.all].slice(-MOST) };
      setTurn((n) => n + 1);
      // Where something is said all the time, look again every 5 s, not at each word.
      if (now.said && !mine.wait) mine.wait = setTimeout(() => { mine.wait = 0; mine.told = Date.now(); setNewer((n) => n + 1); }, Math.max(0, 5000 - Date.now() + (mine.told || 0)));
    };
    (async () => {
      while (!stop.signal.aborted) {
        // Nobody looks at a hidden page, so no node needs to work for it.
        const one = new AbortController();
        const change = () => { if (document.hidden) one.abort(); };
        const end = () => one.abort();
        stop.signal.addEventListener('abort', end);
        document.addEventListener('visibilitychange', change);
        try {
          if (!document.hidden) {
            wanted.split(',').forEach((n) => { seen.current[n] = { ...(seen.current[n] || { line: [] }), rows: new Map(), end: '' }; });
            const stream = await follow(link, `/tasks?nodes=${encodeURIComponent(wanted)}`, one.signal);
            for (;;) take(await stream.line());
          }
        } catch (e) { if (!one.signal.aborted) setSaid(e.message); }
        document.removeEventListener('visibilitychange', change);
        stop.signal.removeEventListener('abort', end);
        await new Promise((ok) => { setTimeout(ok, document.hidden ? 500 : 3000); });
      }
    })();
    return () => stop.abort();
  }, [link, wanted, still]);

  useEffect(() => {
    const stop = new AbortController();
    const again = () => ask(link, `/history?ask=repeats&nodes=${encodeURIComponent(wanted)}`, undefined, stop.signal).then((r) => setLoops(r.rows.filter((l) => l.level <= 3))).catch(() => {});
    const look = () => ask(link, `/history?ask=recent&nodes=${encodeURIComponent(wanted)}`, undefined, stop.signal).then(setLately).catch(() => {}); // only marks; the history says what is wrong
    const wait = setTimeout(() => { look(); if (Date.now() - mine.asked < 30000 && mine.askedFor === wanted) return; mine.asked = Date.now(); mine.askedFor = wanted; again(); }, 600); // the history is written a moment after the page is told
    const tick = setInterval(() => { look(); again(); }, 60000);
    return () => { clearTimeout(wait); clearInterval(tick); stop.abort(); };
  }, [link, wanted, newer]);
  useEffect(() => {
    if (!past) return undefined;
    const stop = new AbortController();
    ask(link, `/history?ask=moment&nodes=${encodeURIComponent(wanted)}&end=${past}`, undefined, stop.signal).then(setThen).catch((e) => { if (!stop.signal.aborted) setSaid(e.message); });
    return () => stop.abort();
  }, [link, wanted, past]);
  useEffect(() => {
    if (view !== 'city' || past) return undefined;
    const stop = new AbortController();
    const look = () => { if (!document.hidden) ask(link, `/history?ask=links&nodes=${encodeURIComponent(wanted)}`, undefined, stop.signal).then((r) => setTalk(r.links)).catch(() => {}); }; // the towers tell when a node is lost
    look();
    const tick = setInterval(look, 4000);
    return () => { clearInterval(tick); stop.abort(); };
  }, [link, wanted, view, past]);
  useEffect(() => { // the whole time in half a minute
    if (!playing) return undefined;
    const tick = setInterval(() => setPast((at) => { const next = (at || Date.now() / 1000 - span) + span / 120; if (next < Date.now() / 1000 - 10) return next; setPlaying(false); return null; }), 250);
    return () => clearInterval(tick);
  }, [playing, span]);

  const names = wanted.split(',');
  const list = [];
  for (const n of names) {
    const rows = [...(seen.current[n]?.rows.values() || [])];
    if (parts) rows.forEach((r) => list.push({ ...r, id: `${n}:${r.pid}:${r.start}`, node: n, members: [r], since: 0 }));
    else {
      programs(rows).forEach(({ top, pid, members }) => {
        const sum = (key) => summed(members, key);
        const dark = (key) => sum(key) === 0 && members.some((r) => r[key] < 0);
        const id = `${n}:${pid}:${top.start}`;
        const mem = sum('mem');
        const before = mark?.nodes.includes(n) ? mark.held.get(id)?.mem ?? 0 : mem;
        list.push({ ...top, id, node: n, members, cpu: sum('cpu'), mem, gpu: dark('gpu') ? -1 : Math.min(100, sum('gpu')), gmem: dark('gmem') ? -1 : sum('gmem'), since: mem - before, fresh: Boolean(mark?.nodes.includes(n) && !mark.held.has(id)),
          ...(lately[n]?.find((m) => m.run === `${pid}:${top.start}`) || {}), needed: members.some((r) => r.needed), state: members.every((r) => r.state === 'T') ? 'T' : top.state });
      });
    }
  }
  const there = new Set(list.map((r) => r.id));
  const ended = mark && !parts ? [...mark.held].filter(([id, r]) => names.includes(r.node) && seen.current[r.node]?.rows.size && !there.has(id)).map(([, r]) => r) : [];
  const columns = [...COLUMNS.slice(0, 2), ...(mark && !parts ? [SINCE] : []), ...COLUMNS.slice(2)];
  const terms = words.toLowerCase().split(/\s+/).filter(Boolean);
  const fits = list.filter((r) => (!own || r.mine) && terms.every((w) => `${r.name} ${r.command} ${r.user} ${r.pid} ${called(r.node)}`.toLowerCase().includes(w)))
    .sort((a, b) => (up ? -1 : 1) * (sort === 'name' ? a.name.localeCompare(b.name) : sort === 'since' ? Math.abs(b.since) - Math.abs(a.since) : b[sort] - a[sort]) || b.mem - a.mem || a.name.localeCompare(b.name) || a.pid - b.pid);
  const shown = all || terms.length ? fits.slice(0, 500) : fits.slice(0, 15);
  const one = list.find((r) => r.id === picked);
  if (one && !shown.includes(one) && fits.includes(one)) shown.push(one); // what you look at does not slip away
  if (one) mine.one = one; // so that it can be named when it has ended
  const loading = names.filter((n) => !seen.current[n]?.all && !seen.current[n]?.end).map(called);

  if (trail.current.id !== picked) trail.current = { id: picked, points: [] };
  const now = one && seen.current[one.node]?.all;
  if (one && trail.current.last !== now) { trail.current.last = now; trail.current.points = [...trail.current.points, one].slice(-MOST); }
  const picks = list.filter((r) => chosen.has(r.id) && r.mine);
  const sortBy = (k) => { setUp(sort === k && !up); setSort(k); };
  const compare = () => {
    const held = new Map();
    names.forEach((n) => programs([...(seen.current[n]?.rows.values() || [])]).forEach(({ top, pid, members }) => held.set(`${n}:${pid}:${top.start}`, { node: n, name: top.name, mem: summed(members, 'mem') })));
    setMark({ held, nodes: names, at: new Date() }); setParts(false); setSort('since'); setUp(false);
  };
  // The windows of a program: on its own desktop, and for this computer also in the 25.3.0 screens.
  const windowsOf = (row) => {
    const pids = new Set(row.members.map((r) => r.pid));
    const mine = (from, more) => (from || []).filter((w) => w.pid && pids.has(w.pid)).map((w) => ({ ...w, more }));
    if (row.node !== 'here') return mine(nodes.find((n) => n.name === row.node)?.windows, { node: row.node });
    return [...mine(windows, { own: true }), ...screens.flatMap((s) => mine(s.windows, { screen: s.name }))];
  };
  const tell = async (want, what) => { try { await ask(link, '/do', want); setSaid(what); } catch (e) { setSaid(e.message); } };
  const window = (w, action) => tell(w.more.screen && action === 'front' ? { do: 'go', screen: w.more.screen, id: w.id } : { do: 'window', action, id: w.id, ...w.more }, action === 'close' ? `Asked “${w.title}” to close. It may ask you to save.` : `“${w.title}” is in front.`);

  // Several at once, on any nodes: each node gets one request, all at the same time.
  const actAll = async (action) => {
    const names2 = [...new Set(picks.map((r) => `${r.name} on ${called(r.node)}`))];
    const risky = picks.filter((r) => r.needed).length;
    if (['end', 'force'].includes(action) || risky) {
      const what = { end: 'End', force: 'End by force', pause: 'Pause', continue: 'Continue', slower: 'Let others go before' }[action];
      if (!await sure(`${what}: ${names2.slice(0, 12).join(', ')}${names2.length > 12 ? ` and ${names2.length - 12} more` : ''}?${risky ? ` ${risky} of them keep a session or a connection running.` : ''}${action === 'force' ? ' What is not saved is lost.' : action === 'end' ? ' Not every program asks you to save first.' : ''}`)) return;
    }
    setBusy(true); setSaid('Working…');
    const answers = await Promise.all([...new Set(picks.map((r) => r.node))].map(async (n) => {
      const items = picks.filter((r) => r.node === n).flatMap((r) => (action === 'end' ? r.members.filter((m) => m.pid === r.pid) : r.members.filter((m) => m.mine))).map((r) => `${r.pid}:${r.start}`);
      try { return `${called(n)}: ${(await ask(link, '/do', { do: 'task', node: n, action, program: picks.filter((r) => r.node === n).map((r) => r.name).join(', '), items: [...new Set(items)].slice(0, 300) })).said}`; } catch (e) { return e.message.startsWith(`${n}: `) ? e.message : `${called(n)}: ${e.message}`; }
    }));
    setSaid(answers.join('. ')); setBusy(false);
    if (['end', 'force'].includes(action)) setChosen(new Set());
  };
  const choose = (id) => setChosen((old) => { const next = new Set(old); if (!next.delete(id)) next.add(id); return next; });

  const act = async (row, action) => {
    const [name, there] = [row.name, called(row.node)];
    const danger = row.needed ? `${name} belongs to what keeps your session on ${there} running, or the connection to it. Without it all windows there can close. ` : '';
    if (action === 'end' && !await sure(`${danger}End ${name} on ${there}? Not every program asks you to save first.`)) return;
    if (action === 'restart' && !await sure(`End ${name} on ${there} and start it again? Not every program asks you to save first.`)) return;
    if (action === 'force' && !await sure(`${danger}End ${name} on ${there} by force? What is not saved is lost.`)) return;
    if (action === 'pause' && danger && !await sure(`${danger}Pause it anyway?`)) return;
    // To end a program, ask its first process, which ends the others itself. Everything else is for all of them.
    const items = (['end', 'restart'].includes(action) ? [row.members.find((r) => r.pid === row.pid)] : row.members.filter((r) => r.mine)).map((r) => `${r.pid}:${r.start}`);
    setBusy(true); setSaid(`${there}: ${name}…`);
    try { setSaid(`${there}: ${(await ask(link, '/do', { do: 'task', node: row.node, action, program: row.name, items: items.slice(0, 300) })).said}`); } catch (e) { setSaid(e.message.startsWith(`${there}: `) ? e.message : `${there}: ${e.message}`); }
    setBusy(false);
  };
  const cityNodes = names.map((n) => { const old = past && then.nodes.find((t) => t.node === n); return { id: n, text: past ? `${called(n)}: ${old ? `${share(old.cpu)} of ${old.cores} processors, ${mb(old.used)}` : 'not recorded then'}` : `${called(n)}${seen.current[n]?.all ? `: ${seen.current[n].all.cpu} % of ${seen.current[n].all.cores} processors, ${mb(seen.current[n].all.used)}` : seen.current[n]?.end ? ': no connection' : ''}` }; });
  const cityList = past ? then.nodes.flatMap((t) => t.programs.map((p) => ({ ...p, ...(t.marks.find((m) => m.run === `${p.pid}:${p.start}`) || {}), node: t.node, gpu: p.gpu ?? -1, id: `${t.node}:${p.pid}:${p.start}` }))) : list;
  const gone = view === 'city' && past && !one && cityList.find((r) => r.id === picked);
  const toProgram = (m) => { // from a message to the program that said it, if it still runs
    const row = list.find((r) => r.node === m.node && m.run === `${r.pid}:${r.start}`) || list.find((r) => r.node === m.node && m.program && r.name === m.program);
    if (!row) { setSaid(`${m.program || m.who} does not run on ${called(m.node)} any more.`); return; }
    setWords(''); setOwn(false); setPast(null); setPicked(row.id); setView('table'); setSaid('');
  };
  const key = (e) => {
    if (view !== 'table') return;
    if (e.ctrlKey || e.altKey || e.metaKey || (/^(INPUT|SELECT)$/.test(e.target.tagName) && e.target.type !== 'checkbox')) return;
    const at = shown.findIndex((r) => r.id === picked);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const next = shown[Math.max(0, Math.min(shown.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))];
      if (next) { setPicked(next.id); table.current?.querySelector(`[data-id="${CSS.escape(next.id)}"] button`)?.focus(); }
    } else if (e.key === 's') { setSort(columns[(columns.findIndex(([k]) => k === sort) + 1) % columns.length][0]); setUp(false); }
    else if (e.key === 'p') setStill(!still);
    else if (e.key === 'Delete' && picks.length && !busy) actAll('end');
    else if (e.key === 'Delete' && one?.mine && !busy) act(one, 'end');
    else return;
    e.preventDefault(); e.stopPropagation();
  };
  const engines = useMemo(() => {
    const out = {};
    one?.members.forEach((r) => Object.entries(r.engines).forEach(([k, v]) => { out[k] = Math.min(100, (out[k] || 0) + v); }));
    return Object.entries(out).map(([k, v]) => `${{ '3d': '3D', compute: 'computing', copy: 'copying', video: 'video' }[k] || k} ${share(v)}`).join(', ');
  }, [one]);

  const inspect = (r) => <>
    <p><code>{r.command || r.name}</code></p>
    <p className="dim">Process {r.pid}, {STATES[r.state] || r.state}, {many(r.members.reduce((s, m) => s + m.threads, 0), 'thread')}{r.nice ? `, priority ${r.nice > 0 ? 'lower' : 'higher'} than normal (${r.nice})` : ''}{engines && `, graphics card: ${engines}`}{r.gpu < 0 && '. Its use of the graphics card is not known: the driver does not say, or it belongs to somebody else'}</p>
    {trail.current.points.length > 1 && <p className="row"><Line values={trail.current.points.map((p) => p.cpu)} label={`Processor use of ${r.name} since you opened this`} /> CPU
      <Line values={trail.current.points.map((p) => (100 * p.mem) / Math.max(1, ...trail.current.points.map((q) => q.mem)))} label={`Memory of ${r.name} since you opened this`} /> memory, at most {mb(Math.max(...trail.current.points.map((p) => p.mem)))} since you opened this</p>}
    {windowsOf(r).map((w) => <div key={w.id} className="row" data-testid="task-window"><span>Window: {w.title}{w.hidden && ' (hidden)'}</span>
      <button type="button" className="small" onClick={() => window(w, 'front')}>To front</button><button type="button" className="small" title="The gentle way: the program can ask you to save" onClick={() => window(w, 'close')}>Close window</button></div>)}
    {r.state === 'Z' ? <p>It has ended. The program that started it has not taken note of that yet; it uses nothing any more.</p> : r.mine ? <div className="row">
      <button type="button" className="small" disabled={busy} onClick={() => act(r, 'end')}>End</button>
      <button type="button" className="small" disabled={busy} title="At once, without a chance to save" onClick={() => act(r, 'force')}>Force</button>
      {r.state === 'T' ? <button type="button" className="small primary" disabled={busy} onClick={() => act(r, 'continue')}>Continue</button> : <button type="button" className="small" disabled={busy} title="It keeps its memory and stops working until you press Continue" onClick={() => act(r, 'pause')}>Pause</button>}
      {r.nice < 10 && <button type="button" className="small" disabled={busy} title="It works when nobody else wants to. Going back needs an administrator on most computers" onClick={() => act(r, 'slower')}>Let others go first</button>}
      {r.nice > 0 && <button type="button" className="small" disabled={busy} onClick={() => act(r, 'normal')}>Normal priority</button>}
      {!r.needed && <><button type="button" className="small" disabled={busy} title="Ends it as usual, and starts it again with the same words, folder and settings" onClick={() => act(r, 'restart')}>Restart</button>
        <select aria-label="Limit" value="" disabled={busy} onChange={(e) => act(r, e.target.value)}><option value="">Limit to…</option><option value="limit25">a quarter of a processor</option><option value="limit50">half a processor</option><option value="limit100">one processor</option><option value="unlimit">no limit</option></select></>}
      {r.needed && <small className="warn">Your session on {called(r.node)} or the connection to it needs this.</small>}
      {r.program && !r.needed && <label>Open {r.program} on<select value={other} onChange={(e) => { const to = e.target.value; setOther(''); tell(to === 'here' ? { do: 'run', command: r.program, where: 'desktop' } : { do: 'run', node: to, command: r.program, where: 'theirs' }, `Starting ${r.program} on the desktop of ${called(to)}.`); }}>
        <option value="">choose a node</option>{nodes.filter((n) => n.state === 'here' || (n.state === 'ok' && n.desktop)).map((n) => <option key={n.name} value={n.state === 'here' ? 'here' : n.name}>{n.name}</option>)}</select></label>}</div>
      : <p>It belongs to {r.user}. An administrator can end it, in a terminal on {called(r.node)}: <code>sudo kill {r.pid}</code></p>}
    {r.mine && r.state !== 'Z' && <Origin key={`from ${r.id}`} link={link} ask={ask} row={r} called={called(r.node)} />}
    <h4>What it said in the last 24 hours</h4>
    <Messages key={r.id} link={link} ask={ask} names={[r.node]} called={called} start={dayAgo} newer={newer} only={mine[r.id] ||= { run: `${r.group}:${(seen.current[r.node]?.rows.get(r.group) || r).start}` }} short />
  </>;

  return <div className="manager" data-testid="desk-tasks" onKeyDown={key}>
    <div className="row bar"><span className="tools" role="group" aria-label="Of which node"><button type="button" className="small" aria-pressed={!every} onClick={() => setEvery(false)}>{called(node || 'here')}</button>
      {reached.length > 1 && <button type="button" className="small" aria-pressed={every} onClick={() => setEvery(true)}>All nodes</button>}</span>
      <span className="tools" role="group" aria-label="Show as">{[['table', 'Table'], ['city', '3D'], ['links', 'Connections'], ['history', 'History and messages']].map(([k, label]) => <button key={k} type="button" className="small" aria-pressed={view === k} onClick={() => { setView(k); if (k !== 'table') setParts(false); }}>{label}</button>)}</span>
      <span className="tools">{view === 'table' && mark && <button type="button" className="small" aria-pressed="true" onClick={() => { setMark(null); setSort('cpu'); }}>Stop comparing</button>}
      {still && <button type="button" className="small" aria-pressed="true" title="Key p" onClick={() => setStill(false)}>Go on</button>}
      {/* What is seldom changed waits in a menu. Its name says how much of it is on, so that nothing hidden changes the table unseen. */}
      <details className="menu"><summary>Options{[view === 'table' && parts, view === 'table' && own].filter(Boolean).length > 0 && ` (${[parts, own].filter(Boolean).length} on)`}</summary><span>
      {view === 'table' && <><button type="button" className="small" aria-pressed={parts} title="Not each program as one row, but each of its processes" onClick={() => setParts(!parts)}>Every process</button>
      <button type="button" className="small" aria-pressed={own} title="Only what runs as you, which is what you can control" onClick={() => setOwn(!own)}>Only mine</button>
      <button type="button" className="small" disabled={Boolean(mark)} title="Which programs take more or less memory, start or end from now on? For example before and after you open something" onClick={(e) => { e.currentTarget.closest('details').open = false; compare(); }}>Compare from now</button></>}
      <button type="button" className="small" aria-pressed={still} title="Key p" onClick={(e) => { e.currentTarget.closest('details').open = false; setStill(!still); }}>{still ? 'Go on' : 'Hold still'}</button></span></details></span></div>
    <div className="whole">{names.map((n) => {
      const { all: now, line = [], end } = seen.current[n] || {};
      const card = now?.gpu;
      const work = (g) => g?.busy ?? g?.awake ?? g?.yours;
      return <div key={n} data-testid="task-node"><strong>{called(n)}</strong>
        {end ? <span className="warn">{end}</span> : now && <><span><Line values={line.map((l) => l.cpu)} label={`Processors of ${called(n)} in the last two minutes`} /><b>CPU {now.cpu} % of {now.cores}, load {now.load}</b></span>
          <span><Line values={line.map((l) => (100 * l.used) / l.total)} label={`Memory of ${called(n)} in the last two minutes`} /><b>Memory {mb(now.used)} of {mb(now.total)}{now.swap > 100 && `, ${mb(now.swap)} swapped out`}</b></span>
          {card && <span title={card.plain ? card.why : card.busy == null && card.awake != null ? 'How much of the time the card was not asleep. It was busy for less than that.' : card.name || card.driver}>{work(card) != null && <Line values={line.map((l) => work(l.gpu) ?? 0)} label={`Graphics card of ${called(n)} in the last two minutes`} />}
            <b>GPU {card.plain ? 'has no driver: the processors draw' : card.busy != null ? `${card.busy} %` : card.awake != null ? `awake ${card.awake} %` : card.yours != null ? `at least ${card.yours} %` : card.driver}{card.mhz ? `, ${card.mhz} MHz` : ''}{card.warm ? `, ${card.warm} °C` : ''}</b></span>}</>}{card?.plain && card.why && <small>{card.why}</small>}</div>;
    })}</div>
    {names.filter((n) => seen.current[n]?.all && !seen.current[n].end).map((n) => <Stalls key={n} link={link} ask={ask} node={n} called={called(n)} waits={seen.current[n].all.waits} stall={nodes.find((o) => (n === 'here' ? o.state === 'here' : o.name === n))?.stall} />)}
    {loops.length > 0 && view !== 'history' && <p className="loops" role="status" data-testid="loops"><strong className="bad">✖ Again and again in the last hour:</strong> {loops.slice(0, 3).map((l) => `${l.unit || l.who} on ${called(l.node)} × ${l.n.toLocaleString()}`).join(', ')}{loops.length > 3 && ` and ${loops.length - 3} more`} <button type="button" className="small" onClick={() => { setSpan(3600); setView('history'); setParts(false); }}>What is it?</button></p>}
    {view === 'links' && <Links link={link} ask={ask} names={names} called={called} list={list} newer={newer} onProgram={toProgram} net={net} />}
    {view === 'history' && <History link={link} ask={ask} names={names} called={called} span={span} setSpan={setSpan} newer={newer} recording={recording} share={share} mb={mb} onProgram={toProgram} onMoment={(at) => { setPast(at); setView('city'); }} />}
    {view === 'city' && <Suspense fallback={<p className="dim">Loading the 3D view…</p>}>
      <City nodes={cityNodes} list={cityList} links={past ? then.links : talk} net={net} onLink={() => setView('links')} picked={picked} onPick={(id) => setPicked(id === picked ? '' : id)} share={share} mb={mb} />
      <div className="row" data-testid="replay"><button type="button" className="small" title="What was recorded, the whole time in half a minute" onClick={() => { if (!playing && (!past || past > Date.now() / 1000 - span / 10)) setPast(Date.now() / 1000 - span); setPlaying(!playing); }}>{playing ? 'Stop' : 'Play'}</button>
        <select aria-label="How far back" value={span} onChange={(e) => { setSpan(Number(e.target.value)); setPast(null); }}>{SPANS.map(([s, name]) => <option key={s} value={s}>last {name}</option>)}</select>
        <input type="range" aria-label="Moment" min={-span} max="0" step={Math.max(10, span / 720)} value={past ? Math.round(past - Date.now() / 1000) : 0} onChange={(e) => { setPlaying(false); setPast(Number(e.target.value) > -10 ? null : Date.now() / 1000 + Number(e.target.value)); }} />
        <strong>{past ? new Date(past * 1000).toLocaleString() : 'Now'}</strong>{past && <button type="button" className="small primary" onClick={() => { setPlaying(false); setPast(null); }}>Back to now</button>}</div>
      {one && <div className="more" data-testid="task-more"><h4>{one.name} on {called(one.node)}{past && `, now: ${share(one.cpu)}, ${mb(one.mem)}`}</h4>{inspect(one)}</div>}
      {!one && !gone && picked && mine.one?.id === picked && <p data-testid="task-more"><strong>{mine.one.name}</strong> on {called(mine.one.node)} has ended. Last seen: {share(mine.one.cpu)}, {mb(mine.one.mem)}. <code>{mine.one.command}</code></p>}
      {gone && <p data-testid="task-more"><strong>{gone.name}</strong> on {called(gone.node)} does not run any more. Then: {share(gone.cpu)}, {mb(gone.mem)}. <code>{gone.command}</code></p>}</Suspense>}
    {view === 'table' && <><div className="row"><input aria-label="Find a process" placeholder="Find: a name, user, number or part of the command" value={words} spellCheck="false" onChange={(e) => setWords(e.target.value)} />
      <span className="dim">{parts ? `${fits.length} process${fits.length === 1 ? '' : 'es'}` : many(fits.length, 'program')}. Keys in the table: <kbd>↑</kbd> <kbd>↓</kbd> <kbd>s</kbd> sorts, <kbd>p</kbd> holds still, <kbd>Del</kbd> ends.</span></div>
    {mark && <p role="status" data-testid="task-compared">Compared with {mark.at.toLocaleTimeString()}: {many(list.filter((r) => r.fresh).length, 'new program')}, {ended.length} ended{ended.length > 0 && ` (${[...new Set(ended.map((r) => `${r.name} on ${called(r.node)}`))].slice(0, 8).join(', ')}${ended.length > 8 ? ', …' : ''})`}, {list.filter((r) => !r.fresh && Math.abs(r.since) >= ENOUGH).length} changed by {ENOUGH} MB or more.</p>}
    {picks.length > 0 && <div className="row picks" role="group" aria-label="With all that are chosen" data-testid="task-picks"><strong>{picks.length} chosen{new Set(picks.map((r) => r.node)).size > 1 && ` on ${new Set(picks.map((r) => r.node)).size} nodes`}:</strong>
      {[['end', 'End'], ['force', 'Force'], ['pause', 'Pause'], ['continue', 'Continue'], ['slower', 'Let others go first']].map(([k, label]) => <button key={k} type="button" className="small" disabled={busy} onClick={() => actAll(k)}>{label}</button>)}
      <button type="button" className="small" onClick={() => setChosen(new Set())}>Choose none</button></div>}
    {loading.length > 0 && <p role="status" className="dim">Asking {loading.join(', ')}…</p>}
    <div className="wide"><table ref={table}><thead><tr><th scope="col" aria-sort={sort === 'name' ? (up ? 'descending' : 'ascending') : undefined}><button type="button" onClick={() => sortBy('name')}>Name{sort === 'name' && (up ? ' ▾' : ' ▴')}</button></th>{names.length > 1 && <th scope="col">Node</th>}
      {columns.filter(([k]) => k !== 'name').map(([k, label, why]) => <th key={k} scope="col" title={why} aria-sort={sort === k ? (up ? 'ascending' : 'descending') : undefined}><button type="button" onClick={() => sortBy(k)}>{label}{sort === k && (up ? ' ▴' : ' ▾')}</button></th>)}<th scope="col">User</th></tr></thead>
      <tbody>{shown.map((r) => <React.Fragment key={r.id}>
        <tr data-id={r.id} className={r.id === picked ? 'active' : ''}><td><span className="pick"><input type="checkbox" aria-label={`Choose ${r.name} on ${called(r.node)}`} disabled={!r.mine} title={r.mine ? 'Choose several, then act on all of them' : `It belongs to ${r.user}`} checked={chosen.has(r.id) && r.mine} onChange={() => choose(r.id)} /><button type="button" className="title" aria-expanded={r.id === picked} onClick={() => setPicked(r.id === picked ? '' : r.id)}>{r.name}{r.members.length > 1 && <small title={`${r.members.length} processes`}> × {r.members.length}</small>}{/^[TZ]$/.test(r.state) && <small className="warn"> {STATES[r.state]}</small>}{r.fresh && <small className="ok"> new</small>}{r.bad > 0 && <small className="bad" title="In the last 10 minutes. Choose the row to read them"> ✖ {r.bad.toLocaleString()}</small>}{r.odd > 0 && <small className="warn" title="Warnings in the last 10 minutes. Choose the row to read them"> ⚠ {r.odd.toLocaleString()}</small>}{Boolean(r.grew) && <small className="warn" title="It takes more memory all the time, not in one jump. If that never stops, starting it again frees the memory"> grows: +{mb(r.grew[0])} in {Math.max(1, Math.round(r.grew[1] / 60))} min</small>}</button></span></td>
          {names.length > 1 && <td>{called(r.node)}</td>}<td>{share(r.cpu)}</td><td>{mb(r.mem)}</td>{mark && !parts && <td>{change(r.since)}</td>}<td>{share(r.gpu)}</td><td>{r.gmem < 0 ? '?' : r.gmem ? mb(r.gmem) : ''}</td><td>{r.user}</td></tr>
        {r.id === picked && <tr className="more"><td colSpan={(names.length > 1 ? 7 : 6) + (mark && !parts ? 1 : 0)} data-testid="task-more">{inspect(r)}</td></tr>}</React.Fragment>)}</tbody></table></div>
    {fits.length > shown.length && !terms.length && <button type="button" className="small" onClick={() => setAll(true)}>Show all {Math.min(500, fits.length)}</button>}
    {all && !terms.length && <button type="button" className="small" onClick={() => setAll(false)}>Show the first 15</button>}</>}
    <p role="status" className="said" data-testid="task-said">{said}</p></div>;
}
