import React, { useEffect, useState } from 'react';
import { max, median, sum } from 'd3';
import * as L from './labs.js';
import { sure } from './sure.js';
import { attention, fine } from './attention.js';
import Ways from './Ways.jsx';

// The network as one picture, from the history (net in scripts/history.py): for each node every way to it on the same time
// line, and its network cards step by step. It answers three questions in this order: does everything answer, since when
// does something not, and which step fails first. Each block shows its answered part from below and its lost part in red on
// top, so it can be read without colours too. What was not measured stays empty.
// First all nodes with one line each, then what is wrong, and everything else on demand: a node that works stays closed, and
// ways that work are only counted. Its cards are on the same time line as its ways, so that a cause and its effect are one
// above the other. Ref: https://doi.org/10.1109/VL.1996.545307 (overview first, zoom and filter, then details on demand)
const SPANS = [[900, '15 minutes'], [3600, 'hour'], [21600, '6 hours'], [86400, '24 hours'], [604800, '7 days']];
const STEPS = ['On', 'Joined', 'Address', 'Router', 'Internet'];
const GOOD = '#2f9e74';
const LOST = '#dc3c3d';
const TIME = '#5b8def';
const H = 26;
const W = 6; // units of one part; the picture is stretched to the width there is
const DROP = '#fbbf24';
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

function Strip({ parts, count, by, top, at, label, drops = [] }) {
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
    {drops.map((d) => <line key={d} className="drop" x1={d * W} x2={d * W} y1="0" y2={H + 4} stroke={DROP} strokeWidth="2" vectorEffect="non-scaling-stroke" />)}
    {at !== null && <rect x={at * W} y="0" width={W - 1} height={H + 4} fill="none" stroke="#f8fafc" vectorEffect="non-scaling-stroke" />}</svg>;
}

// A card that needs you: which step fails, or how often it dropped out, and what can be done about it.
function Card({ card, node, called, asleep, causes, onAct, busy }) {
  const own = asleep.filter((s) => ['', card.card].includes(s.card));
  const gone = asleep.find((s) => s.gone);
  const bad = !fine(card);
  const often = causes.filter((c) => c.card === card.card)[0];
  return <li data-testid="net-card"><div className="top"><p><strong>{card.card}</strong></p>
    <ol className="ladder" aria-label={`${card.card}: ${card.step} of ${card.state === 'direct' ? 3 : 5} steps work`}>{STEPS.slice(0, card.state === 'direct' ? 3 : 5).map((s, i) => {
      const state = i < card.step ? 'ok' : i === card.step && bad ? 'bad' : 'dim';
      return <li key={s} className={state}><span aria-hidden="true">{{ ok: '✔', bad: '✖', dim: '·' }[state]}</span> {i === 1 && card.kind === 'cable' ? 'Plugged in' : s}</li>; })}</ol></div>
    {card.restless && <p><span className="warn">Unstable: it dropped out {card.restless.drops} times in the last hour{often && `, most often because ${often.what}`}.</span> <span className="dim">Without more trouble it counts as steady in {L.duration(Math.max(60, card.restless.calm))}. Ways to it are used only when no steady one works.</span></p>}
    {bad && <p><span className="warn">First step that fails: {card.why}.</span>{card.kind === 'Wi-Fi' && <>
      {' '}<button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'connect')}>Connect it again</button>
      {' '}<button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'search')}>Look for networks</button></>}</p>}
    {!bad && card.risk && <p className="warn">It works, but {card.risk}.</p>}
    {bad && card.kind === 'Wi-Fi' && own.length > 0 && <p className="dim">A saved Wi-Fi network does not connect by itself there. If that was not meant so: <button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'auto')}>Let it connect by itself</button></p>}
    {bad && card.kind === 'Wi-Fi' && gone && <p className="dim">A saved network belongs to <code>{gone.card}</code>, and {called} has no such card now. A USB card gets another name in another port. <button type="button" className="small" disabled={busy} onClick={() => onAct(node, card, 'adopt')}>Let this card use it</button></p>}</li>;
}

// What the Wi-Fi watchdog wrote, one line for the same thing several times in a row, and the last one word for word.
function happened(marks) {
  const out = [];
  marks.forEach((m) => {
    let short = '';
    if (m.who !== 'connections') {
      try { const said = JSON.parse(m.text); short = [said.type, said.overall || said.attempt?.after_overall, said.reason || said.attempt?.reason].filter((s) => typeof s === 'string').join(', '); } catch { short = m.text.slice(0, 80); }
    }
    const last = out.at(-1);
    if (last?.node === m.node && last.who === m.who && last.short === short && (short || last.text === m.text)) { last.times += 1; last.first = m.at; } else out.push({ ...m, short, times: 1 });
  });
  return out;
}

