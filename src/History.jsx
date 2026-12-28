import React, { useEffect, useMemo, useRef, useState } from 'react';
import { area, curveMonotoneX, line, max, scaleSqrt, scaleTime, timeFormat } from 'd3';
import Messages from './Messages.jsx';
import Repeats from './Repeats.jsx';
import { sure } from './sure.js';

// What was recorded, on one time line for all nodes: processors and memory in %, and below how many messages came.
// Ref: https://d3js.org/d3-scale/time and https://d3js.org/d3-shape/line
export const SPANS = [[900, '15 minutes'], [3600, 'hour'], [21600, '6 hours'], [86400, 'day'], [604800, '7 days']];
const [LEFT, HEAD, PLOT, STRIP, LOW] = [44, 20, 62, 24, 12];
const ROW = HEAD + PLOT + STRIP + LOW;
const CPU = '#338ced';
const MEM = '#e76624';
const clock = timeFormat('%H:%M:%S');
const dated = timeFormat('%d %b, %H:%M:%S');
const y = (v) => HEAD + PLOT - (v / 100) * PLOT;

export default function History({ link, ask, names, called, span, setSpan, newer, recording, onMoment, onProgram, share, mb }) {
  const [got, setGot] = useState(null);
  const [busy, setBusy] = useState([]);
  const [part, setPart] = useState(null); // the time that was chosen with the mouse: [from, to]
  const [at, setAt] = useState(null); // where the pointer is
  const [mark, setMark] = useState(null); // the moment that was clicked
  const [only, setOnly] = useState(null);
  const [turn, setTurn] = useState(0);
  const [said, setSaid] = useState('');
  const svg = useRef(null);
  const words = useRef(null);
  const whole = useRef(null);
  const [W, setW] = useState(900); // as wide as there is room, so that letters keep their size
  const drag = useRef(null);
  const nodes = names.join();

  useEffect(() => { const tick = setInterval(() => { if (!document.hidden) setTurn((n) => n + 1); }, Math.max(10, span / 600) * 1000); return () => clearInterval(tick); }, [span]); // a long time changes slowly, and is more to read
  useEffect(() => {
    const stop = new AbortController();
    const end = Date.now() / 1000;
    const q = (what, from, to) => ask(link, `/history?${new URLSearchParams({ ask: what, nodes, start: from, end: to })}`, undefined, stop.signal);
    Promise.all([q('timeline', end - span, end), q('busiest', ...(part || [end - span, end]))]).then(([a, b]) => { setGot(a); setBusy(b); }).catch((e) => { if (!stop.signal.aborted) setSaid(e.message); });
    return () => stop.abort();
  }, [link, nodes, span, turn, part]);

  useEffect(() => {
    const size = new ResizeObserver(([e]) => setW(Math.max(260, Math.round(e.contentRect.width))));
    size.observe(whole.current);
    return () => size.disconnect();
  }, []);
  const shown = names.filter((n) => got?.nodes[n]);
  const x = useMemo(() => scaleTime().domain(got ? [got.start * 1000, got.end * 1000] : [0, 1]).range([LEFT, W - 8]), [got, W]);
  const ticks = Math.max(3, Math.round(W / 110));
  const tall = shown.length * ROW + 18;
  const when = (n) => (got.start + (n + 0.5) * got.step) * 1000;
  // A line ends where nothing was recorded; it does not go on as if something had been.
  const cut = (rows) => rows.flatMap((r, n) => (n && r[0] - rows[n - 1][0] > Math.max(1, 25 / got.step) ? [[r[0] - 0.5, null, null, null, null], r] : [r]));
  const most = got ? max(shown.flatMap((n) => got.nodes[n].said.map((s) => s[1] + s[2] + s[3]))) || 1 : 1;
  const high = scaleSqrt().domain([0, most]).range([0, STRIP]);

  const place = (e) => { const r = svg.current.getBoundingClientRect(); return Math.max(got.start, Math.min(got.end, x.invert(((e.clientX - r.left) / r.width) * W) / 1000)); };
  const move = (e) => { const t = place(e); setAt(t); if (drag.current !== null && Math.abs(x(t * 1000) - x(drag.current * 1000)) > 6) setPart([drag.current, t].sort((a, b) => a - b)); };
  const down = (e) => { if (e.button) return; drag.current = place(e); svg.current.setPointerCapture(e.pointerId); };
  const up = (e) => {
    if (drag.current === null) return;
    const t = place(e);
    if (Math.abs(x(t * 1000) - x(drag.current * 1000)) <= 6) setMark(t); else { setPart([drag.current, t].sort((a, b) => a - b)); setOnly(null); }
    drag.current = null;
  };
  const key = (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') setAt((t) => Math.max(got.start, Math.min(got.end, (t ?? got.end) + (e.key === 'ArrowLeft' ? -got.step : got.step))));
    else if (e.key === 'Enter' && at) setMark(at);
    else return;
    e.preventDefault(); e.stopPropagation();
  };
  const reading = at && got && shown.map((n) => {
    const b = Math.floor((at - got.start) / got.step);
    const near = (rows, far) => rows.reduce((best, r) => (Math.abs(r[0] - b) <= far && (!best || Math.abs(r[0] - b) < Math.abs(best[0] - b)) ? r : best), null);
    return { n, health: near(got.nodes[n].health, Math.max(1, 20 / got.step)), told: near(got.nodes[n].said, 0) };
  });
  const from = part ? part[0] : got ? got.start : 0;
  const record = async () => { try { await ask(link, '/do', { do: 'record', on: !recording }); } catch (e) { setSaid(e.message); } };
  const forget = async () => {
    if (!await sure('Delete everything that was recorded here, of all nodes? The journals on the nodes stay as they are.')) return;
    try { await ask(link, '/do', { do: 'forget' }); setPart(null); setMark(null); setTurn((n) => n + 1); setSaid('The history is empty.'); } catch (e) { setSaid(e.message); }
  };
  const top = max(busy, (r) => r.cpu) || 1;

  return <div data-testid="history" ref={whole}>
    <div className="row"><label className="check">The last<select value={span} onChange={(e) => { setSpan(Number(e.target.value)); setPart(null); setMark(null); setOnly(null); }}>{SPANS.map(([s, name]) => <option key={s} value={s}>{name}</option>)}</select></label>
      <button type="button" className="small" aria-pressed={recording} title="A quiet connection to each node stays open, also when no page is. It costs each node a few percent of one processor" onClick={record}>{recording ? 'Recording all the time' : 'Record all the time'}</button>
      <button type="button" className="small" onClick={forget}>Delete the history</button>
      <span className="keys"><i className="line" style={{ background: CPU }} />processors <i className="line" style={{ background: MEM }} />memory <i style={{ background: '#dc3c3d' }} />✖ errors <i style={{ background: '#fbb315' }} />⚠ warnings <i style={{ background: '#64748b' }} />other messages</span></div>
    {!recording && <p className="dim">Processors and memory are recorded while this task manager is open. Messages of the last 24 hours come from the journal of each node.</p>}
    {got?.trouble && <p className="warn">The history cannot be written: {got.trouble}</p>}
    {got && <div className="over"><svg ref={svg} className="time" viewBox={`0 0 ${W} ${tall}`} tabIndex="0" role="group" aria-label="Processors, memory and messages over time. Arrow keys move, Enter chooses a moment." onPointerMove={move} onPointerDown={down} onPointerUp={up} onPointerLeave={() => { if (drag.current === null) setAt(null); }} onKeyDown={key}>
      {part && <rect x={x(part[0] * 1000)} width={Math.max(1, x(part[1] * 1000) - x(part[0] * 1000))} y="0" height={tall - 18} fill="#38bdf8" opacity="0.14" />}
      {shown.map((n, i) => {
        const { health, said: told } = got.nodes[n];
        const rows = cut(health);
        const way = (c) => line().defined((r) => r[c] !== null).x((r) => x(when(r[0]))).y((r) => y(Math.min(100, r[c]))).curve(curveMonotoneX)(rows);
        const wide = Math.max(1.5, Math.min(24, x(when(1)) - x(when(0)) - 1));
        return <g key={n} transform={`translate(0 ${i * ROW})`} data-testid="time-node"><text x={LEFT} y="13" fontWeight="600">{called(n)}</text>
          {!health.length && <text x={LEFT + 110} y="13">nothing recorded in this time yet</text>}
          {[0, 50, 100].map((v) => <g key={v}><line x1={LEFT} x2={W - 8} y1={y(v)} y2={y(v)} stroke="#1e293b" /><text x={LEFT - 5} y={y(v) + 4} textAnchor="end">{v}{v === 100 ? ' %' : ''}</text></g>)}
          <path d={area().defined((r) => r[1] !== null).x((r) => x(when(r[0]))).y0(y(0)).y1((r) => y(Math.min(100, r[1]))).curve(curveMonotoneX)(rows) || ''} fill={CPU} opacity="0.1" />
          <path d={way(3) || ''} fill="none" stroke={MEM} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" /><path d={way(1) || ''} fill="none" stroke={CPU} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {told.map(([b, bad, odd, rest]) => { // the height is for all; errors are at least 3 high, so that one is never lost among many others
            const all = high(bad + odd + rest);
            const size = [[bad, '#dc3c3d'], [odd, '#fbb315'], [rest, '#64748b']].map(([v, c]) => [v && Math.max(3, (all * v) / (bad + odd + rest)), c]);
            let foot = HEAD + PLOT + STRIP + 6;
            return <g key={b}>{size.map(([h, c]) => { foot -= h; return h ? <rect key={c} x={x(when(b)) - wide / 2} width={wide} y={foot} height={Math.max(1, h - 0.6)} fill={c} /> : null; })}</g>;
          })}</g>;
      })}
      {x.ticks(ticks).map((t) => <text key={+t} x={x(t)} y={tall - 4} textAnchor="middle">{x.tickFormat(ticks, span > 90000 ? '%d %b' : '%H:%M')(t)}</text>)}
      {got.peaks.filter((p) => p.what === 'cpu' ? p.value > 5 : true).map((p) => { const i = shown.indexOf(p.node); const v = p.what === 'cpu' ? p.value : (100 * p.value) / p.total; return i < 0 ? null : <circle key={p.node + p.what} cx={x(p.at * 1000)} cy={i * ROW + y(Math.min(100, v))} r="4" fill={p.what === 'cpu' ? CPU : MEM} stroke="#0b101b" strokeWidth="2" />; })}
      {mark && <line x1={x(mark * 1000)} x2={x(mark * 1000)} y1="0" y2={tall - 18} stroke="#fbbf24" strokeWidth="1.5" />}
      {at && <line x1={x(at * 1000)} x2={x(at * 1000)} y1="0" y2={tall - 18} stroke="#94a3b8" />}</svg>
      {reading && <div className="tip" style={{ top: 0, ...((x(at * 1000) / W) > 0.6 ? { right: `${100 - (x(at * 1000) / W) * 100 + 1}%` } : { left: `${(x(at * 1000) / W) * 100 + 1}%` }) }}><strong>{(span > 80000 ? dated : clock)(at * 1000)}</strong>
        {reading.map(({ n, health: h, told }) => <div key={n}>{called(n)}: {h ? <><strong>{share(h[1])}</strong> <i className="line" style={{ background: CPU }} />{h[2] > h[1] + 5 && ` up to ${share(h[2])}`}, <strong>{share(h[3])}</strong> <i className="line" style={{ background: MEM }} /></> : 'not recorded'}{told && `; ${told[1]} errors, ${told[2]} warnings, ${told[3]} others`}</div>)}</div>}</div>}
    <div className="row"><span className="dim">Drag over a time to see only that; click a moment.</span>
      {mark && <span className="tools"><strong>{dated(mark * 1000)}</strong><button type="button" className="small primary" onClick={() => onMoment(mark)}>See that moment in 3D</button>
        <button type="button" className="small" onClick={() => { setPart([mark - 60, mark + 60]); setOnly({ level: 7, group: false }); }}>All messages around it</button></span>}
      {part && <span className="tools"><strong>{dated(part[0] * 1000)} to {clock(part[1] * 1000)}</strong><button type="button" className="small" onClick={() => { setPart(null); setOnly(null); }}>The whole time again</button></span>}
      {only?.program && <span className="tools"><strong>Only {only.program}</strong><button type="button" className="small" onClick={() => setOnly(null)}>All programs</button></span>}</div>
    {got?.peaks.length > 0 && <div className="row" data-testid="peaks"><span className="dim">Go to the most:</span>{got.peaks.map((p) => <button key={p.node + p.what} type="button" className="small" title={dated(p.at * 1000)} onClick={() => { setMark(p.at); setPart([p.at - 60, p.at + 60]); setOnly({ level: 7, group: true }); }}>{called(p.node)} {p.what === 'cpu' ? `work, ${share(p.value)}` : `memory, ${mb(p.value)}`}</button>)}</div>}
    {busy.length > 0 && <><h4>What used the processors</h4><ol className="bars" data-testid="busiest">{busy.map((r) => <li key={`${r.node}:${r.name}`}><button type="button" className="title" title={`Messages of ${r.name}. ${r.command}`} aria-pressed={only?.program === r.name} onClick={() => setOnly(only?.program === r.name ? null : { program: r.name, level: 7 })}>{r.name}{names.length > 1 && <small> {called(r.node)}</small>}</button>
      <span className="bar"><i style={{ width: `${(100 * r.cpu) / top}%` }} /></span>{r.before != null && Math.abs(r.cpu - r.before) >= 5 && <small title="Compared with the same length of time before">{r.cpu > r.before ? '▲' : '▼'} {share(Math.abs(r.cpu - r.before))}</small>}<span title={`At most ${share(r.peak)} and ${mb(r.mem)}${r.runs > 1 ? `; started ${r.runs} times` : ''}`}>{share(r.cpu)}</span></li>)}</ol></>}
    {got && <Repeats link={link} ask={ask} names={names} called={called} start={Math.floor(from)} end={part ? part[1] : 0} newer={`${turn}`} onSender={(r) => { setOnly({ level: 7, group: true, find: /\d\.scope$/.test(r.unit) || !r.unit ? r.said[0].who : r.unit }); words.current?.scrollIntoView({ block: 'start' }); }} />}
    <h4 ref={words}>What was said, word for word</h4>
    {got && <Messages link={link} ask={ask} names={names} called={called} start={Math.floor(from)} end={part ? part[1] : 0} newer={`${newer}`} only={only} onProgram={onProgram} onAround={(m) => { setPart([m.last - 60, m.last + 60]); setMark(m.last); setOnly({ level: 7, group: false }); }} />}
    {got && <p className="dim">{got.first ? `Recorded since ${dated(got.first * 1000)}, ` : ''}{mb(Math.max(1, Math.round(got.size / 1048576)))} in data/history.db on this computer. The oldest goes after 7 days. It is never sent anywhere.</p>}
    {said && <p role="status" className="said">{said}</p>}</div>;
}
