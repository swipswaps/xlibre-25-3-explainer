import React, { useEffect, useState } from 'react';
import { max, median, sum } from 'd3';
import * as L from './labs.js';
import { sure } from './sure.js';

// The network as one picture, from the history (net in scripts/history.py): for each node every way to it on the same time
// line, and its network cards step by step. It answers three questions in this order: does everything answer, since when
// does something not, and which step fails first. Each block shows its answered part from below and its lost part in red on
// top, so it can be read without colours too. What was not measured stays empty.
const SPANS = [[900, '15 minutes'], [3600, 'hour'], [21600, '6 hours'], [86400, '24 hours'], [604800, '7 days']];
const STEPS = ['On', 'Joined', 'Address', 'Router', 'Internet'];
const GOOD = '#2f9e74';
const LOST = '#dc3c3d';
const TIME = '#5b8def';
const H = 26;
const W = 6; // units of one part; the picture is stretched to the width there is
const fine = (c) => ['healthy', 'direct'].includes(c.state);
const clock = (at, long) => new Date(at * 1000).toLocaleString([], long ? { weekday: 'short', hour: '2-digit', minute: '2-digit' } : { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const percent = (got, sent) => (got === sent ? '100 %' : `${Math.min(99.9, (100 * got) / sent).toFixed(got / sent > 0.99 ? 1 : 0)} %`);

// What a way did in the whole time, in numbers: the same as the picture for whoever cannot see it.
function sums(parts, step) {
  const sent = sum(parts, (p) => p[1]);
  const got = sum(parts, (p) => p[2]);
  const proofs = parts.filter((p) => p[5] !== null);
  let gap = 0; let run = 0; let before = -2;
  parts.forEach(([i, s, g]) => { const dead = s && !g; run = dead ? (i === before + 1 ? run + 1 : 1) : 0; before = i; gap = Math.max(gap, run); });
  return { sent, got, ms: median(parts.filter((p) => p[1]), (p) => p[3]), proofs: proofs.length, well: proofs.filter((p) => p[5]).length, gap: gap * step };
}

function Strip({ parts, count, by, top, at, label }) {
  return <svg className="lane" viewBox={`0 0 ${count * W} ${H + 4}`} preserveAspectRatio="none" role="img" aria-label={label}>
    {parts.map(([i, sent, got, ms, used, proof]) => {
      const x = i * W;
      const part = sent ? got / sent : proof === null ? null : proof;
      if (part === null) return null;
      const high = by === 'time' ? (ms === null || !part ? 0 : Math.max(2, (H * Math.min(ms, top)) / top)) : H * part;
      const thin = sent ? 0 : W / 4; // a single sign-in, not a minute of pings
      return <g key={i}>{high > 0 && <rect x={x + thin} y={H - high} width={W - 1 - 2 * thin} height={high} fill={by === 'time' ? TIME : GOOD} />}
        {part < 1 && (by !== 'time' || !part) && <rect x={x + thin} y={0} width={W - 1 - 2 * thin} height={H - H * part} fill={LOST} />}
        {used ? <rect x={x} y={H + 1.5} width={W} height="2.5" fill="#7dd3fc" /> : null}</g>;
    })}
    {at !== null && <rect x={at * W} y="0" width={W - 1} height={H + 4} fill="none" stroke="#f8fafc" vectorEffect="non-scaling-stroke" />}</svg>;
}

function Card({ card, node, called, asleep, onAct, busy }) {
  const sleeps = card.kind === 'Wi-Fi' && asleep.some((s) => ['', card.card].includes(s.card));
  const bad = !fine(card);
  return <li data-testid="net-card"><div className="top"><p><strong>{card.card}</strong> <span className="dim">{card.kind}{card.usb && ', USB'}{card.network && `, ${card.network}`}{card.order === 1 && ', used first'}{card.signal && ` · ${card.signal} dBm`}{card.again !== null && card.again !== undefined && ` · ${card.again} % sent again`}{card.router && ` · router ${card.router} ms`}</span></p>
    <ol className="ladder" aria-label={`${card.card}: ${card.step} of ${card.state === 'direct' ? 3 : 5} steps work`}>{STEPS.slice(0, card.state === 'direct' ? 3 : 5).map((s, i) => {
      const state = i < card.step ? 'ok' : i === card.step && bad ? 'bad' : 'dim';
      return <li key={s} className={state}><span aria-hidden="true">{{ ok: '✔', bad: '✖', dim: '·' }[state]}</span> {i === 1 && card.kind === 'cable' ? 'Plugged in' : s}</li>; })}</ol></div>
    {bad && <p><span className="warn">First step that fails: {card.why}.</span>{card.kind === 'Wi-Fi' && <>
      {' '}<button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'connect')}>Connect it again</button>
      {' '}<button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'search')}>Look for networks</button></>}</p>}
    {!bad && card.quiet && <p className="dim">Its router does not answer pings, but the Internet behind it does, so nothing is wrong.</p>}
    {!bad && card.step === 4 && <p className="dim">Whether the Internet is behind it is not tested on {called}.</p>}
    {bad && sleeps && <p className="dim">A saved Wi-Fi network does not connect by itself there. If that was not meant so: <button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'auto')}>Let it connect by itself</button></p>}</li>;
}

