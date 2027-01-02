import React, { useEffect, useRef, useState } from 'react';
import { evenly, lag, stops } from './even.js';
import { sharper, slowHere, worth } from './sharp.js';
import { follow, newName } from './stream.js';

// The desktop of another node, live, with mouse and keyboard. scripts/screen.py on that node makes the pictures and
// presses the keys; they come through ssh and the helper on this computer.
// The page says which picture it has. The node waits when too many are on their way, so a slow connection skips
// pictures and does not lag. Only one message goes there at a time; what happens meanwhile is collected for the next.
const MODIFIERS = ['Shift', 'Control', 'Alt', 'Meta'];

// Large moving parts come as a film (VP9 or VP8), if this browser can play one.
// Ref: https://developer.mozilla.org/en-US/docs/Web/API/VideoDecoder
// The colours are mixed as in BT.601 (smpte170m), which Chromium would not guess.
const FILMS = { vp9: 'vp09.00.51.08', vp8: 'vp8' }; // the best one first
const film = (kind) => ({ codec: FILMS[kind], optimizeForLatency: true, colorSpace: { primaries: 'bt709', transfer: 'bt709', matrix: 'smpte170m', fullRange: false } });
const canPlay = async () => {
  const can = await Promise.all(Object.keys(FILMS).map(async (kind) => { try { return (await window.VideoDecoder.isConfigSupported(film(kind))).supported && kind; } catch { return false; } }));
  return can.filter(Boolean);
};
function player() {
  let next;
  let decoder;
  let playing;
  const end = () => { if (decoder && decoder.state !== 'closed') decoder.close(); };
  return {
    show: (data, kind) => new Promise((ok, no) => {
      next = { ok, no };
      if (kind !== playing) { // the node changes to VP8 when VP9 is too much work for it
        end();
        decoder = new window.VideoDecoder({ output: (picture) => next.ok(picture), error: (e) => next?.no(e) });
        decoder.configure(film(kind)); playing = kind;
      }
      // One bit in the first byte says whether it needs the pictures before it. Ref: https://www.rfc-editor.org/rfc/rfc6386#section-9.1
      // and https://storage.googleapis.com/downloads.webmproject.org/docs/vp9/vp9-bitstream-specification-v0.7-20170222-draft.pdf (6.2)
      decoder.decode(new window.EncodedVideoChunk({ type: data[0] & (kind === 'vp9' ? 4 : 1) ? 'delta' : 'key', timestamp: performance.now() * 1000, data }));
    }),
    end,
  };
}

// The older way to copy, for a browser that refuses the newer one in this frame. It works right after a key or a click.
function copyOld(text) {
  const mark = document.createElement('span');
  mark.textContent = '.';
  mark.style.cssText = 'position:fixed;opacity:0;user-select:text';
  const give = (e) => { e.preventDefault(); e.stopPropagation(); e.clipboardData.setData('text/plain', text); };
  document.body.append(mark);
  document.addEventListener('copy', give, true);
  const chosen = document.getSelection();
  chosen.selectAllChildren(mark);
  try { return document.execCommand('copy'); } catch { return false; } finally { chosen.removeAllRanges(); document.removeEventListener('copy', give, true); mark.remove(); }
}

// What the node says once in a second about its picture, in words.
const SHORT = { cpu: 'a processor', io: 'the disk', memory: 'memory' };
const LIMIT = { way: 'the way there', node: 'that computer', browser: 'this browser' };
export const inWords = (how, node) => (how ? ` ${how.film ? `Film${how.kind ? ` (${how.kind.toUpperCase()})` : ''} with ${(how.fine / 1000).toFixed(1)} Mbit/s${how.half || how.mid ? `, ${how.mid ? 'three quarters of' : 'half'} the size, since a whole one needs more ${how.limit === 'node' ? 'work' : 'of the way'}` : ''}` : `Single pictures, quality ${how.fine} of 80`}.${how.flow ? ` The way to ${node} takes about ${how.flow} Mbit/s and ${how.way} ms${how.now > how.way + 100 ? `, but pictures wait ${how.now - how.way} ms more` : ''}.` : ''}${how.packets ? ` ${how.lost || 'Less than 1'} of 100 packets get lost and are sent again.` : how.packets === false && how.film ? ' Single packets do not come through, so all goes through ssh, and each lost one holds up the rest.' : ''}${how.changes === undefined ? '' : ` The screen there changes ${how.changes} times a second${how.changes >= 8 && how.made < how.changes ? `, and ${how.made} pictures are made of that` : ''}.`} Held back by: ${LIMIT[how.limit] || 'nothing'}.${Object.keys(SHORT).filter((k) => how[k] >= 20).map((k) => ` Programs there wait for ${SHORT[k]} in ${how[k]} % of the time.`).join('')}` : '');
const seconds = (steps) => `Opened in ${Object.values(steps).reduce((a, b) => a + b, 0).toFixed(1)} s: ${Object.entries(steps).map(([k, v]) => `${k} ${v.toFixed(1)} s`).join(', ')}.`;