const KEEP = 'xlab.network.open';
const saved = () => { try { return JSON.parse(window.localStorage.getItem(KEEP)) || {}; } catch { return {}; } };

export default function Network({ link, ask, nodes, mine, focus, hidden }) {
  const [span, setSpan] = useState(900);
  const [by, setBy] = useState('answers');
  const [got, setGot] = useState(null);
  const [at, setAt] = useState(null); // the part of the time under the pointer
  const [said, setSaid] = useState('');
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState(saved); // which nodes you opened or closed yourself; stays so until you change it
  useEffect(() => { if (focus) setOpened((o) => ({ ...o, [focus]: true })); }, [focus]); // you asked for this one
  const fold = (some) => { const now = { ...opened, ...some }; setOpened(now); try { window.localStorage.setItem(KEEP, JSON.stringify(now)); } catch { /* private window: until it is closed */ } };
  const [every, setEvery] = useState({}); // the nodes of which all ways are shown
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
    if (['connect', 'adopt'].includes(action) && !await sure(action === 'adopt' ? `Give the saved network to ${card.card} on ${place}, and connect it?` : `Connect ${card.card} on ${place} again? What goes over this card there stops for some seconds.`)) return;
    setBusy(true); setSaid('Working…');
    try { setSaid((await ask(link, '/do', { do: 'radio', node, action, card: card.card })).said.said); } catch (e) { setSaid(e.message); }
    setBusy(false);
  };
  const test = async (name) => { try { await ask(link, '/do', { do: 'ways', node: name }); setSaid(''); } catch (e) { setSaid(e.message); } };
  if (!got) return <section className="network" data-testid="desk-network"><p role="status">{said || 'Reading…'}</p></section>;
  const count = Math.max(1, Math.ceil((got.end - got.start) / got.step));
  const home = nodes.find((n) => n.state === 'here')?.name || 'this computer';
  const computers = [{ name: 'here', called: home, cards: mine }, ...others.map((n) => ({ name: n.name, called: n.name, cards: n.radios, node: n }))];
  // The verdict: what needs you, the worst first. Lost pings are known only here, all else also on the line at the top.
  const lossy = others.flatMap((n) => {
    const used = got.nodes[n.name]?.now?.rows.find((r) => r.key === got.nodes[n.name].now.now);
    return used?.loss >= 10 ? [{ rank: 1, kind: 'warn', key: `${n.name} loss`, node: n.name, text: `${used.loss} % of the pings to ${n.name} were lost in the last 2 minutes` }] : [];
  });
  const openNow = (name) => opened[name] ?? verdict.some((v) => v.node === name && !hidden.includes(v.key));
  const verdict = [...attention(nodes, mine).filter((v) => v.where === 'network'), ...lossy].sort((a, b) => a.rank - b.rank);
  const marks = happened(got.marks);
  const from = (i) => got.start + i * got.step;
  // Listened to on the whole block, not on each line: the numbers beside it change under the pointer, and lines may move.
  const move = (e) => { const box = e.currentTarget.querySelector('.lane').getBoundingClientRect(); const x = (e.clientX - box.left) / box.width; setAt(x < 0 || x >= 1 ? null : Math.floor(count * x)); };
  return <section className="network" data-testid="desk-network">
    <div data-testid="net-verdict">{verdict.length ? <ul>{verdict.map((v) => <li key={v.key} className={v.kind}>{v.kind === 'bad' ? '✖' : '⚠'} {v.text}</li>)}</ul> : <p className="ok">✔ Everything answers, each node has a reserve, and all cards are steady.</p>}</div>
    <div className="row"><label>Last <select value={span} onChange={(e) => { setSpan(Number(e.target.value)); setAt(null); }}>{SPANS.map(([s, t]) => <option key={s} value={s}>{t}</option>)}</select></label>
      <label>Show <select value={by} onChange={(e) => setBy(e.target.value)}><option value="answers">what was answered</option><option value="time">time there and back</option></select></label>
      <span className="legend">{by === 'time' ? <span><i style={{ background: TIME }} />higher is slower</span> : <span><i style={{ background: GOOD }} />answered</span>}<span><i style={{ background: LOST }} />lost</span><span><i className="line" />used then</span><span><i style={{ background: DROP, width: '.2rem' }} />card dropped out</span><span>narrow: one sign-in, not pings</span></span>
      <span className="tools">{[['Open all', true], ['Close all', false]].map(([label, to]) => <button key={label} type="button" className="small" disabled={computers.every((c) => openNow(c.name) === to)} onClick={() => fold(Object.fromEntries(computers.map((c) => [c.name, to])))}>{label}</button>)}</span></div>
    {got.why && <p className="warn">Nothing can be measured between the sign-ins: {got.why}.</p>}
    {said && <p role="status" className="said">{said}</p>}
    {computers.map(({ name, called, cards, node }) => {
      const view = got.nodes[name]?.now;
      const past = got.nodes[name]?.ways || {};
      const rows = view?.rows.filter((r) => !r.away || past[r.key]) || [];
      const away = (view?.rows.length || 0) - rows.length;
      const top = Math.max(1, max(Object.values(past).flat().filter((p) => p[1]), (p) => p[3]) || 1);
      const tried = rows.filter((r) => r.at && !r.away);
      const well = tried.filter((r) => r.ok).length;
      const list = cards?.cards || [];
      const steady = list.filter((c) => fine(c) && !c.restless).length;
      const open = openNow(name);
      const used = rows.find((r) => r.key === view.now);
      // Ways that work and are not used are the reserve: they are counted, and shown when you ask.
      const reserve = every[name] ? [] : rows.filter((r) => r.ok && r.key !== view.now && !(r.loss >= 10) && !r.held && !r.slowest);
      // The same for cards that are steady, where another one is not. A node without trouble shows all of them.
      const calm = every[name] || steady === list.length ? [] : list.filter((c) => fine(c) && !c.restless && !c.risk);
      const strip = (r) => <Strip parts={past[r.key] || []} count={count} by={by} top={top} at={open ? at : null} label={`${r.address}, last ${SPANS.find(([v]) => v === span)[1]}: ${all(r)}`} />;
      const all = (r) => { const s = sums(past[r.key] || [], got.step);
        return s.sent ? `${percent(s.got, s.sent)} answered${s.ms ? `, ${s.ms.toFixed(s.ms < 10 ? 1 : 0)} ms` : ''}${s.gap ? `, longest gap ${L.duration(s.gap)}` : ''}${s.well < s.proofs ? `; ${s.proofs - s.well} of ${s.proofs} sign-ins failed` : ''}` : s.proofs ? `${s.well} of ${s.proofs} sign-ins worked` : 'not measured yet'; };
      return <div key={name} className="netnode" data-testid="net-node">
        <div className="lanes head" onClick={() => fold({ [name]: !open })}><h4><button type="button" className="fold" aria-expanded={open} onClick={(e) => { e.stopPropagation(); fold({ [name]: !open }); }}><span aria-hidden="true">{open ? '▾' : '▸'}</span> {called}</button></h4>
          {!open && used ? strip(used) : <span />}
          <span className="dim">{[node && (node.state === 'ok' || tried.length ? `${well} of ${tried.length} ways work` : L.NODE[node.state]?.[1]), list.length > 0 && `${steady} of ${list.length} cards steady`, name === 'here' && 'this computer'].filter(Boolean).join(' · ')}</span></div>
        {open && <>
          {(rows.length > 0 || list.length > 0) && <div className="lanes" onMouseMove={move} onMouseLeave={() => setAt(null)}>{rows.filter((r) => !reserve.includes(r)).map((r) => {
            const here = at === null ? null : (past[r.key] || []).find((p) => p[0] === at);
            const then = here ? (here[1] ? `${here[2]} of ${here[1]} answered${here[3] === null ? '' : `, ${here[3]} ms`}` : here[5] ? 'the sign-in worked' : 'the sign-in failed') : 'nothing measured';
            return <React.Fragment key={r.key}><div className="way"><strong>{r.kind}{r.card && `, ${r.card}`}</strong><br /><code>{r.address}</code>{r.key === view.now && <span className="ok"> used now</span>}</div>
              {strip(r)}
              <div className="num">{at === null ? all(r) : then}{r.at && !r.ok && <span className="bad"><br />{r.why}</span>}{r.slowest && <span className="warn"><br />signing in takes {(r.ms / 1000).toFixed(1)} s, {(r.slowest[1] / 1000).toFixed(1)} s of it for {r.slowest[0]}</span>}{r.held > 0 && <span className="warn"><br />comes and goes, so it is avoided for {L.duration(Math.max(60, r.held))}</span>}</div></React.Fragment>; })}
            {list.filter((c) => !calm.includes(c)).map((c) => {
              const steps = got.nodes[name]?.cards?.[c.card] || [];
              const full = fine(c) ? c.step : 5;
              const here = at === null ? null : steps.find((p) => p[0] === at);
              const drops = (c.drops || []).map((d) => (d - got.start) / got.step).filter((d) => d >= 0 && d < count);
              const facts = [c.signal && `${c.signal} dBm`, c.again !== null && c.again !== undefined && `${c.again} % sent again`, c.router && `router ${c.router} ms`, c.quiet && 'its router ignores pings, which is no fault'].filter(Boolean).join(', ');
              return <React.Fragment key={c.card}><div className="way"><strong>{c.card}</strong><br /><span className="dim">{c.kind}{c.usb && ', USB'}{c.network && `, ${c.network}`}{c.order === 1 && ', used first'}</span></div>
                <Strip parts={steps.map(([i, least]) => [i, full, Math.min(full, least), null, 0, null])} count={count} by="answers" top={1} at={at} drops={drops} label={`${c.card}: how far it came, last ${SPANS.find(([v]) => v === span)[1]}. It dropped out ${(c.drops || []).length} times in the last hour`} />
                <div className="num">{at !== null ? (here ? `${Math.min(full, here[1])} of ${full} steps worked` : 'nothing measured') : <><span className={!fine(c) || c.restless ? 'warn' : 'ok'}>{!fine(c) ? 'does not work' : c.restless ? 'unstable' : 'steady'}</span>{c.drops?.length > 0 && !c.restless && `, dropped out ${c.drops.length === 1 ? 'once' : `${c.drops.length} times`} in an hour`}<br /><span className="dim">{facts}</span></>}</div></React.Fragment>; })}
            {(reserve.length > 0 || calm.length > 0) && <p className="rest dim">{[reserve.length > 0 && `${reserve.length} more ${reserve.length === 1 ? 'way works' : 'ways work'} and ${reserve.length === 1 ? 'is' : 'are'} the reserve`, calm.length > 0 && `${calm.map((c) => c.card).join(', ')} ${calm.length === 1 ? 'is' : 'are'} steady`].filter(Boolean).join('; ')}. <button type="button" className="small" onClick={() => setEvery({ ...every, [name]: true })}>Show all</button></p>}
            <span /><div className="axis"><span>{clock(got.start, span > 43200)}</span><strong>{at === null ? '' : `${clock(from(at), span > 43200)} to ${clock(from(at + 1), span > 43200)}`}</strong><span>now</span></div><span /></div>}
          {view?.slow && <p className="warn" data-testid="net-slow">{view.slow}</p>}
          {away > 0 && <p className="dim">{away} more of its addresses {away === 1 ? 'is' : 'are'} in networks that this computer, or the node in between, is not in now, so {away === 1 ? 'it says' : 'they say'} nothing about {called}.</p>}
          {list.length > 0 ? <ul className="netcards">{list.filter((c) => !fine(c) || c.restless || c.risk).map((c) => <Card key={c.card} card={c} node={name} called={called} asleep={cards.asleep || []} causes={cards.causes || []} onAct={act} busy={busy} />)}</ul>
            : <p className="dim">{cards?.why || (node && node.state !== 'ok' ? 'Its network cards are shown when it answers.' : 'Its network cards are being read…')}</p>}
          {cards?.causes?.length > 0 && <details><summary>What its journal said about its cards in the last hour</summary><ul>{cards.causes.map((c) => <li key={c.card + c.what}>{c.card || 'Not said which card'}: {c.what}, {c.times} times<pre className="wrap">{c.line}</pre></li>)}</ul></details>}
          {node && <Ways node={node} busy={busy} onTest={() => test(name)} />}</>}</div>;
    })}
    <details><summary>How a way is chosen</summary><p className="dim">When the used way to a node fails, the helper takes the next one that proves to be that node: ssh compares its key, so another computer at the same address is refused. The usual address is used again after three good tests in a row, and one that comes and goes is left alone until it has been steady for a while.</p></details>
    {got.marks.length > 0 && <details open={marks.length < 6}><summary>What happened: {got.marks.length === 200 ? 'the last 200 changes' : `${got.marks.length} ${got.marks.length === 1 ? 'change' : 'changes'}`}</summary><ul data-testid="net-marks">{marks.map((m) => <li key={`${m.node}${m.at}${m.text}`} onMouseEnter={() => setAt(Math.floor((m.at - got.start) / got.step))} onMouseLeave={() => setAt(null)}>
      <span className="dim">{clock(m.at, span > 43200)}</span> <strong>{m.node === 'here' ? home : m.node}</strong> {m.who === 'connections' ? <span className={m.level <= 3 ? 'bad' : m.level === 4 ? 'warn' : ''}>{m.text.replace(new RegExp(`^${m.node} (?=is now)`), '')}{m.times > 1 && ` (${m.times} times since ${clock(m.first, span > 43200)})`}</span>
        : <details className="said-by"><summary className={m.level <= 3 ? 'bad' : m.level === 4 ? 'warn' : ''}>Wi-Fi watchdog: {m.short}{m.times > 1 && `, ${m.times} times since ${clock(m.first, span > 43200)}`}</summary><code>{m.text}</code></details>}</li>)}</ul></details>}
  </section>;
}
