import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as L from './labs.js';

// The control desk at the top of the page: one box to find or run anything, pinned items with number keys, and
// the open screens with their windows.
// The buttons work through scripts/control.py, a helper that you start yourself. Without it, or on the public
// site, which the helper refuses, each button copies the command that does the same.
// Its ideas come from amiwm's manual: a stack of screens, windows to front, back, hide and zoom, icons for what is
// hidden, a menu of tools with hotkeys, and a box for a command. No code was taken. Ref: https://github.com/sdomi/amiwm
const LINK = 'xlibre_25_3_control';
const PINS = 'xlibre_25_3_pins';
const PLACE = 'xlibre_25_3_place';
const LOCAL = /^(127\.0\.0\.1|localhost)$/.test(window.location.hostname);
const SIZES = ['800x600', '1100x700', '1280x720', '1600x900'];
const TABS = { programs: 'Programs', tools: 'Tools', settings: 'Settings' };
const KIND = { program: 'program', tool: 'tool', setting: 'setting', window: 'go to window', command: 'run', file: 'open' };

const saved = (key, other) => { try { return JSON.parse(window.localStorage.getItem(key)) ?? other; } catch { return other; } };
const keep = (key, value) => { try { if (value) window.localStorage.setItem(key, JSON.stringify(value)); else window.localStorage.removeItem(key); } catch { /* private window: works until you close it */ } };
const wait = (ms) => new Promise((ok) => { setTimeout(ok, ms); });

async function ask(link, path, body, stop) {
  let res;
  const limit = AbortSignal.timeout(40000); // an answer about changes may take 25 s
  try {
    res = await fetch(`http://127.0.0.1:${link.port}${path}`, { signal: stop ? AbortSignal.any([limit, stop]) : limit, method: body ? 'POST' : 'GET',
      headers: { ...(link.key && { Authorization: `Bearer ${link.key}` }), ...(body && { 'Content-Type': 'application/json' }) }, body: body && JSON.stringify(body) });
  } catch { throw new Error('The helper does not answer.'); }
  const answer = await res.json();
  if (!res.ok) throw Object.assign(new Error(answer.error), { refused: res.status === 403 });
  return answer;
}

const Picture = ({ icon, name }) => (icon ? <img src={icon} alt="" width="24" height="24" /> : <span className="letter" aria-hidden="true">{(name || '?')[0].toUpperCase()}</span>);

