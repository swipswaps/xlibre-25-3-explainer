import React, { useEffect, useState } from 'react';
import { max } from 'd3';
import { sure } from './sure.js';
import { WORDS, day, often, sent, weight } from './Messages.jsx';

// What comes again and again on the nodes, one row for each sender: the messages word for word, when they came, and the
// service behind them with what can be done about it. From the history (repeats in scripts/history.py) and scripts/units.py.
const SERVICE = /^[A-Za-z0-9_][A-Za-z0-9:_.\\@-]*\.(service|timer|socket|path)$/;
const COLOR = { bad: '#dc3c3d', warn: '#fbb315', dim: '#64748b' };
const DOES = { stop: 'Stop', off: 'Switch off', restart: 'Start again', on: 'Switch on' };
const WHY = { stop: 'Until something starts it again', off: 'Stop it, and do not start it by itself any more', restart: 'Stop it and start it again', on: 'Start it now and always' };

function Spread({ parts, color, label }) {
  const top = max(parts) || 1;
  return <svg className="spread" viewBox={`0 0 ${parts.length * 4} 24`} preserveAspectRatio="none" role="img" aria-label={label}>{parts.map((n, i) => (n ? <rect key={i} x={i * 4} width="3" y={24 - Math.max(2, (24 * n) / top)} height={Math.max(2, (24 * n) / top)} fill={color} /> : null))}</svg>;
}

function Service({ link, ask, node, there, name }) {
  const [found, setFound] = useState(null);
  const [said, setSaid] = useState('Asking…');
  const [turn, setTurn] = useState(0);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let on = true;
    ask(link, '/do', { do: 'unit', what: 'look', scope: 'system', node, unit: name }).then((r) => { if (on) { setFound(r.said); setSaid((s) => (s === 'Asking…' ? '' : s)); } }).catch((e) => { if (on) setSaid(e.message); });
    return () => { on = false; };
  }, [link, node, name, turn]); // eslint-disable-line
  const act = async (u, what) => {
    if (what !== 'on' && !await sure(`${DOES[what]}: ${u.goal} on ${there}? ${u.goal !== name ? `It starts ${name}. ` : ''}${WHY[what]}. What it does for you there does not happen meanwhile: ${u.about || u.runs || 'systemd has no description of it'}.`)) return;
    setBusy(true); setSaid('Working…');
    try { setSaid((await ask(link, '/do', { do: 'unit', what, scope: u.scope, node, unit: u.goal })).said); } catch (e) { setSaid(e.message); }
    setBusy(false); setTurn((n) => n + 1);
  };
  const copy = async (text) => { try { await navigator.clipboard.writeText(text); setSaid(`Copied. Paste it in a terminal on ${there}.`); } catch (e) { setSaid(e.message); } };
  return <div className="service" data-testid="service">{found?.map((u) => <div key={u.scope}>
    <p><strong>{u.about || u.name}</strong> on {there}, {u.scope === 'user' ? 'a service of yours' : 'a service of the system'}: {u.state}{u.result && u.result !== 'success' && <strong className="bad">, last result: {u.result}</strong>}{u.restarts > 0 && `, started again ${u.restarts.toLocaleString()} times by systemd`}.
      {u.goal !== u.name && <> <strong>{u.goal}</strong> starts it, so the buttons are for that.</>}{u.runs && <><br /><span className="dim">Runs</span> <code>{u.runs}</code></>}{u.file && <><br /><span className="dim">Set in</span> <code>{u.file}</code></>}</p>
    <div className="row">{['stop', ...(u.enabled === 'enabled' || u.scope === 'system' ? ['off'] : ['on']), 'restart'].map((what) => (u.scope === 'user'
      ? <button key={what} type="button" className="small" disabled={busy} title={WHY[what]} onClick={() => act(u, what)}>{DOES[what]}</button>
      : <button key={what} type="button" className="small" title={`${WHY[what]}: ${u.commands[what]}`} onClick={() => copy(u.commands[what])}>Copy: {DOES[what].toLowerCase()}</button>))}
    {u.scope === 'system' && <small>It belongs to the system, so an administrator does this in a terminal on {there}: <code>{u.commands.off}</code></small>}</div>
    <pre className="wrap">{u.text}</pre></div>)}
  {said && <p role="status" className="said">{said}</p>}</div>;
}