export default function Screen({ link, node, ask, onClose, heard, onHear, why, onWhy }) {
  const [state, setState] = useState('');
  const [using, setUsing] = useState(false);
  const [round, setRound] = useState(0);
  const [rate, setRate] = useState('');
  const [ready, setReady] = useState(false); // the first picture is there
  const [asleep, setAsleep] = useState(false); // its monitor is in standby
  const [opened, setOpened] = useState(''); // how long that took, step by step
  const drawn = useRef(0);
  // The node must not take the work of this browser for a slow way: when the last bytes came, how long this browser worked since it
  // told the node about that, and whether it had waited for them. If not, they may have been here for a while.
  const pace = useRef({ came: 0, work: 0, waited: false });
  const canvas = useRef(null);
  const frame = useRef(null);
  const by = useRef('');
  const queue = useRef([]);
  const sending = useRef(false);
  const still = useRef(stops()); // how often the picture stood still
  const sharpened = useRef(false); // is the film made sharper here now? A number: no, since each picture took so many ms; -1: this browser cannot. For the helper, which writes down how it went
  const sharpTook = useRef([0]); // and how many ms that takes for each picture: all of it, to hand it to the card, to have it drawn
  const noFilm = useRef(false); // it said that it can, and then could not
  const [copied, setCopied] = useState(null); // what was copied there last: its text, and whether it is here already
  const mine = useRef(null); // the text from here that was pasted there last
  const theirs = useRef(''); // copied there, but this browser did not let the page pass it on
  const waiting = useRef(0); // a paste key was pressed, and the browser has not said yet what is to be pasted

  useEffect(() => {
    const stop = new AbortController();
    let count = 0;
    let size = 0;
    let there = 0; // milliseconds that the node and this browser worked
    let here = 0;
    let how;
    let ready = []; // pictures that are here and wait for their time
    let frameAsked = 0;
    queue.current = [];
    setState(`Connecting to ${node}…`);
    setOpened(''); setAsleep(false);
    setReady(false);
    // A film with half or three quarters of the size, as sharp as it can be: sharp.js. Each picture of it is made large once, however many parts of it are new.
    let [sharp, made, large] = [slowHere() ? null : undefined, null, null];
    const costs = worth();
    const clock = setInterval(() => { setRate(count > 2 ? `${count} pictures/s, ${(size / 125000).toFixed(1)} Mbit/s.${inWords(how, node)}${still.current.inWords()} For each: node ${Math.round(there / count)} ms, this browser ${Math.round(here / count)} ms${large ? '. The film is made sharper here' : ''}` : ''); count = 0; size = 0; there = 0; here = 0; }, 1000);
    // A clock that should tick every 50 ms. What is missing is time in which this page could do nothing, whatever had arrived.
    let tick = performance.now();
    let stuck = 0;
    const missing = () => { const now = performance.now(); stuck = Math.max(stuck, now - tick - 50); return now; };
    const beat = setInterval(() => { tick = missing(); }, 50);
    const larger = (picture, w, h) => {
      if (sharp === null) { if (!sharpened.current) sharpened.current = slowHere() || -1; return null; }
      if (picture.displayWidth >= w) { large = null; sharpened.current = false; return null; }
      if (picture !== made) { sharp = sharp || sharper(); made = picture; large = sharp?.(picture, w, h) || null; if (!large) sharp = null; sharpened.current = large ? true : -1; }
      return large;
    };
    const draw = ({ n, at, still: calm, w, h, rects, done, ms, took, due }) => {
      const to = canvas.current;
      if (to) {
        if (to.width !== w || to.height !== h) { to.width = w; to.height = h; }
        const on = to.getContext('2d', { alpha: false });
        const from = performance.now();
        rects.forEach(([x, y, wide, high, , kind], i) => { if (FILMS[kind]) { const big = larger(done[i], w, h); const s = big ? 1 : done[i].displayWidth / w; on.drawImage(big || done[i], x * s, y * s, wide * s, high * s, x, y, wide, high); } else on.drawImage(done[i], x, y, wide, high); }); // either can come with half the size
        const much = large && done.includes(made) ? costs(performance.now() - from, sharp?.parts) : 0;
        if (large) sharpTook.current = [costs.took, ...costs.parts].map((v) => Math.round(v * 10) / 10);
        if (much) { sharp = null; large = null; sharpened.current = slowHere(much); }
      }
      new Set(done).forEach((picture) => picture.close());
      if (n === 1) { setState(''); setReady(true); }
      if (rects.length) { const now = missing(); still.current.shown(now, how?.changes >= 8, at, calm, Math.max(stuck, now - due, took)); stuck = 0; count += 1; there += ms || 0; here += took; }
    };
    const drawDue = () => {
      frameAsked = 0;
      const now = performance.now() + 4; // the screen here changes a few ms later
      while (ready.length && (ready[0].due <= now || ready.length > 24 || live.current)) draw(ready.shift());
      if (ready.length) frameAsked = requestAnimationFrame(drawDue);
    };
    const show = async (one) => {
      still.current = stops();
      const even = evenly();
      by.current = newName(); drawn.current = 0; pace.current = { came: 0, work: 0, waited: false };
      const can = noFilm.current ? [] : await canPlay();
      const stream = await follow(link, `/screen?node=${node}&by=${by.current}&film=${can.join(',')}`, one);
      const films = can.length ? player() : null;
      one.addEventListener('abort', () => { films?.end(); cancelAnimationFrame(frameAsked); frameAsked = 0; ready.forEach(({ done }) => new Set(done).forEach((picture) => picture.close())); ready = []; });
      if (films) ask(link, '/do', { do: 'input', by: by.current, film: can, events: [] }).catch(() => {});
      for (;;) {
        const free = performance.now();
        const { n, at, still: calm, w, h, rects, end, ms, clip, why: not, how: said, opened: steps } = await stream.line();
        if (end) throw new Error(end);
        if (clip !== undefined) { arrived(clip, not); continue; }
        if (steps) setOpened(seconds(steps));
        how = said || how;
        if (said) setAsleep(said.monitor === 'standby');
        const pictures = [];
        let since;
        let all = performance.now(); // when all of it had come
        for (const [, , , , length, kind] of rects) {
          const data = length && await stream.bytes(length);
          size += length;
          all = performance.now();
          if (since === undefined) since = performance.now();
          if (!FILMS[kind]) pictures.push(createImageBitmap(new Blob([data], { type: `image/${kind}` })));
          else pictures.push(length ? films.show(data, kind).catch((e) => { noFilm.current = true; throw e; }) : pictures.at(-1)); // the same piece, another part of it
        }
        const done = await Promise.all(pictures);
        if (one.aborted) { new Set(done).forEach((picture) => picture.close()); return; }
        const now = performance.now();
        const due = rects.length && at !== undefined ? even.plan(at, now, live.current) : now;
        ready.push({ n, at, still: calm, w, h, rects, done, ms, due, took: now - (since ?? now) });
        if (!frameAsked) drawDue();
        pace.current = { came: all, work: pace.current.work + performance.now() - all, waited: pace.current.waited || all - free > 2 };
        drawn.current = n;
        flush();
      }
    };
    (async () => {
      while (!stop.signal.aborted) {
        // Nobody looks at a hidden page, so the node need not work for it.
        const one = new AbortController();
        const change = () => { if (document.hidden) one.abort(); };
        stop.signal.addEventListener('abort', () => one.abort());
        document.addEventListener('visibilitychange', change);
        try {
          if (!document.hidden) await show(one.signal);
        } catch (e) {
          const left = one.signal.aborted;
          one.abort();
          if (!left && noFilm.current && e.name !== 'Error') continue; // a film that broke: once more, with single pictures
          if (!left) { setState(e.message); setUsing(false); setReady(false); return; }
        } finally { document.removeEventListener('visibilitychange', change); }
        if (!stop.signal.aborted) await new Promise((ok) => { setTimeout(ok, 300); });
      }
    })();
    return () => { stop.abort(); clearInterval(clock); clearInterval(beat); lag.ms = 0; };
  }, [link, node, round]);

  // Text that was copied there goes into the clipboard here. The browser allows that for some seconds after a key or a click,
  // and only while this page is in front; if not, a button does it. Ref: https://developer.mozilla.org/en-US/docs/Web/API/Clipboard_API
  const bring = async (text) => {
    let here = true;
    try { await navigator.clipboard.writeText(text); } catch { here = copyOld(text); }
    theirs.current = here ? '' : text;
    if (here) mine.current = text;
    setCopied({ text, here });
  };
  const arrived = (text, why) => { if (why) setCopied({ why }); else bring(text); };
  const wake = () => ask(link, '/do', { do: 'input', by: by.current, wake: true, events: [] }).catch((e) => setState(e.message));
  const use = (on) => { if (!on) send('up'); setUsing(on); ask(link, '/do', { do: 'input', by: by.current, clip: on, events: [] }).catch(() => {}); };

  const flush = async () => {
    if (sending.current) return;
    sending.current = true;
    while (queue.current.length || drawn.current) {
      const seen = drawn.current;
      const { came, work, waited } = pace.current;
      drawn.current = 0; pace.current = { came, work: 0, waited: false };
      try { await ask(link, '/do', { do: 'input', by: by.current, seen, ms: Math.round(performance.now() - came), work: Math.round(work), waited, still: still.current.sum, whose: still.current.whose, sharp: sharpened.current, took: sharpTook.current, events: queue.current.splice(0, 100) }); } catch (e) { queue.current = []; if (!seen) { setUsing(false); setState(e.message); } }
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
  // Ctrl+V: the browser tells the page what you copied only in its own paste event, right after the key. So that key is left to
  // the browser. Then the text goes there first and the key after it. Ref: https://www.w3.org/TR/clipboard-apis/#clipboard-event-paste
  const pasted = (name, text) => {
    clearTimeout(waiting.current); waiting.current = 0;
    // Copied there later, but not passed on to here: then that is the newest text, and it is there already.
    if (text && !(theirs.current && text === mine.current)) { mine.current = text; theirs.current = ''; send('clip', text); }
    send('key', name);
    later.current.splice(0).forEach((up) => send('hold', up, 0));
  };
  const settle = useRef(null);
  const later = useRef([]); // Ctrl or Shift went up while waiting: it goes up there after the paste key, or that would be a plain v
  useEffect(() => {
    if (!using) return undefined;
    const paste = (e) => { if (waiting.current) { e.preventDefault(); settle.current(e.clipboardData.getData('text/plain')); } };
    // In Firefox, signs that no single key makes (an input method, or an emoji window) come as text instead.
    const el = canvas.current;
    const words = (e) => { if (e.type === 'beforeinput' && !e.isComposing) { e.preventDefault(); if (e.inputType === 'insertText' && e.data) send('text', e.data); } if (e.type === 'compositionend') { if (e.data) send('text', e.data); el.textContent = ''; } };
    el.addEventListener('beforeinput', words); el.addEventListener('compositionend', words);
    document.addEventListener('paste', paste);
    return () => { el.removeEventListener('beforeinput', words); el.removeEventListener('compositionend', words); document.removeEventListener('paste', paste); clearTimeout(waiting.current); waiting.current = 0; later.current = []; };
  }, [using]);
  const key = (e, down) => {
    if (!using) return;
    e.stopPropagation();
    if (waiting.current && e.key.toLowerCase() !== 'v' && e.key !== 'Insert' && down) settle.current(''); // another key: do not wait any longer
    if (down && !e.altKey && !e.metaKey && ((e.ctrlKey && e.key.toLowerCase() === 'v') || (e.shiftKey && !e.ctrlKey && e.key === 'Insert'))) {
      if (waiting.current) return;
      settle.current = (text) => pasted(e.key, text);
      waiting.current = setTimeout(() => settle.current(''), 500); // nothing here to paste, or no text
      return;
    }
    e.preventDefault();
    if (waiting.current && !down) { if (MODIFIERS.includes(e.key)) later.current.push(e.key); return; }
    if (MODIFIERS.includes(e.key)) { if (!e.repeat) send('hold', e.key, down ? 1 : 0); } else if (down) send('key', e.key);
  };
  const paste = async () => {
    try { send('text', (await navigator.clipboard.readText()).slice(0, 2000)); } catch { setState('Your browser did not let the page read what you copied.'); }
  };

  // Full screen belongs to the picture alone. The buttons lie on top of it and go away by themselves; a small tab brings them back.
  // So nothing that they say can change the size of the picture. Ref: https://developer.mozilla.org/en-US/docs/Web/API/Fullscreen_API
  const [full, setFull] = useState(false);
  const [bar, setBar] = useState(false);
  const [over, setOver] = useState(false); // the pointer is on the buttons
  useEffect(() => {
    const change = () => { const on = document.fullscreenElement === frame.current; setFull(on); setBar(on); setOver(false); };
    document.addEventListener('fullscreenchange', change);
    return () => document.removeEventListener('fullscreenchange', change);
  }, []);
  useEffect(() => {
    if (!full || !bar || over) return undefined;
    const timer = setTimeout(() => setBar(false), 3000);
    return () => clearTimeout(timer);
  }, [full, bar, over]);
  const fill = () => { if (full) document.exitFullscreen(); else frame.current.requestFullscreen().then(() => { canvas.current?.focus({ preventScroll: true }); return navigator.keyboard?.lock?.(); }).catch(() => {}); };
  const ask4 = Boolean(state) || (copied && !copied.why && !copied.here); // this needs you, so it is shown in full screen too

  return <div className="screen" ref={frame} data-testid="desk-screen">
    {full && !bar && <button type="button" className="pull" aria-label="Show the buttons" title="Show the buttons" onClick={() => setBar(true)}>▾</button>}
    <div className={`above${full && !bar ? ' away' : ''}`} onPointerEnter={() => setOver(true)} onPointerLeave={() => setOver(false)}><div className="row bar"><strong>The desktop of {node}</strong><span className="tools">
      <button type="button" className="small" aria-pressed={heard} onClick={onHear}>{heard ? 'Sound off' : 'Sound on'}</button>
      <button type="button" className={using ? 'small' : 'small primary'} aria-pressed={using} disabled={!ready} onClick={() => { if (!using) canvas.current.focus({ preventScroll: true }); use(!using); }}>{using ? 'Stop using it' : 'Use mouse and keyboard'}</button>
      {using && <button type="button" className="small" title="Types it there, up to 2000 characters" onClick={paste}>Type what I copied</button>}
      <button type="button" className="small" disabled={!ready} title="What was copied last on that desktop, as text" onClick={() => send('fetch')}>Get what was copied there</button>
      <button type="button" className="small" disabled={why?.state === 'running'} title="Measures both computers and every way between them, for about a minute" onClick={onWhy}>{why?.state === 'running' ? 'Measuring…' : 'Why is it slow?'}</button>
      <button type="button" className="small" onClick={fill}>{full ? 'Leave full screen' : 'Full screen'}</button>
      <button type="button" className="small" onClick={() => { if (using) use(false); onClose(); }}>Close the view</button></span></div></div>
    {/* One line for all messages. It is there without one too, so that the picture below it stays where it is. */}
    <div className={`note${full && !bar && !ask4 ? ' away' : ''}`}>
      {state ? <p role="status" className="warn">{state} {!state.startsWith('Connecting') && <button type="button" className="small" onClick={() => setRound(round + 1)}>Try again</button>}</p>
        : asleep ? <p role="status" className="warn" data-testid="desk-asleep">Its monitor is in standby. Until it is on, programs there draw about once a second. <button type="button" className="small primary" onClick={wake}>Switch it on</button></p>
          : copied ? <p role="status" className="dim" data-testid="desk-copied">{copied.why ? `${node}: ${copied.why}.` : copied.here ? `Copied from ${node}: ${copied.text.length.toLocaleString()} characters. Paste them here with Ctrl+V.`
          : <>Your browser did not let the page copy {copied.text.length.toLocaleString()} characters from {node} by itself. <button type="button" className="small primary" onClick={() => bring(copied.text)}>Copy them here</button></>}</p>
          : using && <p className="dim">Copy and paste work between both: Ctrl+C there, Ctrl+V here, and the other way round. Text only.</p>}</div>
    {/* contentEditable: Firefox gives the paste event for Shift+Insert only to something that text could go into */}
    <canvas ref={canvas} width="1280" height="800" tabIndex={0} contentEditable={using} suppressContentEditableWarning role="img" aria-label={`Live picture of the desktop of ${node}${using ? '. Your mouse and keyboard work there' : ''}`} className={using ? 'using' : ''}
      onPointerMove={(e) => { if (using) move(e); }}
      onPointerDown={(e) => { if (!using) return; e.preventDefault(); canvas.current.focus({ preventScroll: true }); canvas.current.setPointerCapture(e.pointerId); move(e); send('button', e.button + 1, 1); }}
      onPointerUp={(e) => { if (using) { move(e); send('button', e.button + 1, 0); } }}
      onContextMenu={(e) => { if (using) e.preventDefault(); }} onKeyDown={(e) => key(e, true)} onKeyUp={(e) => key(e, false)} onBlur={() => { if (using) send('up'); }} />
    <p className={`rate dim${full && !bar ? ' away' : ''}`} data-testid="desk-rate">{rate && `${rate}. `}{opened}</p>
    {why?.out && !full && <details open className="why" data-testid="desk-why"><summary>{why.state === 'running' ? 'Measuring' : 'What was measured'}</summary><pre className="wrap">{why.out}</pre></details>}
  </div>;
}