export default function Desk({ probe }) {
  const [link, setLink] = useState(null);
  const [state, setState] = useState(null);
  const [menus, setMenus] = useState(null);
  const [said, setSaid] = useState('');
  const [tab, setTab] = useState('programs');
  const [query, setQuery] = useState('');
  const [at, setAt] = useState(0);
  const [place, setPlace] = useState(() => ({ where: 'new', name: '', size: '1100x700', ...saved(PLACE, {}) }));
  const [pins, setPins] = useState(() => saved(PINS, []));
  const [subject, setSubject] = useState('');
  const asked = useRef(false);
  const box = useRef(null);
  const { where, name, size } = place;
  const choose = (change) => setPlace((old) => { const now = { ...old, ...change }; keep(PLACE, now); return now; });

  // The address holds a code that works once. Trade it for the key, and take it out of the address.
  useEffect(() => {
    if (!LOCAL || asked.current) return;
    asked.current = true;
    const code = /^#control=(\d{2,5})\.([\w-]+)$/.exec(window.location.hash);
    if (!code) { setLink(saved(LINK, null)); return; }
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
    ask({ port: Number(code[1]) }, '/key', { code: code[2] })
      .then(({ key }) => { const now = { port: Number(code[1]), key }; keep(LINK, now); setLink(now); })
      .catch((e) => { setLink(saved(LINK, null)); setSaid(e.message); });
  }, []);

  // The helper answers when something has changed, or after 25 s. So changes show at once, and nothing runs in between.
  useEffect(() => {
    if (!link) return undefined;
    const stop = new AbortController();
    (async () => {
      let since = '';
      let missed = 0;
      while (!stop.signal.aborted) {
        try {
          const now = await ask(link, `/state${since && `?since=${since}`}`, undefined, stop.signal);
          if (stop.signal.aborted) return;
          since = now.now; missed = 0;
          setState(now);
          await wait(150); // several changes in a row are one redraw
        } catch (e) {
          if (stop.signal.aborted) return;
          missed += 1; since = '';
          if (e.refused || missed > 2) { setState(null); setMenus(null); setLink(null); keep(LINK, null); setSaid('The helper has ended, so buttons copy commands again.'); return; }
          await wait(1000); // the computer may just have woken up
        }
      }
    })();
    return () => stop.abort();
  }, [link]);
  // The lists with their pictures are large, so they are fetched only when a program was installed or removed.
  const stamp = state?.menus;
  useEffect(() => {
    if (!link || !stamp) return undefined;
    const stop = new AbortController();
    ask(link, '/menus', undefined, stop.signal).then(setMenus).catch(() => { /* the loop above says when the helper is gone */ });
    return () => stop.abort();
  }, [link, stamp]);

  const live = Boolean(link && state);
  const screens = state?.screens || [];
  const jobs = state?.jobs || [];
  const known = where === 'new' || where === 'desktop' || where === 'terminal' || screens.some((s) => s.name === where);
  const target = where === 'new' || !known ? name || 'try' : where;
  const tool = probe?.repo ? L.quote(`${probe.repo}/scripts/xlab.sh`) : 'scripts/xlab.sh';
  const tests = probe?.xlab?.tests;
  const programs = useMemo(() => (menus?.programs || probe?.programs || []).map((p) => {
    const seen = L.TESTED[tests?.find((t) => t.program === L.testLabel(p.command))?.status];
    return { kind: 'program', label: p.name, more: p.command, icon: p.icon, note: seen && `${seen[1]} on 25.3`, good: seen?.[0], want: { do: 'run', command: p.command } };
  }), [menus, probe?.programs, tests]);
  const settings = useMemo(() => (menus?.settings || []).map((p) => ({ kind: 'setting', label: p.name, more: p.command, icon: p.icon, want: { do: 'setting', command: p.command } })), [menus]);
  const tools = L.DESK_TOOLS.filter(([, one]) => !one).map(([key, , label, why]) => ({ kind: 'tool', label, more: why, want: { do: 'tool', tool: key } }));
  const open = screens.flatMap((s) => s.windows.map((w) => ({ kind: 'window', label: w.title, more: `on ${s.name}`, want: { do: 'go', screen: s.name, id: w.id } })));
  const found = query.trim() ? L.deskFind(query, [...open, ...programs, ...settings, ...tools]) : [];
  const picked = Math.min(at, found.length - 1);

  const act = async (want) => {
    if (live) {
      try { await ask(link, '/do', want); setSaid(''); } catch (e) { setSaid(e.message); }
      return;
    }
    const command = L.deskCommand(want, tool);
    try { await navigator.clipboard.writeText(command); setSaid(`Copied. Paste it into a terminal: ${command}`); } catch { setSaid(`Type this into a terminal: ${command}`); }
  };
  const start = (item) => act(item.want.do === 'run' ? { ...item.want, where: target, ...(target !== where && { size }) } : item.want);
  const same = (a, b) => JSON.stringify(a.want) === JSON.stringify(b.want);
  const pin = (item) => setPins((old) => {
    const now = old.some((p) => same(p, item)) ? old.filter((p) => !same(p, item)) : [...old, { kind: item.kind, label: item.long || item.label, more: item.more, want: item.want }].slice(-9);
    keep(PINS, now);
    return now;
  });
  const pinned = pins.map((p) => ({ ...p, icon: [...programs, ...settings].find((i) => same(i, p))?.icon }));

  // Number keys start what is pinned, and / goes to the box, as long as you are not typing somewhere.
  const keys = useRef(null);
  keys.current = (e) => {
    if (e.ctrlKey || e.altKey || e.metaKey || e.repeat || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key === '/') { e.preventDefault(); box.current?.focus(); } else if (/^[1-9]$/.test(e.key) && pinned[e.key - 1]) start(pinned[e.key - 1]);
  };
  useEffect(() => {
    const listen = (e) => keys.current(e);
    window.addEventListener('keydown', listen);
    return () => window.removeEventListener('keydown', listen);
  }, []);
  const typing = (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setAt(Math.max(0, Math.min(found.length - 1, picked + (e.key === 'ArrowDown' ? 1 : -1)))); }
    if (e.key === 'Escape') { setQuery(''); setAt(0); }
  };

  const chosen = programs.some((p) => p.want.command === subject) ? subject : programs[0]?.want.command || '';
  const list = { programs, settings, tools: [] }[tab];
  const tile = (item) => {
    const on = pins.some((p) => same(p, item));
    return <div key={item.kind + item.more + item.label} className="tile"><button type="button" title={item.more} onClick={() => start(item)}><Picture icon={item.icon} name={item.label} /><span>{item.label}{item.note && <small className={item.good}>{item.note}</small>}{item.kind === 'tool' && <small>{item.more}</small>}</span></button>
      <button type="button" className="star" aria-pressed={on} aria-label={`${on ? 'Unpin' : 'Pin'} ${item.label}`} title={on ? 'Unpin' : 'Pin to the top'} onClick={() => pin(item)}>{on ? '★' : '☆'}</button></div>;
  };

  return (
    <section className="desk" aria-label="Control desk" data-testid="desk">
      <div className="row bar"><h2>Run and manage your programs</h2>
        <span className={live ? 'ok' : 'warn'} data-testid="desk-status">{live ? 'Buttons work directly' : 'Buttons copy commands'}</span></div>
      {!live && <p data-testid="desk-start">{LOCAL ? 'To make the buttons work directly, run this in a terminal:' : 'A public website may not start programs on your computer. This command opens your own copy of the page, where the buttons work directly:'}
        {' '}<code>{tool} control</code> <button type="button" className="small" onClick={() => act({ do: 'control' })}>Copy it</button></p>}

      <form className="find" onSubmit={(e) => { e.preventDefault(); if (found[picked]) { start(found[picked]); setQuery(''); setAt(0); } }}>
        <input ref={box} role="combobox" aria-expanded={found.length > 0} aria-controls="desk-found" aria-activedescendant={found.length ? `desk-found-${picked}` : undefined} aria-label="Find or run anything" autoComplete="off" spellCheck="false"
          placeholder="Find or run anything: a program, setting, tool, open window, file or command" value={query} onChange={(e) => { setQuery(e.target.value); setAt(0); }} onKeyDown={typing} />
        {found.length > 0 && <ul id="desk-found" role="listbox" aria-label="Found">{found.map((f, i) => (
          <li key={f.kind + f.more + f.label} id={`desk-found-${i}`} role="option" aria-selected={i === picked} onMouseEnter={() => setAt(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => { start(f); setQuery(''); setAt(0); }}>
            <Picture icon={f.icon} name={f.label} /><span>{f.label} <small>{f.kind === 'command' || f.kind === 'file' ? '' : f.more}</small></span><small>{KIND[f.kind]}</small></li>))}</ul>}
      </form>
      <div className="row place">
        <label>Open programs on<select value={known ? where : 'new'} onChange={(e) => choose({ where: e.target.value })}>
          <option value="new">A 25.3.0 screen, by name</option>
          {screens.map((s) => <option key={s.name} value={s.name}>Screen {s.name}</option>)}
          <option value="terminal">Inside a terminal, 25.3.0</option>
          <option value="desktop">My normal desktop</option></select></label>
        {(where === 'new' || !known) && <><label>Name<input value={name} placeholder="try" maxLength={40} spellCheck="false" onChange={(e) => choose({ name: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '').replace(/^-+/, '') })} /></label>
          <label>Size, if new<select value={size} onChange={(e) => choose({ size: e.target.value })}>{SIZES.map((s) => <option key={s}>{s}</option>)}</select></label></>}
        <span className="dim">Keys: <kbd>/</kbd> goes to the box, <kbd>1</kbd> to <kbd>9</kbd> start what is pinned.</span>
      </div>
      <p role="status" className="said" data-testid="desk-said">{said}</p>
      {pinned.length > 0 && <div className="row pins" role="group" aria-label="Pinned" data-testid="desk-pins">{pinned.map((p, i) => (
        <button key={JSON.stringify(p.want)} type="button" title={`${p.more} (key ${i + 1})`} onClick={() => start(p)}><kbd>{i + 1}</kbd> <Picture icon={p.icon} name={p.label} /> {p.label}</button>))}</div>}

      <div className="two">
        <div>
          <div className="row tabs" role="group" aria-label="What to start">{Object.entries(TABS).map(([k, label]) => {
            const count = { programs, settings }[k]?.length;
            return <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{label}{count ? ` (${count})` : ''}</button>;
          })}</div>
          {tab !== 'tools' && <div className="items" data-testid="desk-items">{list.map(tile)}</div>}
          {tab !== 'tools' && !list.length && <p className="dim">{tab === 'settings' ? 'The list of settings appears when the buttons work directly. They always open on your own desktop, because that is what they change.' : 'Your list of programs is not loaded. Connect the backend, or type a command above.'}</p>}
          {tab === 'tools' && <div data-testid="desk-tools">
            <label>For one program<select value={chosen} onChange={(e) => setSubject(e.target.value)}>{programs.map((p) => <option key={p.want.command} value={p.want.command}>{p.label}</option>)}</select></label>
            <div className="items">{L.DESK_TOOLS.filter(([, one]) => one).map(([key, , label, why]) => tile({ kind: 'tool', label, long: `${label}: ${programs.find((p) => p.want.command === chosen)?.label || ''}`, more: why, want: { do: 'tool', tool: key, command: chosen } }))}</div>
            <h3>For everything</h3>
            <div className="items">{tools.map(tile)}</div>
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
            <ul>{s.windows.filter((w) => !w.hidden).map((w) => <li key={w.id} className={w.active ? 'active' : ''}><button type="button" className="title" title="Go to this window" onClick={() => act({ do: 'go', screen: s.name, id: w.id })}>{w.title}</button>
              <span className="tools">{[['back', 'Back'], ['hide', 'Hide'], ['zoom', w.zoomed ? 'Shrink' : 'Zoom'], ['close', 'Close']].map(([a, label]) => (
                <button key={a} type="button" className="small" aria-label={`${label}: ${w.title}`} onClick={() => act({ do: 'window', screen: s.name, action: a, id: w.id })}>{label}</button>))}</span></li>)}
              {!s.windows.length && <li className="dim">No program is open here.</li>}</ul>
            {s.windows.some((w) => w.hidden) && <div className="row hidden"><small>Hidden:</small>{s.windows.filter((w) => w.hidden).map((w) => <button key={w.id} type="button" className="small" aria-label={`Show: ${w.title}`} onClick={() => act({ do: 'go', screen: s.name, id: w.id })}>{w.title}</button>)}</div>}</article>)}
          {jobs.length > 0 && <><h3>What the buttons did</h3>
            <ul className="jobs" data-testid="desk-jobs">{jobs.slice(0, 5).map((j) => <li key={j.id}><strong className={{ done: 'ok', failed: 'bad' }[j.state] || 'warn'}>{{ done: 'Done', failed: 'Failed', stopped: 'Stopped' }[j.state] || 'Running'}</strong> {j.label}<small>{j.text}</small>
              {j.stoppable && j.state === 'running' && <button type="button" className="small" onClick={() => act({ do: 'stopjob', id: j.id })}>Stop it</button>}</li>)}</ul></>}
        </div>
      </div>
    </section>
  );
}
