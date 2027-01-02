// Lab engine tests. The Pages workflow already runs this file before every build.
// Ref: https://nodejs.org/api/test.html
import test from 'node:test';
import assert from 'node:assert/strict';
import { evenly, fit, inTime, lag, stops } from '../src/even.js';
import { worth } from '../src/sharp.js';
import * as L from '../src/labs.js';

test('explicit sync never flips an unfinished frame; no fence does', () => {
  for (let gpuMs = 4; gpuMs <= 40; gpuMs += 1) {
    for (const buffers of [2, 3]) {
      for (const mode of ['explicit', 'fenced']) {
        const sim = L.simulateSync({ mode, gpuMs, buffers });
        assert.equal(sim.incomplete + sim.overwrite, 0, `${mode} ${gpuMs} ms, ${buffers} buffers`);
      }
    }
  }
  assert.ok(L.simulateSync({ mode: 'unfenced', gpuMs: 22, buffers: 3 }).incomplete > 0);
  assert.ok(L.simulateSync({ mode: 'explicit', gpuMs: 4, buffers: 2, honorRelease: false }).overwrite > 0);
});

test('PresentPixmapSynced argument checks', () => {
  assert.equal(L.validateSynced({ acquire: 1, release: 2, sameSyncobj: true }), 'Success');
  assert.equal(L.validateSynced({ acquire: 5, release: 2, sameSyncobj: false }), 'Success');
  assert.match(L.validateSynced({ acquire: 0, release: 2, sameSyncobj: false }), /BadValue/);
  assert.match(L.validateSynced({ acquire: 2, release: 2, sameSyncobj: true }), /BadValue/);
});

test('SIXEL round trip stays within the palette error; patches are cell aligned', () => {
  for (const { box } of Object.values(L.DAMAGE)) {
    const b = L.alignDamage(box);
    assert.equal(b.x1 % L.CELL.w + b.y1 % L.CELL.h, 0);
    if (b.patch) assert.equal((b.y2 - b.y1) % 6, 0);
    const rgb = L.cropRgb(L.drawDesktop(1), b);
    const back = L.decodeSixel(L.encodeSixel(rgb, b.x2 - b.x1, b.y2 - b.y1)).rgb;
    assert.ok(rgb.every((v, i) => Math.abs(v - back[i]) <= 26));
  }
  assert.equal(L.alignDamage(L.DAMAGE.caret.box).patch, true);
  assert.equal(L.alignDamage(L.DAMAGE.full.box).patch, false);
});

test('pacing matches traces recorded from upstream pacing.c', () => {
  const at = (ms, n) => L.simulatePacing(ms).trace.slice(0, n).map((t) => t.at);
  assert.deepEqual(at(10, 4), [1000, 1034, 1068, 1102]);
  assert.deepEqual(at(100, 12), [1000, 1034, 1101, 1168, 1235, 1302, 1369, 1436, 1503, 1570, 1633, 1696]);
  assert.deepEqual(at(200, 8), [1000, 1034, 1200, 1267, 1400, 1467, 1600, 1667]);
});

// Recorded from Xvfb built from tag xlibre-xserver-25.3.0 with -namespace, using python-xlib.
// Columns: resource, send, receive, clipboard. 1 = worked, 0 = refused, dropped or not shared.
const SERVER = {
  'root root': '1111', 'root work': '1100', 'root ssh': '1100', 'root admin': '1101',
  'work root': '0000', 'work work': '1111', 'work ssh': '0000', 'work admin': '0000',
  'ssh root': '0000', 'ssh work': '0000', 'ssh ssh': '1111', 'ssh admin': '0000',
  'admin root': '1101', 'admin work': '1100', 'admin ssh': '1100', 'admin admin': '1111'
};
const TABLE = { ...L.NS_DEFAULT, admin: { superpower: true, shape: false, xinput: false } };

test('namespace model matches a real 25.3.0 server', () => {
  for (const [pair, expected] of Object.entries(SERVER)) {
    const [from, to] = pair.split(' ');
    const got = ['resource', 'send', 'receive', 'clipboard'].map((op) => Number(L.checkNamespace(op, from, to, TABLE).allowed)).join('');
    assert.equal(got, expected, pair);
  }
  const sees = (ns) => ['X-NAMESPACE', 'RECORD', 'XTEST', 'SHAPE', 'XInputExtension'].filter((e) => L.checkExtension(e, ns, TABLE)).length;
  assert.deepEqual(['root', 'work', 'ssh', 'admin'].map(sees), [5, 1, 0, 5]);
});

