import React, { useEffect, useRef, useState } from 'react';

// The desktop of another node, live, with mouse and keyboard. scripts/screen.py on that node makes the pictures and
// presses the keys; they come through ssh and the helper on this computer.
// One picture and one message of input are on their way at a time, so a slow connection skips pictures and does not lag.
const MODIFIERS = ['Shift', 'Control', 'Alt', 'Meta'];

export default function Screen({ link, node, ask, onClose }) {
  const [state, setState] = useState('');
  const [using, setUsing] = useState(false);
  const [round, setRound] = useState(0);
  const canvas = useRef(null);
  const frame = useRef(null);
  const by = useRef('');
  const queue = useRef([]);
  const sending = useRef(false);

  useEffect(() => {
    const stop = new AbortController();
    by.current = Array.from(crypto.getRandomValues(new Uint8Array(8)), (n) => n.toString(16).padStart(2, '0')).join('');
    queue.current = [];
    setState(`Connecting to ${node}…`);
    (async () => {
      let first = true;
      try {
        while (!stop.signal.aborted) {
          if (document.hidden) { await new Promise((ok) => { setTimeout(ok, 500); }); first = true; continue; } // nobody is looking
          const res = await fetch(`http://127.0.0.1:${link.port}/screen?node=${node}&by=${by.current}${first ? '&full=1' : ''}`, { headers: { Authorization: `Bearer ${link.key}` }, signal: stop.signal });
          if (!res.ok) throw new Error((await res.json()).error);
          const data = new Uint8Array(await res.arrayBuffer());
          let at = data.indexOf(10) + 1;
          const { w, h, rects } = JSON.parse(new TextDecoder().decode(data.subarray(0, at)));
          const pictures = await Promise.all(rects.map(([, , , , size]) => { at += size; return createImageBitmap(new Blob([data.subarray(at - size, at)], { type: 'image/png' })); }));
          const to = canvas.current;
          if (!to || stop.signal.aborted) return;
          if (to.width !== w || to.height !== h) { to.width = w; to.height = h; }
          const draw = to.getContext('2d');
          rects.forEach(([x, y], i) => { draw.drawImage(pictures[i], x, y); pictures[i].close(); });
          if (first) { first = false; setState(''); }
        }
      } catch (e) { if (!stop.signal.aborted) { setState(e.message); setUsing(false); } }
    })();
    return () => stop.abort();
  }, [link, node, round]);

  const flush = async () => {
    if (sending.current) return;
    sending.current = true;
    while (queue.current.length) {
      try { await ask(link, '/do', { do: 'input', by: by.current, events: queue.current.splice(0, 100) }); } catch (e) { queue.current = []; setUsing(false); setState(e.message); }
    }
    sending.current = false;
  };
  const send = (...event) => {
    const old = queue.current;
    if (event[0] === 'move' && old.at(-1)?.[0] === 'move') old.pop(); // only the last place matters
    old.push(event);
    flush();
  };
  const move = (e) => {
    const box = canvas.current.getBoundingClientRect();
    const { width, height } = canvas.current;
    const scale = Math.min(box.width / width, box.height / height); // full screen can leave bars at the sides
    send('move', Math.round((e.clientX - box.left - (box.width - width * scale) / 2) / scale), Math.round((e.clientY - box.top - (box.height - height * scale) / 2) / scale));
  };
  const live = useRef(false);
  live.current = using;
  // React listens to the wheel without the right to stop the page from scrolling, so listen here.
  useEffect(() => {
    const el = canvas.current;
    let turned = 0;
    const wheel = (e) => {
      if (!live.current) return;
      e.preventDefault();
      turned += e.deltaMode ? e.deltaY * 40 : e.deltaY;
      while (Math.abs(turned) >= 50) { const n = turned > 0 ? 5 : 4; send('button', n, 1); send('button', n, 0); turned -= Math.sign(turned) * 100; if (Math.abs(turned) < 100) { turned = 0; } }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, []);
  const key = (e, down) => {
    if (!using) return;
    e.preventDefault(); e.stopPropagation();
    if (MODIFIERS.includes(e.key)) { if (!e.repeat) send('hold', e.key, down ? 1 : 0); } else if (down) send('key', e.key);
  };
  const paste = async () => {
    try { send('text', (await navigator.clipboard.readText()).slice(0, 2000)); } catch { setState('Your browser did not let the page read what you copied.'); }
  };

  return <div className="screen" ref={frame} data-testid="desk-screen">
    <div className="row bar"><strong>The desktop of {node}</strong><span className="tools">
      <button type="button" className={using ? 'small' : 'small primary'} aria-pressed={using} onClick={() => { if (using) send('up'); else canvas.current.focus(); setUsing(!using); }}>{using ? 'Stop using it' : 'Use mouse and keyboard'}</button>
      {using && <button type="button" className="small" title="Types it there, up to 2000 characters" onClick={paste}>Type what I copied</button>}
      <button type="button" className="small" onClick={() => { if (document.fullscreenElement) document.exitFullscreen(); else frame.current.requestFullscreen().then(() => navigator.keyboard?.lock?.()).catch(() => {}); }}>Full screen</button>
      <button type="button" className="small" onClick={() => { if (using) send('up'); onClose(); }}>Close the view</button></span></div>
    {state && <p role="status" className="warn">{state} {!state.startsWith('Connecting') && <button type="button" className="small" onClick={() => setRound(round + 1)}>Try again</button>}</p>}
    <canvas ref={canvas} width="1280" height="800" tabIndex={0} role="img" aria-label={`Live picture of the desktop of ${node}${using ? '. Your mouse and keyboard work there' : ''}`} className={using ? 'using' : ''}
      onPointerMove={(e) => { if (using) move(e); }}
      onPointerDown={(e) => { if (!using) return; e.preventDefault(); canvas.current.focus(); canvas.current.setPointerCapture(e.pointerId); move(e); send('button', e.button + 1, 1); }}
      onPointerUp={(e) => { if (using) { move(e); send('button', e.button + 1, 0); } }}
      onContextMenu={(e) => { if (using) e.preventDefault(); }} onKeyDown={(e) => key(e, true)} onKeyUp={(e) => key(e, false)} onBlur={() => { if (using) send('up'); }} />
  </div>;
}
