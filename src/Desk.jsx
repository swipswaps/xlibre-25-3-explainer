import React, { useCallback, useEffect, useRef, useState } from 'react';
import * as L from './labs.js';

// The control desk at the top of the page: start programs, tools and settings, and arrange what is open.
// The buttons work through scripts/control.py, a helper that you start yourself. Without it, or on the public
// site, which the helper refuses, each button copies the command that does the same.
// Its ideas come from amiwm's manual: a stack of screens, windows to front, back, hide and zoom, a menu of
// tools and a box for a command. No code was taken. Ref: https://github.com/sdomi/amiwm
const LINK = 'xlibre_25_3_control';
const LOCAL = /^(127\.0\.0\.1|localhost)$/.test(window.location.hostname);
const SIZES = ['800x600', '1100x700', '1280x720', '1600x900'];

const saved = () => { try { return JSON.parse(window.localStorage.getItem(LINK)); } catch { return null; } };
const keep = (link) => { try { if (link) window.localStorage.setItem(LINK, JSON.stringify(link)); else window.localStorage.removeItem(LINK); } catch { /* private window: works until you close it */ } };

async function ask(link, path, body) {
  let res;
  try {
    res = await fetch(`http://127.0.0.1:${link.port}${path}`, { signal: AbortSignal.timeout(15000), method: body ? 'POST' : 'GET',
      headers: { ...(link.key && { Authorization: `Bearer ${link.key}` }), ...(body && { 'Content-Type': 'application/json' }) }, body: body && JSON.stringify(body) });
  } catch { throw Object.assign(new Error('The helper does not answer.'), { gone: true }); }
  const answer = await res.json();
  if (!res.ok) throw Object.assign(new Error(answer.error), { gone: res.status === 403 });
  return answer;
}