test('generated ns.conf and Xmodesetting command', () => {
  const conf = L.namespaceConfig(TABLE, { root: '01', work: '02', ssh: '03', admin: '04' });
  assert.match(conf, /^auth MIT-MAGIC-COOKIE-1 01$/m);
  assert.match(conf, /namespace admin root\n {2}auth MIT-MAGIC-COOKIE-1 04\n {2}superpower/);
  const plan = L.planXmodesetting({ node: '/dev/dri/card1', dumb: true, glamor: true, shadow: true, rotation: 90 });
  assert.equal(plan.command, 'xinit -- /usr/bin/Xmodesetting :1 -dev /dev/dri/card1 -notile -screen 0x0@90');
  assert.equal(L.explicitSyncSupport({ opened: true, timeline: true, eventfd: false }).text, 'disabled (no syncobj eventfd)');
  const ready = { opened: true, timeline: true, eventfd: true };
  assert.match(L.explicitSyncSupport(ready, { present: { version: '1.4', syncobj: true } }).text, /server offers it/);
  assert.match(L.explicitSyncSupport(ready, { present: { version: '1.2', syncobj: false } }).text, /does not offer it.*kernel side is ready/);
  assert.equal(L.useCommands('window', ''), 'scripts/xlab.sh run try');
  assert.equal(L.useCommands('terminal', 'kate -b', { repo: '/home/me/my repo' }), "'/home/me/my repo/scripts/xlab.sh' sixel kate -b");
  assert.equal(L.useCommands('ssh', 'kate', { repo: '/r', login: 'me@10.0.0.2' }), "ssh -t me@10.0.0.2 '/r/scripts/xlab.sh sixel kate'");
  assert.equal(L.useCommands('menu', 'kate -b'), 'scripts/xlab.sh menu kate -b');
  assert.equal(L.useCommands('file', "/a b/it's.txt"), "scripts/xlab.sh open '/a b/it'\\''s.txt'");
  assert.equal(L.useCommands('copyin', ''), 'scripts/xlab.sh copy-in');
  assert.equal(L.useCommands('copyout', '', { xlab: { windows: [{ name: 'try' }] } }), 'scripts/xlab.sh copy-out try');
  assert.deepEqual(['/usr/bin/kate -b', 'libreoffice --draw', 'mpv'].map(L.testLabel), ['kate', 'libreoffice --draw', 'mpv']);
  assert.equal(L.testReport([{ program: 'mpv', status: 'empty', text: 'why' }, { program: 'kate', status: 'opened', seconds: 2 }], [{ name: 'kate', text: 'works' }]),
    'XLibre 25.3.0: 1 of 2 programs opened\nmpv: opened, but stayed empty, why\nkate: opened in 2 s; I say: works');
  assert.equal(L.useCommands('many', '', {}, ['kate -b', 'xterm']), "scripts/xlab.sh test 'kate -b' xterm");
  assert.deepEqual([{ do: 'run', where: 'try', command: 'kate -b' }, { do: 'run', where: 'big', size: '1600x900', command: 'kate' }, { do: 'run', where: 'desktop', command: 'kate' },
    { do: 'run', where: 'terminal', command: 'kate' }, { do: 'setting', command: 'xfce4-mouse-settings' }, { do: 'tool', tool: 'test' }, { do: 'tool', tool: 'compare', command: 'kate -b' }, { do: 'control' }, { do: 'control', site: true }].map((w) => L.deskCommand(w, 'x')),
  ['x run try kate -b', 'XLAB_SIZE=1600x900 x run big kate', 'kate', 'x sixel kate', 'xfce4-mouse-settings', 'x test next', "x compare 'kate -b'", 'x control', 'x control site']);
  const things = [['Text Editor', 'kate'], ['Kalk', 'kalk'], ['Task Manager', 'taskmgr']].map(([label, more]) => ({ label, more }));
  const names = (text) => L.deskFind(text, things).map((f) => f.label);
  assert.deepEqual(names('ka'), ['Kalk', 'Text Editor', 'ka']);
  assert.deepEqual(names('man'), ['Task Manager', 'man']);
  assert.deepEqual(L.deskFind(' gimp a.png ', things)[0].want, { do: 'run', command: 'gimp a.png' });
  assert.deepEqual(L.deskFind('~/a b.txt', things).at(-1).want, { do: 'open', file: '~/a b.txt' });
  const kinds = [['Zim', ['Office']], ['kate', ['Text editors']], ['Draw', ['Office', 'Graphics'], true], ['My thing', ['Other']]].map(([label, k, tested = false]) => ({ label, kinds: k, tested }));
  assert.deepEqual(L.groupsOf(kinds, true), [['Graphics', 1], ['Office', 2], ['Text editors', 1], ['Other', 1], [L.UNTRIED, 3]]);
  assert.deepEqual([L.groupsOf(kinds, false).length, L.groupsOf(kinds.slice(0, 1), false), L.groupsOf([], true)], [4, [], []]);
  assert.deepEqual(['', 'Office', L.UNTRIED].map((g) => L.inGroup(kinds, g).map((p) => p.label)), [['Draw', 'kate', 'My thing', 'Zim'], ['Draw', 'Zim'], ['kate', 'My thing', 'Zim']]);
  const far = (where, more) => L.deskCommand({ do: 'run', node: 'ws24', where, command: 'kate a', ...more }, 'x');
  assert.deepEqual([far('theirs'), far('text'), far('try'), far('', { do: 'setting' })], ['x node run ws24 kate a', 'x node text ws24 kate a', 'x node show ws24 try kate a', 'x node run ws24 kate a']);
  assert.deepEqual([far('desktop'), far('@Dark'), far('@ws24', { node: '' })], ['x node open ws24 here kate a', 'x node open ws24 Dark kate a', 'x node open here ws24 kate a']);
  assert.equal(L.deskCommand({ do: 'copy', from: 'ws24:a b', to: 'here:' }, 'x'), "x node copy 'ws24:a b' here:");
  assert.deepEqual(L.deskFind('/a b', [], 'ws24')[0].want, { do: 'run', node: 'ws24', command: "xdg-open '/a b'" });
  assert.deepEqual([90, 7300, 200000].map(L.duration), ['1 minute', '2 hours', '2 days']);
  for (const [tool, one] of L.DESK_TOOLS) assert.doesNotMatch(L.deskCommand({ do: 'tool', tool, ...(one && { command: 'kate' }) }, 'x'), /undefined/);
  assert.equal(L.useCommands('apart', 'kate').split('\n').length, 3);
  const said = [L.verdictNote('kate', 'works'), L.verdictNote('kate', 'has a problem: blank'), L.verdictNote('My app', 'has a problem: it works slowly'), 'kate works'];
  assert.deepEqual(L.verdicts(said.map((note) => ({ note }))).map((v) => [v.name, v.works]), [['kate', true], ['My app', false]]);
  const cookies = { root: '01', work: '02', ssh: '03' };
  assert.match(L.namespaceCommands(L.NS_DEFAULT, cookies, 'docker'), /^docker build [^\n]+\ndocker run [^\n]+ <<'LAB'\n[^]*\nkill %1\nLAB$/);
});