export default function Repeats({ link, ask, names, called, start, end, newer, onSender }) {
  const [got, setGot] = useState(null);
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState('');
  const [said, setSaid] = useState('');
  const nodes = names.join();
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => ask(link, `/history?${new URLSearchParams({ ask: 'repeats', nodes, start, ...(end ? { end } : {}) })}`, undefined, stop.signal).then((r) => { setGot(r); setSaid(''); }).catch((e) => { if (!stop.signal.aborted) setSaid(e.message); }), 250);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [link, nodes, start, end, newer]); // eslint-disable-line
  if (!got) return said ? <p role="status" className="said">{said}</p> : null;
  const rows = all ? got.rows : got.rows.slice(0, 5);
  return <section data-testid="repeats"><h4>What comes again and again</h4>
    {!got.rows.length && <p className="dim">Nothing was said five times or more in this time.</p>}
    <ul className="log said-list">{rows.map((r) => { const id = `${r.node} ${SERVICE.test(r.unit) ? r.unit : r.who}`; const last = Math.max(...r.said.map((m) => m.last)); const lead = r.said[0]; return <li key={id}>
      <div className="bar"><span><strong className={weight(r.level)}>{r.level <= 3 ? '✖ ' : r.level === 4 ? '⚠ ' : ''}{called(r.node)}: {r.unit && !/\d\.scope$/.test(r.unit) ? r.unit : r.who}</strong> <strong>× {r.n.toLocaleString()}</strong>{r.kinds === 1 && often({ at: lead.at, last: lead.last, times: lead.n })}</span>
        <Spread parts={r.parts} color={COLOR[weight(r.level)]} label={`How many came from ${day(got.start)} to ${day(got.end)}, last ${day(last)}`} />
        <span className="tools">{SERVICE.test(r.unit) && <button type="button" className="small" aria-expanded={open === id} onClick={() => setOpen(open === id ? '' : id)}>What is it?</button>}
          <button type="button" className="small" onClick={() => onSender(r)}>All its messages</button></span></div>
      {r.said.slice(0, open === id ? 4 : 2).map((m) => <pre key={m.text} className="wrap" title={`${WORDS[m.level]}${sent(m)}, last ${day(m.last)}`}>{r.kinds > 1 && <b>× {m.n.toLocaleString()}{often({ at: m.at, last: m.last, times: m.n })} </b>}{r.unit && m.who !== r.unit && <b>{m.who}: </b>}{m.guess > 1 && <b>{WORDS[m.level]}{sent(m)}: </b>}{m.text.split('\n').slice(0, 3).join('\n') || '(no text)'}</pre>)}
      {r.kinds > 2 && open !== id && <small className="dim">and {r.kinds - 2} more kinds</small>}
      {r.from.length > 0 && <p className="dim">It names {r.from.map(called).join(' and ')}, a node of yours.{r.callers?.length > 0 && <> Seen there with a connection to {called(r.node)}: {r.callers.map((c) => `${c.name} on ${called(c.node)}${c.runs > 1 ? ` (started ${c.runs} times)` : ''}`).join(', ')}.</>}</p>}
      {open === id && <Service link={link} ask={ask} node={r.node} there={called(r.node)} name={r.unit} />}</li>; })}</ul>
    {got.rows.length > 5 && <button type="button" className="small" onClick={() => setAll(!all)}>{all ? 'Show the first 5' : `Show all ${got.rows.length}${got.more ? ' and more' : ''}`}</button>}
    {said && <p role="status" className="said">{said}</p>}</section>;
}