export default function Desk({ probe }) {
  const [link, setLink] = useState(null);
  const [state, setState] = useState(null);
  const [said, setSaid] = useState('');
  const [tab, setTab] = useState('programs');
  const [find, setFind] = useState('');
  const [where, setWhere] = useState('new');
  const [name, setName] = useState('');
  const [size, setSize] = useState('1100x700');
  const [typed, setTyped] = useState('');
  const [subject, setSubject] = useState('');
  const asked = useRef(false);

  // The address holds a code that works once. Trade it for the key, and take it out of the address.
  useEffect(() => {
    if (!LOCAL || asked.current) return;
    asked.current = true;
    const code = /^#control=(\d{2,5})\.([\w-]+)$/.exec(window.location.hash);
    if (!code) { setLink(saved()); return; }
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
    ask({ port: Number(code[1]) }, '/key', { code: code[2] })
      .then(({ key }) => { const now = { port: Number(code[1]), key }; keep(now); setLink(now); })
      .catch((e) => { setLink(saved()); setSaid(e.message); });
  }, []);

  const look = useCallback(async () => {
    if (!link) return;
    try {
      const now = await ask(link, '/state');
      setState((old) => (JSON.stringify(old) === JSON.stringify(now) ? old : now)); // same answer: nothing to redraw
    } catch (e) { if (e.gone) { setState(null); setLink(null); keep(null); setSaid('The helper has ended, so buttons copy commands again.'); } }
  }, [link]);
  const busy = state?.jobs.some((j) => j.state === 'running');
  useEffect(() => {
    if (!link) return undefined;
    look();
    const id = setInterval(() => { if (!document.hidden) look(); }, busy ? 1000 : 3000);
    return () => clearInterval(id);
  }, [link, look, busy]);

  const live = Boolean(link && state);
  const screens = state?.screens || [];
  const programs = state?.programs || probe?.programs || [];
  const settings = state?.settings || [];
  const tests = probe?.xlab?.tests || [];
  const target = where === 'new' ? name || 'try' : where === 'desktop' || where === 'terminal' || screens.some((s) => s.name === where) ? where : 'try';
  const fits = (p) => `${p.name} ${p.command}`.toLowerCase().includes(find.trim().toLowerCase());
  const tool = probe?.repo ? L.quote(`${probe.repo}/scripts/xlab.sh`) : 'scripts/xlab.sh';

  const act = async (want) => {
    if (live) {
      try { await ask(link, '/do', want); setSaid(''); } catch (e) { setSaid(e.message); }
      setTimeout(look, 300); // the window manager needs a moment
      return;
    }
    const command = L.deskCommand(want, tool);
    try { await navigator.clipboard.writeText(command); setSaid(`Copied. Paste it into a terminal: ${command}`); } catch { setSaid(`Type this into a terminal: ${command}`); }
  };
  const run = (command) => act({ do: 'run', command, where: target, ...(where === 'new' && { size }) });
  const chosen = programs.some((p) => p.command === subject) ? subject : programs[0]?.command || '';
  const list = tab === 'programs' ? programs.filter(fits) : settings.filter(fits);
  const item = (p) => {
    const seen = tab === 'programs' && L.TESTED[tests.find((t) => t.program === L.testLabel(p.command))?.status];
    return <button key={p.command} type="button" title={p.command} onClick={() => (tab === 'programs' ? run(p.command) : act({ do: 'setting', command: p.command }))}>{p.name}{seen && <small className={seen[0]}>{seen[1]} on 25.3</small>}</button>;
  };

  return (
    <section className="desk" aria-label="Control desk" data-testid="desk">
      <div className="row bar"><h2>Run and manage your programs</h2>
        <span className={live ? 'ok' : 'warn'} data-testid="desk-status">{live ? 'Buttons work directly' : 'Buttons copy commands'}</span></div>
      {!live && <p data-testid="desk-start">{LOCAL ? 'To make the buttons work directly, run this in a terminal:' : 'A public website may not start programs on your computer. This command opens your own copy of the page, where the buttons work directly:'}
        {' '}<code>{tool} control</code> <button type="button" className="small" onClick={() => act({ do: 'control' })}>Copy it</button></p>}
      <p role="status" className="said" data-testid="desk-said">{said}</p>
      <div className="two">
        <div>
          <div className="row tabs" role="group" aria-label="What to start">{[['programs', `Programs (${programs.length})`], ['tools', 'Tools'], ['settings', `Settings${settings.length ? ` (${settings.length})` : ''}`]].map(([k, label]) => (
            <button key={k} type="button" aria-pressed={tab === k} onClick={() => { setTab(k); setFind(''); }}>{label}</button>))}</div>
          {tab === 'programs' && <div className="row">
            <label>Open on<select value={where === 'new' || where === 'desktop' || where === 'terminal' || screens.some((s) => s.name === where) ? where : 'new'} onChange={(e) => setWhere(e.target.value)}>
              <option value="new">A 25.3.0 screen, by name</option>
              {screens.map((s) => <option key={s.name} value={s.name}>Screen {s.name}</option>)}
              <option value="terminal">Inside a terminal, 25.3.0</option>
              <option value="desktop">My normal desktop</option></select></label>
            {where === 'new' && <><label>Name<input value={name} placeholder="try" maxLength={40} spellCheck="false" onChange={(e) => setName(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '').replace(/^-+/, ''))} /></label>
              <label>Size, if new<select value={size} onChange={(e) => setSize(e.target.value)}>{SIZES.map((s) => <option key={s}>{s}</option>)}</select></label></>}
          </div>}
          {tab !== 'tools' && <>
            <form onSubmit={(e) => { e.preventDefault(); if (list[0]) (tab === 'programs' ? run(list[0].command) : act({ do: 'setting', command: list[0].command })); }}>
              <input aria-label={`Find in ${tab}`} placeholder="Type to find; Enter starts the first" value={find} onChange={(e) => setFind(e.target.value)} /></form>
            <div className="items" data-testid="desk-items">{list.map(item)}</div>
            {!list.length && <p className="dim">{find ? 'Nothing fits.' : tab === 'settings' ? 'The list of settings appears when the buttons work directly. They always open on your own desktop, because that is what they change.' : 'Your list of programs is not loaded. Connect the backend, or type a command below.'}</p>}
          </>}
          {tab === 'programs' && <form onSubmit={(e) => { e.preventDefault(); if (typed.trim()) run(typed.trim()); }}>
            <input aria-label="Any command" placeholder="Any command, for example gimp photo.png" value={typed} onChange={(e) => setTyped(e.target.value)} spellCheck="false" /><button>Run command</button></form>}
          {tab === 'tools' && <div data-testid="desk-tools">
            <label>For one program<select value={chosen} onChange={(e) => setSubject(e.target.value)}>{programs.map((p) => <option key={p.command} value={p.command}>{p.name}</option>)}</select></label>
            <div className="items">{L.DESK_TOOLS.map(([key, one, label, why]) => <button key={key + one} type="button" disabled={one && !chosen} onClick={() => act({ do: 'tool', tool: key, ...(one && { command: chosen }) })}>{label}<small>{why}</small></button>)}</div>
          </div>}
        </div>
        <div data-testid="desk-screens">
          <div className="row"><h3>Open screens</h3>
            {screens.length > 1 && <button type="button" className="small" onClick={() => act({ do: 'screen', action: 'next' })}>Next screen</button>}
            {screens.length > 0 && <button type="button" className="small" onClick={() => { if (window.confirm('Close all 25.3.0 screens? Programs with unsaved work ask you first.')) act({ do: 'tool', tool: 'stopall' }); }}>Close all</button>}</div>
          {!screens.length && <p className="dim">{live ? 'None yet. Start a program, and its screen appears here.' : 'Shown when the buttons work directly.'}</p>}
          {screens.map((s) => <article key={s.name} aria-label={`Screen ${s.name}`}>
            <div className="row bar"><strong>{s.name}</strong>
              <span className="tools">{[['front', 'To front'], ['back', 'To back']].map(([a, label]) => <button key={a} type="button" className="small" onClick={() => act({ do: 'screen', action: a, screen: s.name })}>{label}</button>)}
                {[['copyin', 'Paste in', 'Give this screen the text that you copied on your desktop'], ['copyout', 'Copy out', 'Give your desktop the text that you copied here'], ['stop', 'Close']].map(([t, label, title]) => <button key={t} type="button" className="small" title={title} onClick={() => act({ do: 'tool', tool: t, screen: s.name })}>{label}</button>)}</span></div>
            <ul>{s.windows.map((w) => <li key={w.id} className={w.hidden ? 'dim' : ''}><span>{w.title}{w.hidden ? ' (hidden)' : ''}</span>
              <span className="tools">{[['front', w.hidden ? 'Show' : 'Front'], ['back', 'Back'], ['hide', 'Hide'], ['zoom', w.zoomed ? 'Shrink' : 'Zoom'], ['close', 'Close']].map(([a, label]) => (
                <button key={a} type="button" className="small" aria-label={`${label}: ${w.title}`} disabled={a === 'hide' && w.hidden} onClick={() => act({ do: 'window', screen: s.name, action: a, id: w.id })}>{label}</button>))}</span></li>)}
              {!s.windows.length && <li className="dim">No program is open here.</li>}</ul></article>)}
          {state?.jobs.length > 0 && <><h3>What the buttons did</h3>
            <ul className="jobs" data-testid="desk-jobs">{state.jobs.slice(0, 5).map((j) => <li key={j.id}><strong className={{ done: 'ok', failed: 'bad' }[j.state] || 'warn'}>{{ done: 'Done', failed: 'Failed', stopped: 'Stopped' }[j.state] || 'Running'}</strong> {j.label}<small>{j.text}</small>
              {j.stoppable && j.state === 'running' && <button type="button" className="small" onClick={() => act({ do: 'stopjob', id: j.id })}>Stop it</button>}</li>)}</ul></>}
        </div>
      </div>
    </section>
  );
}