export default function Network({ link, ask, nodes, mine }) {
  const [span, setSpan] = useState(900);
  const [by, setBy] = useState('answers');
  const [got, setGot] = useState(null);
  const [at, setAt] = useState(null); // the part of the time under the pointer
  const [said, setSaid] = useState('');
  const [busy, setBusy] = useState(false);
  const others = nodes.filter((n) => n.state !== 'here');
  const names = others.map((n) => n.name).join();
  const used = others.map((n) => n.ways?.now || '').join();
  useEffect(() => {
    const stop = new AbortController();
    const read = () => { if (!document.hidden) ask(link, `/history?${new URLSearchParams({ ask: 'net', nodes: names || 'here', start: Math.floor(Date.now() / 1000) - span })}`, undefined, stop.signal).then(setGot).catch((e) => { if (!stop.signal.aborted) setSaid(e.message); }); };
    read();
    const again = setInterval(read, 10000);
    return () => { clearInterval(again); stop.abort(); };
  }, [link, names, span, used]); // eslint-disable-line
  const act = async (node, card, action) => {
    const place = node === 'here' ? 'this computer' : node;
    if (action === 'connect' && !await sure(`Connect ${card.card} on ${place} again? What goes over this card there stops for some seconds.`)) return;
    setBusy(true); setSaid('Working…');
    try { setSaid((await ask(link, '/do', { do: 'radio', node, action, card: card.card })).said.said); } catch (e) { setSaid(e.message); }
    setBusy(false);
  };
  if (!got) return <section className="network" data-testid="desk-network"><p role="status">{said || 'Reading…'}</p></section>;
  const count = Math.max(1, Math.ceil((got.end - got.start) / got.step));
  const home = nodes.find((n) => n.state === 'here')?.name || 'this computer';
  const computers = [{ name: 'here', called: home, cards: mine }, ...others.map((n) => ({ name: n.name, called: n.name, cards: n.radios, node: n }))];
  // The verdict: what needs you, the worst first. A reserve that is missing matters before it is needed.
  const verdict = computers.flatMap(({ name, called, cards, node }) => {
    const out = [];
    const view = got.nodes[name]?.now;
    if (node && node.state !== 'ok' && node.state !== 'checking') out.push([0, 'bad', `${called} cannot be reached: ${node.why}`]);
    else if (node?.ways?.now) out.push([1, 'warn', `${called} is reached by another way since ${clock(node.ways.since)}`]); // told at once, not at the next reading
    const well = view?.rows.filter((r) => r.ok).length;
    if (node?.state === 'ok' && well === 1) out.push([2, 'warn', `only one way to ${called} works, so there is no reserve`]);
    const used = view?.rows.find((r) => r.key === view.now);
    if (used?.loss >= 10) out.push([1, 'warn', `${used.loss} % of the pings to ${called} were lost in the last 2 minutes`]);
    const bad = cards?.cards?.filter((c) => !fine(c)) || [];
    if (cards?.cards?.length && bad.length === cards.cards.length) out.push([0, 'bad', `no network card of ${called} works`]);
    else bad.forEach((c) => out.push([3, 'warn', `${c.card} on ${called}: ${c.why}`]));
    return out;
  }).sort((a, b) => a[0] - b[0]);
  const from = (i) => got.start + i * got.step;
  // Listened to on the whole block, not on each line: the numbers beside it change under the pointer, and lines may move.
  const move = (e) => { const box = e.currentTarget.querySelector('.lane').getBoundingClientRect(); const x = (e.clientX - box.left) / box.width; setAt(x < 0 || x >= 1 ? null : Math.floor(count * x)); };
  return <section className="network" data-testid="desk-network">
    <h3>Network</h3>
    <div data-testid="net-verdict">{verdict.length ? <ul>{verdict.map(([, kind, text]) => <li key={text} className={kind}>{kind === 'bad' ? '✖' : '⚠'} {text}</li>)}</ul> : <p className="ok">✔ Everything answers, and each node has a reserve.</p>}</div>
    <div className="row"><label>Last <select value={span} onChange={(e) => { setSpan(Number(e.target.value)); setAt(null); }}>{SPANS.map(([s, t]) => <option key={s} value={s}>{t}</option>)}</select></label>
      <label>Show <select value={by} onChange={(e) => setBy(e.target.value)}><option value="answers">what was answered</option><option value="time">time there and back</option></select></label>
      <span className="legend">{by === 'time' ? <span><i style={{ background: TIME }} />higher is slower</span> : <span><i style={{ background: GOOD }} />answered</span>}<span><i style={{ background: LOST }} />lost</span><span><i className="line" />used then</span><span>narrow: one sign-in, not pings</span></span></div>
    {got.why && <p className="warn">Nothing can be measured between the sign-ins: {got.why}.</p>}
    {said && <p role="status" className="said">{said}</p>}
    {computers.map(({ name, called, cards, node }) => {
      const view = got.nodes[name]?.now;
      const past = got.nodes[name]?.ways || {};
      const rows = view?.rows.filter((r) => !r.away || past[r.key]) || [];
      const away = (view?.rows.length || 0) - rows.length;
      const top = Math.max(1, max(Object.values(past).flat().filter((p) => p[1]), (p) => p[3]) || 1);
      return <div key={name} className="netnode" data-testid="net-node"><h4>{called}{name === 'here' && <small> this computer</small>}</h4>
        {rows.length > 0 && <div className="lanes" onMouseMove={move} onMouseLeave={() => setAt(null)}>{rows.map((r) => {
          const parts = past[r.key] || [];
          const s = sums(parts, got.step);
          const here = at === null ? null : parts.find((p) => p[0] === at);
          const all = s.sent ? `${percent(s.got, s.sent)} answered${s.ms ? `, ${s.ms.toFixed(s.ms < 10 ? 1 : 0)} ms` : ''}${s.gap ? `, longest gap ${L.duration(s.gap)}` : ''}${s.well < s.proofs ? `; ${s.proofs - s.well} of ${s.proofs} sign-ins failed` : ''}` : s.proofs ? `${s.well} of ${s.proofs} sign-ins worked` : 'not measured yet';
          const then = here ? (here[1] ? `${here[2]} of ${here[1]} answered${here[3] === null ? '' : `, ${here[3]} ms`}` : here[5] ? 'the sign-in worked' : 'the sign-in failed') : 'nothing measured';
          return <React.Fragment key={r.key}><div className="way"><strong>{r.kind}{r.card && `, ${r.card}`}</strong><br /><code>{r.address}</code>{r.key === view.now && <span className="ok"> used now</span>}</div>
            <Strip parts={parts} count={count} by={by} top={top} at={at} label={`${r.address}, last ${SPANS.find(([v]) => v === span)[1]}: ${all}`} />
            <div className="num">{at === null ? all : then}{r.at && !r.ok && <span className="bad"><br />{r.why}</span>}</div></React.Fragment>; })}
          <span /><div className="axis"><span>{clock(got.start, span > 43200)}</span><strong>{at === null ? '' : `${clock(from(at), span > 43200)} to ${clock(from(at + 1), span > 43200)}`}</strong><span>now</span></div><span /></div>}
        {away > 0 && <p className="dim">{away} more of its addresses {away === 1 ? 'is' : 'are'} in networks that this computer is not in now, so {away === 1 ? 'it says' : 'they say'} nothing about {called}.</p>}
        {cards?.cards?.length > 0 ? <ul className="netcards">{cards.cards.map((c) => <Card key={c.card} card={c} node={name} called={called} asleep={cards.asleep || []} onAct={act} busy={busy} />)}</ul>
          : <p className="dim">{cards?.why || (node && node.state !== 'ok' ? 'Its network cards are shown when it answers.' : 'Its network cards are being read…')}</p>}
        {cards?.causes?.length > 0 && <details><summary>What its journal said about its cards in the last hour</summary><ul>{cards.causes.map((c) => <li key={c.card + c.what}>{c.card || 'Not said which card'}: {c.what}, {c.times} times<pre className="wrap">{c.line}</pre></li>)}</ul></details>}</div>;
    })}
    {got.marks.length > 0 && <details open={got.marks.length < 6}><summary>What happened: {got.marks.length === 200 ? 'the last 200 changes' : `${got.marks.length} changes`}</summary><ul data-testid="net-marks">{got.marks.map((m) => <li key={`${m.node}${m.at}${m.text}`} onMouseEnter={() => setAt(Math.floor((m.at - got.start) / got.step))} onMouseLeave={() => setAt(null)}>
      <span className="dim">{clock(m.at, span > 43200)}</span> <strong>{m.node === 'here' ? home : m.node}</strong> <span className={m.level <= 3 ? 'bad' : m.level === 4 ? 'warn' : ''}>{m.who === 'connections' ? m.text.replace(new RegExp(`^${m.node} (?=is now)`), '') : <>Wi-Fi watchdog: <code>{m.text.slice(0, 400)}</code></>}</span></li>)}</ul></details>}
  </section>;
}
