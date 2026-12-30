// What needs you, the worst first, from what the helper knows about all nodes. The line at the top of the desk shows the first,
// the network view shows all of them. Nothing that works is listed, so that an empty list means something.
// The order and the wording follow what an alert should say: what is wrong, where, and since when or how often.
// KEY names the matter and stays the same while its numbers change, so that a hidden one stays hidden.
export const fine = (card) => ['healthy', 'direct'].includes(card.state);
const FULL = 90; // percent of a disk or of the memory

export function attention(nodes, mine, outdated) {
  const home = nodes.find((n) => n.state === 'here')?.name || 'this computer';
  const computers = [{ name: 'here', called: home, radios: mine }, ...nodes.filter((n) => n.state !== 'here').map((n) => ({ name: n.name, called: n.name, radios: n.radios, node: n }))];
  // Buttons of this page can be newer than the helper that has to obey them.
  const helper = outdated ? [{ rank: -1, kind: 'warn', key: 'here helper', text: 'This project was updated, but the helper behind these buttons still is the old one', node: 'here', where: 'renew' }] : [];
  return [...helper, ...computers.flatMap(({ name, called, radios, node }) => {
    const out = [];
    const add = (rank, kind, key, text, where = 'network') => out.push({ rank, kind, key: `${name} ${key}`, text, node: name, where });
    const cards = radios?.cards || [];
    if (node && !['ok', 'checking'].includes(node.state)) { add(0, 'bad', 'gone', `${called} cannot be reached: ${node.why}`); return out; }
    if (node?.ways?.now) add(1, 'warn', 'way', `${called} is reached by another way since ${new Date(node.ways.since * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`);
    const tried = (node?.ways?.rows || []).filter((r) => r.at && !r.away);
    if (node?.state === 'ok' && tried.length > 1 && tried.filter((r) => r.ok).length === 1) add(2, 'warn', 'reserve', `only one way to ${called} works, so there is no reserve`);
    if (cards.length && !cards.some(fine)) add(0, 'bad', 'cards', `no network card of ${called} works`);
    else {
      cards.forEach((c) => {
        if (c.restless) add(2, 'warn', `restless ${c.card}`, `${c.card} on ${called} is unstable: it dropped out ${c.restless.drops} times in the last hour`);
        else if (!fine(c)) add(3, 'warn', `card ${c.card}`, `${c.card} on ${called}: ${c.why}`);
      });
    }
    const stall = (node || nodes.find((n) => n.state === 'here'))?.stall;
    if (stall) add(1, 'warn', `stall ${stall.what}`, `${called}: ${stall.text}${stall.who ? `; ${stall.who}` : ''}`, 'tasks');
    if (node?.health?.disk >= FULL) add(3, 'warn', 'disk', `the disk of ${called} is ${node.health.disk} % full`, 'tasks');
    if (node?.health?.memory >= FULL) add(3, 'warn', 'memory', `the memory of ${called} is ${node.health.memory} % used`, 'tasks');
    return out;
  })].sort((a, b) => a.rank - b.rank);
}
