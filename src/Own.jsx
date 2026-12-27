import React, { useEffect, useState } from 'react';

// The public site can show your own copy of this page, from this computer, inside itself. That copy keeps its own address
// (http://127.0.0.1), so the helper obeys it as always. The public site cannot look into it, cannot press its buttons and
// cannot use the code it passes on: the helper refuses its address. nginx.conf names the only site that may do this.
// Ref: https://developer.mozilla.org/en-US/docs/Web/Security/Same-origin_policy
const PUBLIC = !/^(127\.0\.0\.1|localhost)$/.test(window.location.hostname);
const CHOICE = 'xlibre_25_3_own';
const get = (key) => { try { return JSON.parse(window.localStorage.getItem(key)); } catch { return null; } };
const put = (key, value) => { try { window.localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window */ } };
// "xlab.sh control site" opens the site with the port of the page and a code that works once. Take both out of the address.
let code = '';
const GIVEN = PUBLIC && /^#own=(\d{2,5})&(control=\d{2,5}\.[\w-]+)$/.exec(window.location.hash);
if (GIVEN) code = `#${GIVEN[2]}`;
if (GIVEN) window.history.replaceState(null, '', window.location.pathname); // ?now=... only made the browser fetch the newest site

// Its own style: the rest of the page, which brings the others, is not there while your copy is shown.
const STYLE = `.own{display:flex;flex-wrap:wrap;gap:.4rem 1rem;align-items:center;justify-content:space-between;padding:.4rem 1rem;background:#0c4a6e;color:#f0f9ff}.own button,.own-all button,.own-all input{font:inherit;color:#f0f9ff;background:#075985;border:1px solid #38bdf8;border-radius:6px;padding:.3rem .7rem;cursor:pointer}.own-all input{width:5rem;cursor:text}.own :focus-visible,.own-all :focus-visible{outline:2px solid #fbbf24;outline-offset:2px}.own a,.own-all a{color:#bae6fd}.own-all{position:fixed;inset:0;display:flex;flex-direction:column}.own-all>p,.own-all>[role=alert]{padding:0 1rem;max-width:46rem}.own-all iframe{flex:1;border:0;width:100%}.own-all code{overflow-wrap:anywhere}`;
export default function Own({ children }) {
  const known = /^http:\/\/127\.0\.0\.1:(\d{2,5})\/$/.exec(get('xlibre_25_3_local_page') || '');
  const [port, setPort] = useState(() => GIVEN?.[1] || get(CHOICE)?.port || known?.[1] || '8080');
  const [shown, setShown] = useState(() => PUBLIC && Boolean(GIVEN || get(CHOICE)?.shown));
  const [state, setState] = useState('asking');
  const [turn, setTurn] = useState(0);
  const [src, setSrc] = useState('');
  const local = `http://127.0.0.1:${port}/`;
  const show = (yes) => { put(CHOICE, { shown: yes, port }); setShown(yes); setTurn((n) => n + 1); };

  // Ask first: the browser holds this request while it asks you, and it tells whether the page is there.
  // A frame alone would only stay empty. Ref: https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Local_network_access
  useEffect(() => {
    if (!shown) return undefined;
    const stop = new AbortController();
    setState('asking');
    fetch(local, { mode: 'no-cors', cache: 'no-store', targetAddressSpace: 'loopback', signal: stop.signal })
      .then(() => { put(CHOICE, { shown: true, port }); setSrc(local + code); code = ''; setState('there'); }) // the code works once
      .catch(() => { if (!stop.signal.aborted) setState('blocked'); });
    return () => stop.abort();
  }, [shown, turn]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!PUBLIC) return children;
  if (!shown) {
    return <><style>{STYLE}</style><div className="own" data-testid="own-offer"><span>This is the public copy. Your nodes and programs are only in your own copy, on your computer.</span>
      <button type="button" onClick={() => show(true)}>Show my own copy here</button></div>{children}</>;
  }
  return <div className="own-all" data-testid="own"><style>{STYLE}</style>
    <div className="own"><span>{state === 'there' ? <>Your own copy, from this computer: <a href={local}>{local}</a>. This site cannot see into it.</> : `Your own copy: ${local}`}</span>
      <button type="button" onClick={() => show(false)}>Back to the public copy</button></div>
    {state === 'asking' && <p role="status">Looking for your own copy. If the browser asks whether this site may reach this device, choose Allow.</p>}
    {state === 'blocked' && <div role="alert" data-testid="own-blocked"><p>Your own copy at {local} could not be reached from here.</p>
      <ul><li>Is it running? In the repository folder: <code>docker compose up -d</code></li>
        <li>Did the browser ask, and was the answer No? Allow this site to reach this device in its settings for this site.</li>
        <li>An ad blocker can stop it: in uBlock Origin, turn it off for this site.</li>
        <li>This link always works on that computer: <a href={local}>{local}</a></li></ul>
      <form className="row" onSubmit={(e) => { e.preventDefault(); show(true); }}><label>Port <input inputMode="numeric" pattern="\d{2,5}" required value={port} onChange={(e) => setPort(e.target.value)} /></label><button>Try again</button></form></div>}
    {state === 'there' && <iframe title="Your own copy" src={src} allow="clipboard-read; clipboard-write; fullscreen; autoplay; keyboard-map; local-network-access; loopback-network" />}
  </div>;
}
