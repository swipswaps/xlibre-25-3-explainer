import { useState } from 'react';
import * as L from './labs.js';

// Every way to one node: what works, what does not and why, and which one is used. The helper finds and tests them (scripts/paths.py).
// Below it what the node's own Wi-Fi watchdog says, if opencode-deepseek-jev runs there. Its reasons are shown word for word.
export default function Ways({ node, act }) {
  const [open, setOpen] = useState(false);
  const { ways, name, testing } = node;
  const dog = node.network?.watchdog;
  const now = Date.now() / 1000;
  const rows = ways?.rows || [];
  const tried = rows.filter((r) => r.at && !r.away); // what this computer has no road to says nothing about the node
  const fine = tried.filter((r) => r.ok).length;
  const used = rows.find((r) => r.key === ways.now);
  const old = dog && now - dog.at > 600;
  return <div className="ways" data-testid="desk-ways">
    {rows.length > 0 && <p>
      {ways.now
        ? <strong className="warn">Reached by another way: {ways.now}{used && ` (${used.kind})`}, for {L.duration(Math.max(1, now - ways.since))}.</strong>
        : <span>Reached at its usual address.</span>}
      {' '}<span className={tried.length > 1 && fine < 2 ? 'warn' : 'dim'}>{testing ? 'Testing all ways…' : tried.length ? `${fine} of ${tried.length} ways work${fine < 2 ? ', so there is no reserve' : ''}.` : 'Its other ways were not tested yet.'}</span>
      {' '}<button type="button" className="small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide the ways' : 'Show the ways'}</button></p>}
    {open && rows.length > 0 && <div className="scroll"><table>
      <thead><tr><th scope="col">Way to {name}</th><th scope="col">Kind</th><th scope="col">Sign-in</th><th scope="col">Last test</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.key} className={r.key === ways.now ? 'used' : ''}>
        <td><code>{r.address}</code>{r.key === ways.now && <strong> used now</strong>}</td>
        <td>{r.kind}{r.card && `, ${r.card} there`}</td>
        <td>{r.at ? <span className={r.ok ? 'ok' : r.away ? 'dim' : 'bad'}>{r.ok ? `works, ${r.ms} ms` : r.away ? 'this computer is not in that network now' : r.why}</span> : <span className="dim">not tested</span>}</td>
        <td>{r.at ? `${L.duration(Math.max(1, now - r.at))} ago` : ''}</td></tr>)}</tbody></table>
      <p className="dim">When the used way fails, the helper takes the next one that proves to be {name}: ssh compares its key, so another computer at the same address is refused. The usual address is used again after three good tests in a row. <button type="button" className="small" disabled={testing} onClick={() => act({ do: 'ways', node: name })}>Test all now</button></p></div>}
    {dog && <p data-testid="desk-dog">Its Wi-Fi watchdog{old ? `, silent for ${L.duration(now - dog.at)},` : ''} says <strong className={dog.overall === 'healthy' ? 'ok' : dog.overall === 'offline' ? 'bad' : 'warn'}>{dog.overall}</strong>
      {Object.entries(dog.radios).map(([card, state]) => <span key={card}> · {card} {state}{card === dog.card && ' (first)'}</span>)}
      {dog.why.length > 0 && <q>{dog.why.join('; ')}</q>}</p>}
  </div>;
}
