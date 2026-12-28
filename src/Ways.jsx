import * as L from './labs.js';

// What belongs to all ways of one node: test them now, how one is chosen, and what the node's own Wi-Fi watchdog says, if
// opencode-deepseek-jev runs there. Its reasons are shown word for word. The helper finds and tests the ways (scripts/paths.py).
export default function Ways({ node, busy, onTest }) {
  const dog = node.network?.watchdog;
  const now = Date.now() / 1000;
  const old = dog && now - dog.at > 600;
  return <div className="ways" data-testid="net-ways">
    {dog && <p data-testid="net-dog">Its Wi-Fi watchdog{old ? `, silent for ${L.duration(now - dog.at)},` : ''} says <strong className={dog.overall === 'healthy' ? 'ok' : dog.overall === 'offline' ? 'bad' : 'warn'}>{dog.overall}</strong>
      {Object.entries(dog.radios).map(([card, state]) => <span key={card}> · {card} {state}{card === dog.card && ' (first)'}</span>)}
      {dog.why.length > 0 && <q>{dog.why.join('; ')}</q>}</p>}
    {node.ways && <details><summary>How a way is chosen</summary><p className="dim">When the used way fails, the helper takes the next one that proves to be {node.name}: ssh compares its key, so another computer at the same address is refused. The usual address is used again after three good tests in a row, and one that comes and goes is left alone until it has been steady for a while.</p></details>}
    {node.ways && <button type="button" className="small" disabled={busy || node.testing} onClick={onTest}>{node.testing ? 'Testing all ways…' : 'Test all ways now'}</button>}
  </div>;
}
