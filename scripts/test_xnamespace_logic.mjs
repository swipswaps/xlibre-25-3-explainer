import fs from 'fs';
const src = fs.readFileSync('src/App.jsx', 'utf8');
// Extract evaluateNsAccess function
const m = src.match(/function evaluateNsAccess\(src, dst\) \{[\s\S]*?\n\}/);
if (!m) { console.error('evaluateNsAccess not found'); process.exit(1); }
const evaluateNsAccess = new Function(`${m[0]}; return evaluateNsAccess;`)();

const root = { id: 'xfce-panel', ns: 'root', superpower: true };
const work = { id: 'browser-a', ns: 'ns-work', superpower: false };
const ssh  = { id: 'term-b', ns: 'ns-ssh', superpower: false };
const workSuper = { id: 'browser-a', ns: 'ns-work', superpower: true };

const cases = [
  ['root -> non-root allowed',        evaluateNsAccess(root, work).allowed === true,  evaluateNsAccess(root, work)],
  ['cross non-root blocked',          evaluateNsAccess(work, ssh).allowed === false, evaluateNsAccess(work, ssh)],
  ['superpower non-root -> allowed',  evaluateNsAccess(workSuper, ssh).allowed === true, evaluateNsAccess(workSuper, ssh)],
];

let fail = 0;
for (const [name, ok, r] of cases) {
  console.log((ok ? 'PASS' : 'FAIL') + ': ' + name);
  console.log('      reason: ' + (r.reason || '').slice(0, 120));
  if (!ok) fail += 1;
}
console.log('');
console.log(fail === 0 ? 'ALL PASS' : `${fail} FAILED`);
process.exit(fail === 0 ? 0 : 1);
