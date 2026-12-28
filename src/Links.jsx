import React, { useEffect, useMemo, useRef, useState } from 'react';
import { linkHorizontal, max, scaleSqrt } from 'd3';
import Messages from './Messages.jsx';
import { SPANS } from './History.jsx';

// Which program on one node talks to which one on another: scripts/links.py measures, Feeds.links in scripts/control.py
// brings the two ends of each connection together. Now, or on average over a time from the history.
// Ref: https://d3js.org/d3-shape/link
const [HEAD, HIGH, PAD, WIDE] = [30, 26, 7, 168];
const idOf = (l) => [l.node, l.name, l.run, l.other, l.oname, l.orun, l.port].join('|');

export default function Links({ link, ask, names, called, list, newer, onProgram, net }) {
  const [span, setSpan] = useState(0); // 0: now
  const [all, setAll] = useState(false); // also what is not one of your nodes
  const [got, setGot] = useState(null);
  const [said, setSaid] = useState('');
  const [picked, setPicked] = useState('');
  const [over, setOver] = useState('');
  const [W, setW] = useState(900);
  const box = useRef(null);
  const mine = useRef({}).current;
  const nodes = names.join();
  const dayAgo = useMemo(() => Math.floor(Date.now() / 1000 - 86400), []);

  useEffect(() => {
    const stop = new AbortController();
    const look = () => { if (!document.hidden) ask(link, `/history?${new URLSearchParams({ ask: 'links', nodes, ...(span ? { start: Date.now() / 1000 - span } : {}) })}`, undefined, stop.signal).then((r) => { setGot(r); setSaid(''); }).catch((e) => { if (!stop.signal.aborted) setSaid(e.message); }); };
    look();
    const tick = setInterval(look, span ? 15000 : 4000);
    return () => { clearInterval(tick); stop.abort(); };
  }, [link, nodes, span]);
  useEffect(() => {
    const size = new ResizeObserver(([e]) => setW(Math.max(300, Math.round(e.contentRect.width))));
    size.observe(box.current);
    return () => size.disconnect();
  }, []);

  const shown = (got?.links || []).filter((l) => all || l.other);
  const columns = [...names, ...(all ? [''] : [])];
  const wide = Math.min(WIDE, (W - 10) / columns.length - 24);
  const left = (n) => (columns.length < 2 ? 0 : (n * (W - wide)) / (columns.length - 1));
  // One box for each program that has a connection, the busiest at the top.
  const boxes = new Map();
  shown.forEach((l) => [[l.node, l.name, l.run], [l.other, l.oname, l.orun]].forEach(([n, name, run]) => {
    const id = `${n}|${name}|${run}`;
    const b = boxes.get(id) || { id, node: n, name, run, sum: 0 };
    b.sum += l.up + l.down;
    boxes.set(id, b);
  }));
  const rows = columns.map((n) => [...boxes.values()].filter((b) => b.node === n).sort((a, b) => b.sum - a.sum || a.name.localeCompare(b.name)).slice(0, 14));
  rows.forEach((col, c) => col.forEach((b, r) => { b.x = left(c); b.y = HEAD + r * (HIGH + PAD); b.c = c; }));
  const thick = scaleSqrt().domain([0, Math.max(12500, max(shown, (l) => l.up + l.down) || 0)]).range([1.5, 16]);
  const curve = linkHorizontal();
  const gap = columns.length > 1 ? left(1) - wide : 0;
  let lane = 0;
  const lines = shown.map((l) => {
    const [a, b] = [boxes.get(`${l.node}|${l.name}|${l.run}`), boxes.get(`${l.other}|${l.oname}|${l.orun}`)];
    if (a?.x === undefined || b?.x === undefined) return null;
    const right = b.c > a.c;
    if (Math.abs(b.c - a.c) > 1) { // below the boxes between them, so that it does not seem to end there
      const [p, q] = right ? [a, b] : [b, a];
      const under = HEAD + Math.max(...rows.slice(p.c + 1, q.c).map((c) => c.length)) * (HIGH + PAD) + 8 + (lane % 6) * 7;
      lane += 1;
      const [x1, y1, x2, y2] = [p.x + wide, p.y + HIGH / 2, q.x, q.y + HIGH / 2];
      return { l, id: idOf(l), way: `M${x1},${y1}C${x1 + gap / 2},${y1} ${x1 + gap / 2},${under} ${x1 + gap},${under}H${x2 - gap}C${x2 - gap / 2},${under} ${x2 - gap / 2},${y2} ${x2},${y2}` };
    }
    return { l, id: idOf(l), way: curve({ source: [a.x + (right ? wide : 0), a.y + HIGH / 2], target: [b.x + (right ? 0 : wide), b.y + HIGH / 2] }) };
  }).filter(Boolean);
  const tall = HEAD + Math.max(1, ...rows.map((c) => c.length)) * (HIGH + PAD) + (lane ? 14 + Math.min(6, lane) * 7 : 4);
  const one = shown.find((l) => idOf(l) === picked);
  const state = (b) => list.find((r) => r.node === b.node && `${r.pid}:${r.start}` === b.run);
  const short = (text) => (text.length * 7.2 > wide - 14 ? `${text.slice(0, Math.floor((wide - 22) / 7.2))}…` : text);
  const pick = (id) => setPicked(id === picked ? '' : id);
  const bright = one ? picked : over;

  return <div data-testid="links" ref={box}>
    <div className="row"><label className="check">Show<select value={span} onChange={(e) => { setSpan(Number(e.target.value)); setPicked(''); }}><option value="0">now</option>{SPANS.map(([s, name]) => <option key={s} value={s}>on average, the last {name}</option>)}</select></label>
      <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Also the Internet and other devices</label>
      <span className="dim">A line is a connection, as thick as it carries data. Choose one to see both ends.</span></div>
    {Object.entries(got?.why || {}).map(([n, why]) => <p key={n} className="warn">{called(n)}: {why}</p>)}
    {got && !shown.length && <p className="dim">No program of these nodes talks to one on another{span ? ' in this time, as far as it was recorded' : ' now'}. {names.length < 2 && 'Choose All nodes to see connections between them.'}</p>}
    {shown.length > 0 && <svg className="time links" viewBox={`0 0 ${W} ${tall}`} role="group" aria-label="Connections between programs. The table below has the same.">
      {columns.map((n, c) => <text key={n || 'out'} x={left(c) + wide / 2} y="17" textAnchor="middle" fontWeight="600">{n ? called(n) : 'elsewhere'}</text>)}
      {lines.map(({ l, id, way }) => <g key={id} data-testid="link-line" onClick={() => pick(id)} onPointerEnter={() => setOver(id)} onPointerLeave={() => setOver('')}>
        <path d={way} fill="none" stroke="transparent" strokeWidth="24" />
        <path d={way} fill="none" stroke={l.other ? '#00a888' : '#64748b'} strokeWidth={thick(l.up + l.down)} opacity={bright ? (bright === id ? 1 : 0.18) : 0.75} strokeLinecap="round" /></g>)}
      {rows.flat().map((b) => { const r = state(b); return <g key={b.id} className="box" transform={`translate(${b.x} ${b.y})`} role="button" tabIndex={r ? 0 : -1} aria-label={`${b.name} on ${b.node ? called(b.node) : 'elsewhere'}`} onClick={() => r && onProgram({ node: b.node, run: b.run, program: b.name, who: b.name })} onKeyDown={(e) => { if (e.key === 'Enter' && r) onProgram({ node: b.node, run: b.run, program: b.name, who: b.name }); }}>
        <rect width={wide} height={HIGH} rx="5" fill={r ? '#1e3a5f' : '#1e293b'} /><text x="7" y="17">{r?.bad ? '✖ ' : r?.odd ? '⚠ ' : ''}{short(b.name)}</text><title>{b.name}{r ? `: ${r.command}` : ''}</title></g>; })}</svg>}
    {shown.length > 0 && <div className="wide"><table><thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">There</th><th scope="col">Back</th><th scope="col" title="There and back again, in milliseconds">Way</th><th scope="col" title="Parts of the data that were lost on the way and sent once more">Sent again</th><th scope="col">Connections</th></tr></thead>
      <tbody>{shown.slice(0, 40).map((l) => <tr key={idOf(l)} className={idOf(l) === picked ? 'active' : ''}><td><button type="button" className="title" onClick={() => pick(idOf(l))}>{l.name} <small>{called(l.node)}</small></button></td>
        <td>{l.oname} {l.other && <small>{called(l.other)}</small>}{l.port > 0 && <small>, port {l.port}</small>}</td><td>{net(l.up)}</td><td>{net(l.down)}</td><td>{l.rtt === null ? '' : `${l.rtt < 10 ? l.rtt.toFixed(1) : Math.round(l.rtt)} ms`}</td><td>{l.again || ''}</td><td>{l.n}</td></tr>)}</tbody></table></div>}
    {one && <div className="more both" data-testid="link-more">{[[one.node, one.name, one.run], [one.other, one.oname, one.orun]].filter(([n]) => n).map(([n, name, run], i) => <div key={n + i}>
      <h4>{name} on {called(n)} <button type="button" className="small" onClick={() => onProgram({ node: n, run, program: name, who: name })}>Control it</button></h4>
      {run ? <Messages link={link} ask={ask} names={[n]} called={called} start={dayAgo} newer={newer} only={mine[run] ||= { run }} key={run} short /> : <p className="dim">It belongs to somebody else there, so which process it is and what it said is not known.</p>}</div>)}</div>}
    {said && <p role="status" className="said">{said}</p>}</div>;
}
