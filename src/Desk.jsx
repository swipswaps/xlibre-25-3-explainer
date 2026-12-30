import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as L from './labs.js';
import { sure } from './sure.js';
import Screen from './Screen.jsx';
import Sound from './Sound.jsx';
import Tasks from './Tasks.jsx';
import Network from './Network.jsx';
import { attention } from './attention.js';

// The control desk at the top of the page. From above: which computer, what needs you, one box to find or run anything with
// pinned items on the number keys, and then one view at a time: programs and windows, the desktop of the node, the task
// manager or the network. What a view needs is loaded only while it is shown. What needs you is on top in each of them.
// Ref: https://www.w3.org/WAI/ARIA/apg/patterns/tabs/
//      https://www.nngroup.com/videos/tabs-vs-accordions/ (tabs for few long sections)
// The buttons work through scripts/control.py, a helper that you start yourself. Without it, or on the public
// site, which the helper refuses, each button copies the command that does the same.
// Its ideas come from amiwm's manual: a stack of screens, windows to front, back, hide and zoom, icons for what is
// hidden, a menu of tools with hotkeys, and a box for a command. No code was taken. Ref: https://github.com/sdomi/amiwm
// The row of nodes puts your other computers behind the same buttons, through ssh: scripts/nodes.py. Its ideas come from
// Detour, an ssh client. No code was taken. Ref: https://github.com/INotSleep/Detour
const LINK = 'xlibre_25_3_control';
const PINS = 'xlibre_25_3_pins';
const PLACE = 'xlibre_25_3_place';
const NODE = 'xlibre_25_3_node';
const VIEW = 'xlibre_25_3_view';
const HIDDEN = 'xlibre_25_3_hidden';
const LOCAL = /^(127\.0\.0\.1|localhost)$/.test(window.location.hostname);
// On the public site, or shown inside it by Own.jsx.
const SITE = !LOCAL || window.top !== window.self;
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

