import React, { useEffect, useRef, useState } from 'react';
import { sure } from './sure.js';

// What holds a node up: what programs had to wait for, who used it, who waited, and what to do about it. scripts/stalls.py
// looks at every process for some seconds. Who uses most is only a suspect; "Prove it" pauses the suspect for 4 s and
// measures before, meanwhile and after. After each action the same is measured again, so you see whether it helped.
const WAITS = { cpu: 'a processor', io: 'the disk', memory: 'memory' };
const NOTICE = 10; // percent of the last 10 s
export const waiting = (waits) => Object.keys(WAITS).filter((k) => (waits?.[k] || 0) >= NOTICE).map((k) => `${WAITS[k]} ${waits[k]} %`).join(', ');
const LIMITS = [['limit25', 'a quarter of a processor'], ['limit50', 'half a processor'], ['limit100', 'one processor']];
const number = (n) => (n >= 10 ? Math.round(n) : n);

export default function Stalls({ link, ask, node, called, waits, stall, sudden }) {
  const [got, setGot] = useState(null);
  const [busy, setBusy] = useState('');
  const [said, setSaid] = useState('');
  const [proof, setProof] = useState({}); // by program: what the experiment said
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const send = async (want) => (await ask(link, '/do', { node, ...want })).said;
  const look = async (before) => {
    setBusy('Looking at every process for 6 seconds…');
    try {
      const now = await send({ do: 'why' });
      if (!alive.current) return;
      setGot(now);
      if (before) {
        const change = Object.keys(WAITS).filter((k) => Math.max(before[k] || 0, now.waits[k] || 0) >= NOTICE).map((k) => `${WAITS[k]} ${before[k] || 0} % of the time before, ${now.waits[k] || 0} % now`);
        setSaid((s) => `${s} ${change.length ? `Programs waited for ${change.join('; for ')}.` : 'Programs wait for nothing now.'}`);
      }
    } catch (e) { if (alive.current) setSaid(e.message); }
    if (alive.current) setBusy('');
  };
  useEffect(() => { if (sudden && !got && !busy) look(); }, [sudden]);

  const act = async (p, action) => {
    const what = { end: 'End', restart: 'End and start again', pause: 'Pause' }[action];
    if (['end', 'restart'].includes(action) && !await sure(`${what}: ${p.name} on ${called}? Not every program asks you to save first.`)) return;
    setBusy(`${p.name}…`); setSaid('');
    const before = got?.waits;
    let ok = false;
    try { setSaid(`${(await send({ do: 'task', action, program: p.name, items: action === 'end' || action === 'restart' ? [`${p.pid}:${p.start}`] : p.items })).replace(/^[^:]*:/, `${p.name}:`)}.`); ok = true; } catch (e) { setSaid(e.message); }
    setBusy('');
    if (ok) { await new Promise((wait) => { setTimeout(wait, 1500); }); if (alive.current) await look(before); }
  };
  const prove = async (p) => {
    setBusy(`${p.name} is paused for 4 seconds, and before and after it is measured as well. That takes 12 seconds…`); setSaid('');
    try { const r = await send({ do: 'prove', program: p.name, items: p.items }); if (alive.current) setProof((old) => ({ ...old, [`${p.pid}:${p.start}`]: r })); } catch (e) { setSaid(e.message); }
    if (alive.current) setBusy('');
  };
  const wake = async () => { try { setSaid(`${called}: ${await send({ do: 'wake' })}.`); setGot((g) => ({ ...g, screen: { ...g.screen, standby: false } })); } catch (e) { setSaid(e.message); } };

  const row = (p, unit) => {
    const seen = proof[`${p.pid}:${p.start}`];
    return <li key={`${p.pid}:${p.start}`} data-testid="stall-who"><div className="bar"><span><strong>{p.name}</strong> {number(p.n).toLocaleString()} {unit}{!p.mine && <small> belongs to {p.user}</small>}{p.needed && <small> your session needs it</small>}</span>
      {p.mine && !p.needed && <span className="tools">
        <button type="button" className="small primary" disabled={Boolean(busy)} title="Pauses it for 4 seconds and measures whether the waiting stops, and comes back with it" onClick={() => prove(p)}>Prove it</button>
        <button type="button" className="small" disabled={Boolean(busy)} title="At the processor and at the disk. Going back to normal needs an administrator on most computers" onClick={() => act(p, 'slower')}>Let others go first</button>
        <select aria-label={`Limit ${p.name}`} disabled={Boolean(busy)} value="" onChange={(e) => act(p, e.target.value)}><option value="">Limit to…</option>{LIMITS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select>
        <button type="button" className="small" disabled={Boolean(busy)} onClick={() => act(p, 'pause')}>Pause</button>
        <button type="button" className="small" disabled={Boolean(busy)} onClick={() => act(p, 'restart')}>Restart</button>
        <button type="button" className="small" disabled={Boolean(busy)} onClick={() => act(p, 'end')}>End</button></span>}</div>
      {seen && <p className={seen.proven ? 'ok' : 'warn'} data-testid="stall-proof">{seen.proven ? '✔' : '·'} {seen.text}.</p>}
      {p.for?.length > 0 && <p className="dim" data-testid="stall-for">It used the disk for {p.for.map(([what, n]) => `${what} ${n} MB/s`).join(', ')}.</p>}
      {p.by && <p className="dim" data-testid="stall-by">It was started by {p.by}{p.from && `, which came from ${p.from} through ssh`}{p.as && <>, as <code>{p.as}</code></>}.{p.runs > 1 && ` ${p.runs} of it run at the same time.`}{p.from && p.from !== 'another computer' && ` So the cure is on ${p.from}.`}</p>}
      {p.asked?.length > 0 && <p className="dim" data-testid="stall-asked">Connected to it meanwhile, so perhaps it works for them: {p.asked.map(([who, n]) => `${who} (${n} of 12 looks)`).join(', ')}.</p>}
      {p.about && <p>{p.about}.</p>}
      {p.files?.length > 0 && <p className="dim">It went through {p.files.map(([file, n], i) => <React.Fragment key={file}>{i > 0 && ', '}<code>{file}</code> {n} MB/s</React.Fragment>)}.</p>}</li>;
  };

  const now = waiting(waits);
  return <section className="stalls" data-testid="stalls" aria-label={`What holds ${called} up`}>
    <div className="row bar"><span>{stall ? <span className="warn">⚠ {called}: {stall.text}{stall.who && `; ${stall.who}`}</span> : now ? <span className="warn">{called}: in the last 10 s programs waited for {now} of the time</span> : <span className="dim">{called}: programs hardly wait for anything</span>}</span>
      <span className="tools"><button type="button" className="small" disabled={Boolean(busy)} onClick={() => { setSaid(''); look(); }}>{got ? 'Look again' : 'What holds it up?'}</button>{got && <button type="button" className="small" onClick={() => { setGot(null); setSaid(''); }}>Close</button>}</span></div>
    {busy && <p role="status" className="dim">{busy}</p>}
    {said && <p role="status" data-testid="stall-said">{said}</p>}
    {got && <>
      {got.screen?.standby && <p className="warn">Its monitor is in standby. Until it is on, programs that wait for it draw about once a second, so every film there stutters. <button type="button" className="small primary" onClick={wake}>Switch it on</button></p>}
      {got.screen?.front ? <p className="warn">Another screen ({got.screen.front}) is in front of your desktop there, perhaps the login window of a lock. Sign in at that computer.</p> : got.screen?.locked && <p className="warn">Its screen is locked. Open its desktop here and type your password there.</p>}
      {got.found.map((f) => <div key={f.what} data-testid="stall">
        <h4>Programs waited for {WAITS[f.what]} in {f.share} % of {got.took} s</h4>
        {f.who.length > 0 && <><p className="dim">{{ cpu: `Who used it most (100 % is one of ${got.cores} processors)`, io: 'Who read and wrote most', memory: 'Who holds most' }[f.what]}. That makes a suspect, not a proof.</p>
          <ul className="said-list">{f.who.map((p) => row(p, f.what === 'cpu' ? '%' : f.unit))}</ul></>}
        {f.services?.length > 0 && <p>By service: {f.services.map((s) => `${s.name} ${s.read} MB/s read, ${s.wrote} MB/s written`).join('; ')}.</p>}
        {f.who.filter((p) => p.does).map((p) => <p key={p.pid}>{p.name} used it for: {p.does.map(([what, n]) => `${what} ${n} %`).join(', ')}.{p.hand && <> <span className="warn">It unpacks the film with the processor, and the graphics card there does not help.</span> {got.film ? got.film.map((line) => <React.Fragment key={line}><br />{line.trim()}</React.Fragment>) : 'What to do is in the README: “A film makes a node slow”.'}</>}</p>)}
        {f.words?.map((line) => <p key={line} className={/long:|failed/.test(line) ? 'warn' : ''}>{line}.</p>)}
        {f.what === 'io' && !f.who.length && !f.services?.length && <p>No program of yours read or wrote much. What others do is hidden from you; as an administrator, <code>sudo iotop -oPa</code> shows it.</p>}
        {f.kernel?.length > 0 && <p>Parts of the kernel that stood still for it: {f.kernel.map((k) => `${k.name} ${k.n} % of the time`).join(', ')}.</p>}
        {f.hurt.length > 0 && <p>Who waited: {f.hurt.map((p) => (f.what === 'memory' ? `${p.name} read pieces of itself from the disk again, ${p.n} times` : `${p.name} ${number(p.n)} % of the time${f.what === 'cpu' && p.n > 100 ? ' (its threads together)' : ''}${p.calls ? ` for ${p.calls}` : ''}`)).join('; ')}.</p>}</div>)}
      {!got.found.length && !got.screen?.standby && <p className="ok">✔ Nothing held it up in these {got.took} seconds. Is it slow only at times? Then look again while it is, or see “History and messages”: longer times are written down there by themselves.</p>}
      {got.limited.map((p) => <p key={p.name}>{p.about}: at most {p.most} % of one processor. <button type="button" className="small" disabled={Boolean(busy)} onClick={() => act({ ...p, name: p.about.split(',')[0] }, 'unlimit')}>No limit</button></p>)}
      {got.paused.map((p) => <p key={p.pid}>{p.name} is paused. <button type="button" className="small primary" disabled={Boolean(busy)} onClick={() => act(p, 'continue')}>Continue</button></p>)}</>}
  </section>;
}

// Where a program comes from, and repairing that: part of what the task manager shows about one program.
export function Origin({ link, ask, row, called }) {
  const [got, setGot] = useState(null);
  const [said, setSaid] = useState('');
  const look = async () => { setSaid('Checking its files…'); try { setGot((await ask(link, '/do', { do: 'about', node: row.node, items: [`${row.pid}:${row.start}`] })).said); setSaid(''); } catch (e) { setSaid(e.message); } };
  const repair = async (action) => { try { setSaid((await ask(link, '/do', { do: 'package', node: row.node, action, package: got.package })).said); } catch (e) { setSaid(e.message); } };
  return <div data-testid="origin">{!got ? <button type="button" className="small" title="Its package, whether its files are as they were installed, and whether it still runs an old version" onClick={look}>Is it damaged or out of date?</button> : <>
    <p>{got.package ? <>From the package <strong>{got.package}</strong> {got.version}.</> : <>It belongs to no package of {called}: <code>{got.exe}</code>. So it has to be brought up to date the way it was installed.</>} {got.unit && `It runs as ${got.unit}. `}
      {got.old && <span className="warn">It was updated while it ran, so it still uses its old files{got.libraries.length > 0 && ` (${got.libraries.join(', ')})`}: restart it. </span>}
      {got.damaged.length > 0 ? <span className="bad">Files that are not as they were installed: {got.damaged.join('; ')}. Install it anew. </span> : got.package && 'Its files are as they were installed.'}</p>
    {got.package && <div className="row"><button type="button" className={got.damaged.length ? 'small primary' : 'small'} onClick={() => repair('reinstall')}>Install it anew</button><button type="button" className="small" onClick={() => repair('upgrade')}>Bring it up to date</button><small>In a terminal, where the package manager asks you.</small></div>}</>}
    {said && <p role="status">{said}</p>}</div>;
}