test('pictures are shown as evenly as they were made', () => {
  const even = evenly();
  const shown = [];
  for (let n = 0; n < 300; n += 1) { // 30 a second; the way holds everything up for 200 ms every 3 s
    const made = n * 1000 / 30;
    const held = Math.max(0, 200 - made % 3000);
    shown.push(even.plan(made, 5000 + made + 20 + held, false));
  }
  const gaps = shown.slice(100).map((t, i) => t - shown[99 + i]);
  assert.ok(Math.max(...gaps) < 36, `longest ${Math.max(...gaps)}`); // as they came: 200 ms
  assert.ok(Math.min(...gaps) >= 0);
  assert.equal(even.plan(10000, 15020, true), 15020); // mouse and keyboard are in use: at once
  assert.equal(evenly().plan(5, 900, false), 900); // a single change as well
  // A slow computer makes about 10 pictures in a second. Whether that counts as moving must not go to and fro: the sound waits as long as the pictures do.
  for (const rate of [6, 9, 10, 11, 12]) {
    const slow = evenly();
    const late = [];
    const at = [];
    let made = 0;
    for (let n = 0; n < rate * 20; n += 1) {
      made += 1000 / rate * (n % 2 ? 1.3 : 0.7);
      at.push(slow.plan(made, 5000 + made + (n % 7 ? 20 : 90), false)); late.push(lag.ms);
    }
    const steps = late.slice(rate * 3).map((ms, i) => Math.abs(ms - late[rate * 3 - 1 + i]));
    assert.ok(Math.max(...steps) < 20, `${rate} a second: the delay jumps by ${Math.max(...steps)} ms`);
    assert.ok(at.every((t, i) => !i || t >= at[i - 1]));
  }
  const still = stops();
  for (const [now, moves] of [[1000, true], [1030, true], [1400, true], [2400, false], [2430, true]]) still.shown(now, moves);
  assert.deepEqual(still.sum, [1, 370]);
  assert.match(still.inWords(), /stood still once, for 370 ms at most/);
  // Why it stood still: when each picture was made there, and for how long nothing had changed on that screen before.
  const why = stops();
  for (const [now, at, calm] of [[1000, 0], [1500, 500, 480], [2000, 1000], [2500, 1030], [2530, 1060], [3000, 1530, 120]]) why.shown(now, true, at, calm);
  assert.deepEqual(why.whose, [1, 2, 1, 0]);
  assert.match(why.inWords(), /4 times, for 500 ms at most: once nothing changed on the screen there either, 2 times that computer made no picture, once the pictures came late\.$/);
  why.shown(3500, true, 1560, 0, 450); // made in time, and this browser could not show it
  assert.deepEqual(why.whose, [1, 2, 1, 1]);
});

