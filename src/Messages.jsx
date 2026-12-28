import React, { useEffect, useState } from 'react';

// What the system and the programs of the nodes said, word for word, from the history that scripts/history.py keeps.
// Levels are those of syslog: https://www.rfc-editor.org/rfc/rfc5424#section-6.2.1
export const WORDS = ['emergency', 'alert', 'critical', 'error', 'warning', 'notice', 'info', 'debug'];
export const weight = (level) => (level <= 3 ? 'bad' : level === 4 ? 'warn' : 'dim');
// "about every 10 s", for what comes again and again.
export const often = (m) => { const each = (m.last - m.at) / Math.max(1, m.times - 1); return m.times < 5 || each < 1 || each >= 7200 ? '' : each < 100 ? `, about every ${Math.round(each)} s` : `, about every ${Math.round(each / 60)} min`; };
export const day = (at) => new Date(at * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });

// A level that was not the sender's: found in the words of a file, or of a message that was sent as an everyday one.
export const sent = (m) => (m.guess > 1 ? ` (sent as ${WORDS[m.guess]})` : m.guess ? ' (guessed from its words)' : '');

export default function Messages({ link, ask, names, called, start, end, newer, only, onProgram, onAround, short }) {
  const [level, setLevel] = useState(short ? 5 : 4);
  const [find, setFind] = useState('');
  const [group, setGroup] = useState(true);
  const [most, setMost] = useState(short ? 5 : 50);
  const [got, setGot] = useState(null);
  const [said, setSaid] = useState('');
  const nodes = names.join();
  useEffect(() => { if (!short) { setLevel(only?.level ?? 4); setGroup(only?.group !== false); if (only) setFind(only.find || ''); } }, [only, short]);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      const want = new URLSearchParams({ ask: 'messages', nodes, start, ...(end ? { end } : {}), level, find, program: only?.program || '', run: only?.run || '', group: group ? 'yes' : 'no', most });
      ask(link, `/history?${want}`, undefined, stop.signal).then((r) => { setGot(r); setSaid(''); }).catch((e) => { if (!stop.signal.aborted) setSaid(e.message); });
    }, 250); // not at every letter
    return () => { clearTimeout(wait); stop.abort(); };
  }, [link, nodes, start, end, level, find, group, most, newer, only]);

  const copy = async (m) => {
    try { await navigator.clipboard.writeText(`${new Date(m.last * 1000).toISOString()} ${called(m.node)} ${m.who}${m.pid ? `[${m.pid}]` : ''} ${WORDS[m.level]}${sent(m)}: ${m.text}`); setSaid('Copied, with time, node and sender.'); } catch (e) { setSaid(e.message); }
  };
  return <div className="messages" data-testid="messages">
    {!short && <div className="row"><label>Show<select value={level} onChange={(e) => setLevel(Number(e.target.value))}><option value="3">errors</option><option value="4">errors and warnings</option><option value="7">everything</option></select></label>
      <input aria-label="Find in messages" placeholder="Find words in messages, a program, unit, node or number" value={find} spellCheck="false" onChange={(e) => setFind(e.target.value)} />
      <label className="check"><input type="checkbox" checked={group} onChange={(e) => setGroup(e.target.checked)} />Alike ones together</label></div>}
    {got && !got.rows.length && <p className="dim">{short ? 'It said nothing in the last 24 hours that was recorded here.' : `No ${level <= 3 ? 'errors' : level === 4 ? 'errors or warnings' : 'messages'} in this time${find || only?.program ? ' that fit' : ''}.`}</p>}
    <ul className="log said-list">{got?.rows.map((m) => <li key={m.id}>
      <div className="bar"><span><strong className={weight(m.level)}>{m.level <= 3 ? '✖ ' : m.level === 4 ? '⚠ ' : ''}{WORDS[m.level]}{sent(m)}</strong> {called(m.node)}: {m.who}{m.pid > 0 && `[${m.pid}]`}{m.program && m.program !== m.who && ` of ${m.program}`}{m.unit && m.unit !== m.who && `, ${m.unit}`}
        {' '}<time dateTime={new Date(m.last * 1000).toISOString()}>{day(m.last)}</time>{m.times > 1 && <strong> × {m.times.toLocaleString()} since {day(m.at)}{often(m)}</strong>}</span>
        <span className="tools"><button type="button" className="small" onClick={() => copy(m)}>Copy</button>
          {onAround && <button type="button" className="small" title="All messages of this node, one minute before and after" onClick={() => onAround(m)}>What else happened then</button>}
          {onProgram && (m.program || m.pid > 0) && <button type="button" className="small" onClick={() => onProgram(m)}>{m.program || m.who}</button>}</span></div>
      <pre className="wrap" title={m.source}>{m.text || '(no text)'}</pre></li>)}</ul>
    {got?.more && <button type="button" className="small" onClick={() => setMost((n) => Math.min(500, n * 4))}>{most >= 500 ? 'Choose a shorter time or find words to see the rest' : 'Show more'}</button>}
    {said && <p role="status" className="said">{said}</p>}</div>;
}