export default function Desk({ probe, onLive }) {
  const [link, setLink] = useState(null);
  const [state, setState] = useState(null);
  const [menus, setMenus] = useState(null);
  const [said, setSaid] = useState('');
  const [tab, setTab] = useState('programs');
  const [group, setGroup] = useState(''); // one kind of programs; empty for all
  const [query, setQuery] = useState('');
  const [at, setAt] = useState(0);
  const [place, setPlace] = useState(() => ({ where: 'new', name: '', size: '1100x700', ...saved(PLACE, {}) }));
  const [pins, setPins] = useState(() => saved(PINS, []));
  const [subject, setSubject] = useState('');
  const asked = useRef(false);
  const box = useRef(null);
  const { name, size } = place;
  const [chosenNode, setChosenNode] = useState(() => saved(NODE, ''));
  const [adding, setAdding] = useState(false);
  const [wanted, setWanted] = useState(() => saved(VIEW, 'programs')); // the view; a desktop is not shown by itself after a visit
  const [focus, setFocus] = useState(''); // the node that the network view opens
  const [hidden, setHidden] = useState(() => saved(HIDDEN, {})); // what needs you, but not today: key and until when
  const [heard, setHeard] = useState(''); // the node whose sound is played
  const [soundSaid, setSoundSaid] = useState('');
  const [files, setFiles] = useState(null); // the form that copies
  const [draft, setDraft] = useState({ name: '', address: '' });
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

  // Another tab got a key: this one can use it too.
  useEffect(() => {
    const got = (e) => { if (LOCAL && e.key === LINK && e.newValue) { setLink(JSON.parse(e.newValue)); setSaid(''); } };
    window.addEventListener('storage', got);
    return () => window.removeEventListener('storage', got);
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
          if (missed > 2) setSaid('');
          since = now.now; missed = 0;
          setState(now);
          await wait(150); // several changes in a row are one redraw
        } catch (e) {
          if (stop.signal.aborted) return;
          missed += 1; since = '';
          const other = saved(LINK, null); // another tab may have a newer key. Never throw that one away
          if (other && other.key !== link.key) { setLink(other); return; }
          if (e.refused) { setState(null); setMenus(null); setLink(null); keep(LINK, null); setSaid('The helper has ended, so buttons copy commands again.'); return; }
          if (missed === 3) { setState(null); setMenus(null); setSaid('The helper does not answer, so buttons copy commands. They work again when it is back.'); }
          await wait(missed > 2 ? 5000 : 1000); // it is being updated, or the computer has just woken up
        }
      }
    })();
    return () => stop.abort();
  }, [link]);
  // The lists with their pictures are large, so they are fetched only when a program was installed or removed.
  const nodes = state?.nodes || [];
  const far = nodes.find((n) => n.name === chosenNode && n.state !== 'here'); // nothing when it is this computer
  const node = far?.name || '';
  const stamp = node ? far.state === 'ok' && far.menus : state?.menus;
  const pickNode = (n) => { const next = n.state === 'here' ? '' : n.name; if (heard) setHeard(view === 'desktop' && n.desktop && next ? next : ''); setFocus(view === 'network' ? next || 'here' : ''); setChosenNode(next); keep(NODE, next); if (next !== node) setMenus(null); setTab('programs'); setFiles(null); };
  useEffect(() => {
    if (!link || !stamp) return undefined;
    const stop = new AbortController();
    ask(link, `/menus${node && `?node=${node}`}`, undefined, stop.signal).then(setMenus).catch((e) => { if (node && !stop.signal.aborted) setSaid(e.message); });
    return () => stop.abort();
  }, [link, stamp, node]);

  const live = Boolean(link && state);
  useEffect(() => { onLive?.(live); }, [live, onLive]);
  const views = { programs: 'Programs and windows', ...(far?.desktop && far.state === 'ok' && { desktop: `Desktop of ${node}` }), tasks: 'Task manager', network: 'Network' };
  const view = live && views[wanted] ? wanted : 'programs';
  const show = (next, at = '') => { // AT: the node that the network view opens. Only this once, so that what you close there stays closed
    if (next === view) return;
    setFocus(at);
    if (next === 'desktop') setHeard(node); else if (view === 'desktop') setHeard('');
    setWanted(next); keep(VIEW, next === 'desktop' ? 'programs' : next);
  };
  const tabKeys = (e) => { // the arrows go from tab to tab, Enter or Space opens one: a desktop would start to be sent at once
    const all = [...e.currentTarget.querySelectorAll('[role=tab]')];
    const i = all.indexOf(e.target);
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: all.length - 1 }[e.key];
    if (i >= 0 && next !== undefined) { e.preventDefault(); all[(next + all.length) % all.length].focus(); }
  };
  const quiet = Object.keys(hidden).filter((k) => hidden[k] > Date.now());
  const needs = live ? attention(state?.nodes || [], state?.radios, state?.outdated) : [];
  const loud = needs.filter((n) => !quiet.includes(n.key));
  const first = loud[0];
  const hide = (key) => { const now = { ...Object.fromEntries(quiet.map((k) => [k, hidden[k]])), [key]: Date.now() + 86400000 }; setHidden(now); keep(HIDDEN, now); };
  const screens = state?.screens || [];
  const jobs = state?.jobs || [];
  // FROM is the chosen node, TO is where the window opens: "desktop" is the desktop of this computer, "@name" that of
  // another node, "theirs" that of FROM itself. It is remembered apart for programs of this computer and of the others.
  const home = nodes.find((n) => n.state === 'here')?.name || 'this computer';
  const opensOn = (from) => {
    const to = place[from ? 'far' : 'where'] || (from ? 'desktop' : 'new');
    if (to === `@${from}`) return 'theirs';
    if ((from ? ['desktop', 'theirs', 'text'] : ['desktop', 'terminal']).includes(to) || nodes.some((n) => `@${n.name}` === to) || screens.some((s) => s.name === to)) return to;
    return 'new';
  };
  const where = opensOn(node);
  const goTo = (to) => choose({ [node ? 'far' : 'where']: to });
  const onScreen = where === 'new' || screens.some((s) => s.name === where);
  const places = [...(nodes.length ? nodes : [{ name: 'My normal desktop', state: 'here' }]).map((n) => {
    const own = n.state === 'here';
    const why = own ? '' : n.state !== 'ok' ? n.why || 'not reached yet' : n.desktop ? '' : 'nobody is logged in at its screen';
    return { to: own ? 'desktop' : n.name === node ? 'theirs' : `@${n.name}`, label: n.name, dot: own ? 'ok' : why ? 'dim' : 'ok', why };
  }), { to: 'new', label: '25.3.0 screen here' }, node ? { to: 'text', label: 'No window, only text' } : { to: 'terminal', label: 'Inside a terminal' }];
  const seenOn = { desktop: `the desktop of ${home}`, theirs: `the desktop of ${node}`, terminal: 'a terminal here, drawn by 25.3.0' }[where] || (onScreen ? `the 25.3.0 screen “${where === 'new' ? name || 'try' : where}” here` : `the desktop of ${where.slice(1)}`);
  const across = where.startsWith('@') || (node && where === 'desktop');
  const tool = probe?.repo ? L.quote(`${probe.repo}/scripts/xlab.sh`) : 'scripts/xlab.sh';
  const tests = probe?.xlab?.tests;
  const programs = useMemo(() => (menus?.programs || (!node && probe?.programs) || []).map((p) => {
    const seen = !node && L.TESTED[tests?.find((t) => t.program === L.testLabel(p.command))?.status];
    return { kind: 'program', label: p.name, more: p.command, icon: p.icon, kinds: p.kinds || [], tested: Boolean(seen), note: seen && `${seen[1]} on 25.3`, good: seen?.[0], want: { do: 'run', ...(node && { node }), command: p.command } };
  }), [menus, probe?.programs, tests, node]);
  const settings = useMemo(() => (menus?.settings || []).map((p) => ({ kind: 'setting', label: p.name, more: p.command, icon: p.icon, want: { do: 'setting', ...(node && { node }), command: p.command } })), [menus, node]);
  const tools = L.DESK_TOOLS.filter(([, one]) => !one).map(([key, , label, why]) => ({ kind: 'tool', label, more: why, want: { do: 'tool', tool: key } }));
  const open = screens.flatMap((s) => s.windows.map((w) => ({ kind: 'window', label: w.title, more: `on ${s.name}`, want: { do: 'go', screen: s.name, id: w.id } })));
  const theirs = nodes.flatMap((n) => (n.windows || []).map((w) => ({ kind: 'window', label: w.title, more: `on ${n.name}'s own desktop`, want: { do: 'window', node: n.name, action: 'front', id: w.id } })));
  const found = query.trim() ? L.deskFind(query, [...open, ...theirs, ...programs, ...settings, ...(node ? [] : tools)], node) : [];
  const picked = Math.min(at, found.length - 1);

  const act = async (want) => {
    if (live) {
      try { await ask(link, '/do', want); setSaid(''); return true; } catch (e) { setSaid(e.message); return false; }
    }
    const command = L.deskCommand(want, tool);
    try { await navigator.clipboard.writeText(command); setSaid(`Copied. Paste it into a terminal: ${command}`); } catch { setSaid(`Type this into a terminal: ${command}`); }
    return true;
  };
  const start = (item) => {
    if (item.want.do !== 'run') return act(item.want);
    const to = opensOn(item.want.node || ''); // a pin can belong to another node than the chosen one
    return act({ ...item.want, ...(to === 'new' ? { where: name || 'try', size } : { where: to }) });
  };
  const same = (a, b) => JSON.stringify(a.want) === JSON.stringify(b.want);
  const pin = (item) => setPins((old) => {
    const now = old.some((p) => same(p, item)) ? old.filter((p) => !same(p, item)) : [...old, { kind: item.kind, label: (item.long || item.label) + (item.want.node ? ` from ${item.want.node}` : ''), more: item.more, want: item.want }].slice(-9);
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

  // An open menu closes with a click elsewhere or with Escape, as menus do.
  useEffect(() => {
    const shut = (e) => { if (e.type === 'keydown' && e.key !== 'Escape') return; document.querySelectorAll('details.menu[open]').forEach((m) => { if (e.type === 'keydown' || !m.contains(e.target)) m.open = false; }); };
    document.addEventListener('pointerdown', shut); document.addEventListener('keydown', shut);
    return () => { document.removeEventListener('pointerdown', shut); document.removeEventListener('keydown', shut); };
  }, []);

  const chosen = programs.some((p) => p.want.command === subject) ? subject : programs[0]?.want.command || '';
  const groups = tab === 'programs' ? L.groupsOf(programs, !node && Boolean(tests)) : [];
  const shownGroup = groups.some(([name]) => name === group) ? group : ''; // another node may have none of this kind
  const list = { programs: L.inGroup(programs, shownGroup), settings, tools: [] }[tab];
  const health = far?.health;
  const tile = (item) => {
    const on = pins.some((p) => same(p, item));
    return <div key={item.kind + item.more + item.label} className="tile"><button type="button" title={item.more} onClick={() => start(item)}><Picture icon={item.icon} name={item.label} /><span>{item.label}{item.note && <small className={item.good}>{item.note}</small>}{item.kind === 'tool' && <small>{item.more}</small>}</span></button>
      <button type="button" className="star" aria-pressed={on} aria-label={`${on ? 'Unpin' : 'Pin'} ${item.label}`} title={on ? 'Unpin' : 'Pin to the top'} onClick={() => pin(item)}>{on ? '★' : '☆'}</button></div>;
  };

  const removal = <button type="button" className="small" onClick={async () => { if (await sure(`Remove ${node} from your list? Nothing changes on ${node} itself.`)) act({ do: 'removenode', node }); }}>Remove</button>;
  return (
    <section className={`desk${live ? ' live' : ''}`} aria-label="Control desk" data-testid="desk">
      <div className="row bar"><h2>Run and manage your programs</h2>
        <span className={live ? 'ok' : 'warn'} data-testid="desk-status">{live ? 'Buttons work directly' : 'Buttons copy commands'}</span></div>
      {!live && <p data-testid="desk-start">{LOCAL ? 'To make the buttons work directly, run this in a terminal:' : 'A public website may not start programs on your computer. This command shows your own copy inside this site, where the buttons work directly:'}
        {' '}<code>{tool} control{SITE && ' site'}</code> <button type="button" className="small" onClick={() => act({ do: 'control', site: SITE })}>Copy it</button></p>}

      {live && <div className="row nodes" role="group" aria-label="Runs on" data-testid="desk-nodes"><strong>Runs on</strong>
        {(nodes.length ? nodes : [{ name: 'This computer', state: 'here' }]).map((n) => <button key={n.name} type="button" aria-pressed={n.state === 'here' ? !node : n.name === node} title={n.why || n.address} onClick={() => pickNode(n)}>
          <span className={`dot ${L.NODE[n.state]?.[0] || 'bad'}`} aria-hidden="true" />{n.name}<small>{n.state === 'ok' ? `load ${n.health?.load ?? '…'}` : L.NODE[n.state]?.[1] || n.state}</small></button>)}
        <button type="button" className="small" aria-expanded={adding} onClick={() => setAdding(!adding)}>Add a node</button></div>}
      {live && adding && <form onSubmit={(e) => { e.preventDefault(); act({ do: 'addnode', spec: `${draft.name.trim()}=${draft.address.trim()}` }).then((ok) => { if (ok) { setAdding(false); setDraft({ name: '', address: '' }); } }); }}>
        <input aria-label="Name of the node" placeholder="Name" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} spellCheck="false" />
        <input aria-label="Address of the node" placeholder="Address, or me@address:22,via=gateway" value={draft.address} onChange={(e) => setDraft({ ...draft, address: e.target.value })} spellCheck="false" /><button>Add</button></form>}
      {far && <div className="far" data-testid="desk-far">
        {far.state === 'ok'
          ? <span>{health && `Load ${health.load} on ${health.cores} cores · memory ${health.memory} % · disk ${health.disk} % · on for ${L.duration(health.up)}`}{!far.desktop && ' · nobody is logged in at its screen'}</span>
          : <span className={far.state === 'checking' ? 'dim' : 'warn'}>{far.state === 'checking' ? `Connecting to ${node}…` : `${node}: ${far.why}.`}{far.state === 'changed' && <> If you installed it again yourself, remove the old key with <code>ssh-keygen -R {far.address}</code> and set up sign-in. Otherwise leave it alone.</>}</span>}
        <span className="tools">
          {['new', 'key'].includes(far.state) && <button type="button" className="primary" onClick={() => act({ do: 'signin', node })}>Set up sign-in</button>}
          {far.state !== 'ok' && far.state !== 'checking' && <button type="button" onClick={() => act({ do: 'retry', node })}>Try again</button>}
          {far.state === 'ok' && <><button type="button" className="small" aria-pressed={heard === node} title="What its speakers play, never its microphone" onClick={() => setHeard(heard === node ? '' : node)}>{heard === node ? 'Stop its sound' : 'Hear its sound'}</button>
            <button type="button" className="small" aria-expanded={Boolean(files)} onClick={() => setFiles(files ? null : { from: home, path: '', to: node, folder: '' })}>Copy files</button>
            <button type="button" className="small" onClick={() => act({ do: 'terminal', node })}>Terminal there</button>
            <details className="menu"><summary>More</summary><span>
            <button type="button" className="small" title="Then you can manage all nodes from that one too" onClick={async () => { if (await sure(`Put this project on ${node}? It downloads the project there and starts its page with Docker.`)) act({ do: 'setup', node }); }}>Put this desk there</button>
            {removal}</span></details></>}
          {far.state !== 'ok' && removal}</span></div>}
      {live && nodes.length > 0 && view !== 'network' && <div className="needs" role="status" data-testid="desk-attention">{first
        ? <><span className={first.kind}>{first.kind === 'bad' ? '✖' : '⚠'} {first.text}</span>
          <span className="tools">{first.where === 'renew' ? <button type="button" className="small primary" title="Programs and windows stay open, and this page connects again by itself" onClick={() => act({ do: 'renew' })}>Start it again</button> : view !== first.where && <button type="button" className="small" onClick={() => show(first.where, first.node)}>Show it</button>}
            {first.where !== 'renew' && <button type="button" className="small" title="It is still listed under Network" onClick={() => hide(first.key)}>Hide for a day</button>}
            {loud.length > 1 && <small>and {loud.length - 1} more</small>}</span></>
        : <span className="dim">✔ {needs.length ? `Nothing new needs you. ${needs.length} hidden, listed under Network.` : 'Nothing needs you.'}</span>}</div>}
      {far && files && <form className="copy" data-testid="desk-copy" onSubmit={(e) => { e.preventDefault(); const end = (n) => (n === home ? 'here' : n); act({ do: 'copy', from: `${end(files.from)}:${files.path.trim()}`, to: `${end(files.to)}:${files.folder.trim()}` }); }}>
        {[['from', 'path', 'Copy from', 'File or folder', 'Documents/notes.txt'], ['to', 'folder', 'to', 'Into this folder', 'empty: the home folder']].map(([end, what, label, title, hint]) => <React.Fragment key={end}>
          <label>{label}<select value={files[end]} onChange={(e) => setFiles({ ...files, [end]: e.target.value })}>{nodes.filter((n) => ['here', 'ok'].includes(n.state)).map((n) => <option key={n.name}>{n.name}</option>)}</select></label>
          <label>{title}<input value={files[what]} placeholder={hint} required={what === 'path'} spellCheck="false" onChange={(e) => setFiles({ ...files, [what]: e.target.value })} /></label></React.Fragment>)}
        <button>Copy</button><small>Nothing is replaced: if it is there already, it is not copied.</small></form>}
      {live && heard && <><Sound key={`sound ${heard}`} link={link} node={heard} ask={ask} onState={setSoundSaid} />{soundSaid !== 'on' && <p role="status" className="dim" data-testid="desk-sound">{soundSaid ? `${heard}: ${soundSaid}` : `Connecting to the sound of ${heard}…`}</p>}</>}

      <form className="find" onSubmit={(e) => { e.preventDefault(); if (found[picked]) { start(found[picked]); setQuery(''); setAt(0); } }}>
        <input ref={box} role="combobox" aria-expanded={found.length > 0} aria-controls="desk-found" aria-activedescendant={found.length ? `desk-found-${picked}` : undefined} aria-label="Find or run anything" autoComplete="off" spellCheck="false"
          placeholder="Press / and type: a program, setting, tool, open window, file or command" value={query} onChange={(e) => { setQuery(e.target.value); setAt(0); }} onKeyDown={typing} />
        {found.length > 0 && <ul id="desk-found" role="listbox" aria-label="Found">{found.map((f, i) => (
          <li key={f.kind + f.more + f.label} id={`desk-found-${i}`} role="option" aria-selected={i === picked} onMouseEnter={() => setAt(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => { start(f); setQuery(''); setAt(0); }}>
            <Picture icon={f.icon} name={f.label} /><span>{f.label} <small>{f.kind === 'command' || f.kind === 'file' ? '' : f.more}</small></span><small>{KIND[f.kind]}</small></li>))}</ul>}
      </form>
      <p role="status" className="said" data-testid="desk-said">{said}</p>
      {pinned.length > 0 && <div className="row pins" role="group" aria-label="Pinned" data-testid="desk-pins">{pinned.map((p, i) => (
        <button key={JSON.stringify(p.want)} type="button" title={`${p.more} (key ${i + 1})`} onClick={() => start(p)}><kbd>{i + 1}</kbd> <Picture icon={p.icon} name={p.label} /> {p.label}</button>))}</div>}

      {live && <div className="row viewtabs" role="tablist" aria-label="View" data-testid="desk-views" onKeyDown={tabKeys}>{Object.entries(views).map(([k, label]) => (
        <button key={k} type="button" role="tab" id={`view-${k}`} aria-selected={view === k} aria-controls="desk-view" tabIndex={view === k ? 0 : -1} onClick={() => show(k)}>{label}</button>))}</div>}
      <div id="desk-view" {...(live && { role: 'tabpanel', 'aria-labelledby': `view-${view}` })}>
      {view === 'desktop' && <Screen key={`screen ${node}`} link={link} node={node} ask={ask} heard={heard === node} onHear={() => setHeard(heard === node ? '' : node)} onClose={() => show('programs')} why={jobs.find((j) => j.label === `why is ${node} slow`)} onWhy={() => act({ do: 'audit', node })} />}
      {view === 'tasks' && <Tasks link={link} ask={ask} node={node} nodes={nodes} screens={screens} windows={state.windows} recording={Boolean(state.recording)} />}
      {view === 'network' && <Network link={link} ask={ask} nodes={nodes} mine={state.radios} focus={focus} hidden={quiet} />}
      {view !== 'programs' && jobs[0] && <p className="dim" data-testid="desk-job">Last button: {jobs[0].label}, {{ done: 'done', failed: 'failed', stopped: 'stopped' }[jobs[0].state] || 'running'}</p>}
      {view === 'programs' && <>
      <div className="row nodes" role="group" aria-label="Window opens on" data-testid="desk-places"><strong>Window opens on</strong>
        {places.map((p) => <button key={p.to} type="button" aria-pressed={p.to === where || (p.to === 'new' && onScreen)} disabled={Boolean(p.why)} title={p.why} onClick={() => goTo(p.to)}>
          {p.dot && <span className={`dot ${p.dot}`} aria-hidden="true" />}{p.label}</button>)}</div>
      <p className="dim" data-testid="desk-route">Programs run on {node || home}{where === 'text' ? '. What they print appears here.' : ` and open on ${seenOn}.`}{across && ' They can see what is typed on that whole desktop, as every program there can. For one that you do not trust, use a 25.3.0 screen.'}</p>

      {onScreen && <div className="row place">
        {onScreen && screens.length > 0 && <label>Screen<select value={where} onChange={(e) => goTo(e.target.value)}>
          <option value="new">By name</option>{screens.map((s) => <option key={s.name}>{s.name}</option>)}</select></label>}
        {where === 'new' && <><label>Name<input value={name} placeholder="try" maxLength={40} spellCheck="false" onChange={(e) => choose({ name: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '').replace(/^-+/, '') })} /></label>
          <label>Size, if new<select value={size} onChange={(e) => choose({ size: e.target.value })}>{SIZES.map((s) => <option key={s}>{s}</option>)}</select></label></>}
      </div>}
      <div className="two">
        <div>
          <div className="row tabs" role="group" aria-label="What to start">{Object.entries(TABS).filter(([k]) => !node || k !== 'tools').map(([k, label]) => {
            const count = { programs, settings }[k]?.length;
            return <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{label}{count ? ` (${count})` : ''}</button>;
          })}</div>
          {groups.length > 0 && <div className="row groups" role="group" aria-label="Kind of program" data-testid="desk-groups">{[['', programs.length], ...groups].map(([name, count]) =>
            <button key={name} type="button" className="small" aria-pressed={shownGroup === name} onClick={() => setGroup(name)}>{name || 'All'} <small>{count}</small></button>)}</div>}
          {shownGroup === L.UNTRIED && tools.filter((t) => t.want.tool === 'test').map((t) => <div key={t.label} className="row"><button type="button" onClick={() => start(t)}>{t.label}</button>
            <span className="dim">Opens them one after another on 25.3.0, notes which ones work, and closes them.</span></div>)}
          {tab !== 'tools' && <div className="items" data-testid="desk-items">{list.map(tile)}</div>}
          {tab !== 'tools' && !list.length && <p className="dim">{node ? `The list from ${node} appears when it can be reached.` : tab === 'settings' ? 'The list of settings appears when the buttons work directly. They always open on your own desktop, because that is what they change.' : 'Your list of programs is not loaded. Connect the backend, or type a command above.'}</p>}
          {tab === 'tools' && <div data-testid="desk-tools">
            <label>For one program<select value={chosen} onChange={(e) => setSubject(e.target.value)}>{programs.map((p) => <option key={p.want.command} value={p.want.command}>{p.label}</option>)}</select></label>
            <div className="items">{L.DESK_TOOLS.filter(([, one]) => one).map(([key, , label, why]) => tile({ kind: 'tool', label, long: `${label}: ${programs.find((p) => p.want.command === chosen)?.label || ''}`, more: why, want: { do: 'tool', tool: key, command: chosen } }))}</div>
            <h3>For everything</h3>
            <div className="items">{tools.map(tile)}</div>
          </div>}
        </div>
        <div data-testid="desk-screens">
          {far?.state === 'ok' && <><h3>Windows on the desktop of {node}</h3>
            <article aria-label={`Desktop of ${node}`}><ul>{far.windows?.map((w) => <li key={w.id} className={w.active ? 'active' : ''}><button type="button" className="title" title="To the front, on that screen" onClick={() => act({ do: 'window', node, action: 'front', id: w.id })}>{w.title}{w.hidden && ' (hidden)'}</button>
              <span className="tools">{[['back', 'Back'], ['hide', 'Hide'], ['zoom', w.zoomed ? 'Shrink' : 'Zoom'], ['close', 'Close']].map(([a, label]) => (
                <button key={a} type="button" className="small" aria-label={`${label}: ${w.title} on ${node}`} onClick={() => act({ do: 'window', node, action: a, id: w.id })}>{label}</button>))}</span></li>)}
              {!far.windows?.length && <li className="dim">{far.desktop ? 'No window is open there.' : 'Nobody is logged in at its screen. You can still open its programs here.'}</li>}</ul></article></>}
          <div className="row"><h3>Open screens{node && ' here'}</h3>
            {screens.length > 1 && <button type="button" className="small" onClick={() => act({ do: 'screen', action: 'next' })}>Next screen</button>}
            {screens.length > 0 && <button type="button" className="small" onClick={async () => { if (await sure('Close all 25.3.0 screens? Programs with unsaved work ask you first.')) act({ do: 'tool', tool: 'stopall' }); }}>Close all</button>}</div>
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
            <ul className="jobs" data-testid="desk-jobs">{jobs.slice(0, 5).map((j) => <li key={j.id}><strong className={{ done: 'ok', failed: 'bad' }[j.state] || 'warn'}>{{ done: 'Done', failed: 'Failed', stopped: 'Stopped' }[j.state] || 'Running'}</strong> {j.label}{j.out ? <pre className="wrap">{j.out}</pre> : <small>{j.text}</small>}
              {j.stoppable && j.state === 'running' && <button type="button" className="small" onClick={() => act({ do: 'stopjob', id: j.id })}>Stop it</button>}</li>)}</ul></>}
        </div>
      </div>
      </>}
      </div>
    </section>
  );
}