test('sound has no holes when the pictures begin to wait, and only real ones are counted', () => {
  // 50 pieces a second, each with up to 15 ms of delay. After 5 s the pictures are 0.4 s late, and after 30 s they are not any more.
  // What plays: a tone of 440 Hz and one of 660, as the node would send them, 960 values for each piece.
  const wave = (i) => 0.3 * Math.sin((i * 2 * Math.PI * 440) / 48000) + 0.2 * Math.sin((i * 2 * Math.PI * 660) / 48000);
  const play = (late, aim, silent = () => false) => {
    const when = inTime();
    const fitted = fit();
    const heard = [];
    for (let n = 0; n < 2500; n += 1) {
      const how = when.plan(n / 50 + late(n), aim(n), silent(n));
      if (!how) continue;
      const [left, right] = fitted([0, 1].map(() => new Float32Array(960).map((_, i) => (silent(n) ? 0 : wave(n * 960 + i)))), how.turn);
      assert.equal(left.length, right.length);
      when.took(left.length);
      heard.push([how.at, how.at + left.length / 48000, left]);
    }
    return { when, heard, holes: heard.slice(1).filter(([a], i) => a - heard[i][1] > 0.001).length };
  };
  const jitter = (n) => (n * 7 % 4) * 0.005;
  const calm = play(jitter, (n) => (n > 250 && n < 1500 ? 0.4 : 0));
  assert.equal(calm.holes, 0);
  assert.deepEqual(calm.when.holes, [0, 0]);
  assert.equal(calm.heard.length, 2500); // nothing is left out
  const ahead = (n) => calm.heard[n][0] - n / 50;
  assert.ok(ahead(1400) > 0.3 && ahead(2499) < 0.15, `${ahead(1400)} ${ahead(2499)}`); // it follows
  // It has the same tones all the time. Until 1 Jan 2027 they became 3 % higher and lower. So: how far is each wave, 109 values for 440 Hz and twice that for both
  // together, from the one before it? And no value jumps, which would be a click.
  const all = calm.heard.flatMap(([, , values]) => [...values]);
  let [worst, jump] = [0, 0];
  for (let i = 220; i < all.length - 220; i += 1) jump = Math.max(jump, Math.abs(all[i] - all[i - 1]));
  for (let i = 1000; i < all.length - 2000; i += 480) {
    let [best, shift] = [-9, 0];
    for (let s = 205; s <= 231; s += 1) { let sum = 0; for (let k = 0; k < 436; k += 1) sum += all[i + k] * all[i + k + s]; if (sum > best) [best, shift] = [sum, s]; }
    worst = Math.max(worst, Math.abs(shift - 218.2));
  }
  assert.ok(worst < 1.3, `a wave took ${worst} values more or less`);
  assert.ok(jump < 0.036, `a click of ${jump}`); // in the tones alone it is 0.0345
  const stall = play((n) => (n >= 500 && n < 520 ? (520 - n) / 50 : 0), () => 0); // everything is held up for 0.4 s, once
  assert.equal(stall.when.holes[0], 1);
  assert.ok(stall.when.holes[1] > 300 && stall.when.holes[1] < 500, `${stall.when.holes[1]}`);
  const quiet = play(() => 0, () => 0, (n) => n > 480 && n <= 500);
  assert.equal(quiet.when.holes[0], 0);
  const pause = inTime();
  for (let n = 0; n < 50; n += 1) { pause.plan(n / 50, 0, n > 40); pause.took(960); }
  pause.plan(1.5, 0, false); // the node leaves out silence, so nothing was missing here
  assert.equal(pause.holes[0], 0);
});

test('a slow first picture does not switch the sharpening off, slow ones do', () => {
  const good = worth();
  assert.deepEqual([286, 43, 45, ...Array(200).fill(4)].map((ms) => good(ms)).filter(Boolean), []); // as Firefox did in a test
  const hiccup = worth();
  assert.deepEqual([...Array(50).fill(4), 900, 900, ...Array(50).fill(4)].map((ms) => hiccup(ms)).filter(Boolean), []);
  const slow = worth();
  const said = Array(60).fill(90).map((ms) => slow(ms));
  assert.equal(said.findIndex(Boolean), 14); // after 10 that do not count and 5 that are far too slow
  const slower = worth();
  assert.equal(Array(60).fill(25).map((ms) => slower(ms, [20, 1])).findIndex(Boolean), 39); // and after 30 that are a little too slow
  assert.deepEqual([slower.took, slower.parts], [25, [20, 1]]);
  assert.equal(said.at(-1), 90); // as long as it took, and not 12 or 13 whatever it was
  const near = worth();
  assert.deepEqual(Array(200).fill(13).map((ms) => near(ms)).filter(Boolean), []); // lighthouse, perhaps
  assert.equal(near.took, 13);
});
