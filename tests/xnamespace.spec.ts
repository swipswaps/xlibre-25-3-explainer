import { readFileSync } from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import { test, expect, Page } from '@playwright/test';

// Ref: https://playwright.dev/docs/test-assertions
const LOCAL_URL = process.env.LOCAL_URL || '';
const PAGES_URL = process.env.PAGES_URL || 'https://swipswaps.github.io/xlibre-25-3-explainer/';

// One whole picture of VP8, 1000 x 500 dots, all blue. scripts/screen.py made it; its middle repeats.
const FILM = Buffer.from('506f009d012ae803f401395f00221c22161622661220ba0809d3c8e8eb50' + 'f4bba432565c921797a5dd2192b2e490bcbd2ee90c95972485e5e9774864acb9242f2f4bba432565c921797a5dd2192b2e490bcbd2ee90c95972485e5e9774864acb9242f2'.repeat(12) + 'f4bba432565c921797a5dd2192b2e490bcbd2ee90c95972485e5e9774864acb9242f2f4bba4325657000feeb8e5fee0fd41fc4152b93f44600', 'hex');

async function open(page: Page, url: string) {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(url);
  await expect(page.locator('h1')).toHaveText('XLibre 25.3 Guided Explainer');
  await expect(page.getByTestId('status')).not.toContainText('checking');
  return errors;
}
// Tests write to your real database, so remove what they wrote.
test.afterEach(async ({ request }) => {
  if (!LOCAL_URL) return;
  const res = await request.get(`${LOCAL_URL}api/checkpoints`);
  for (const n of (await res.json()).items) {
    if (/^(On XLibre 25\.3\.0: )?(e2e|offline) \d{13}( |$)/.test(n.note)) await request.delete(`${LOCAL_URL}api/checkpoints/${n.id}`);
  }
});
const step = (page: Page, name: string) => page.locator('nav').getByRole('button', { name }).click();

async function tour(page: Page) {
  await step(page, 'Use it');
  await page.getByLabel('What do you want to do?').selectOption('apart');
  await expect(page.getByTestId('use-command')).toContainText('check work private');
  await step(page, 'Explicit Sync');
  const verdict = page.getByTestId('sync-verdict');
  await page.getByLabel('Synchronization').selectOption('unfenced');
  await expect(verdict).not.toContainText(/^0 incomplete/);
  await page.getByLabel('Synchronization').selectOption('explicit');
  await expect(verdict).toContainText(/^0 incomplete, 0 overwritten/);

  await step(page, 'Xsixel');
  await page.getByLabel('What changed on screen').selectOption('caret');
  await expect(page.getByTestId('sixel-stats')).toContainText('Partial update');
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download .six file' }).click();
  expect((await download).suggestedFilename()).toBe('xsixel-caret.six');

  await step(page, 'Xnamespace');
  await expect(page.getByTestId('ns-resource')).toContainText('BadAccess');
  await page.getByLabel('A client in', { exact: true }).selectOption('root');
  await expect(page.getByTestId('ns-resource')).toContainText('Success');
  await expect(page.getByTestId('ns-receive')).toContainText('Dropped');

  await step(page, 'Xmodesetting');
  await page.getByLabel('Rotation').selectOption('90');
  await expect(page.getByTestId('kms-command')).toContainText('-notile -screen 0x0@90');

}

test('local: full tour, notes and self-check against the backend', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  const errors = await open(page, LOCAL_URL);
  await expect(page.getByTestId('status')).toContainText('Backend: connected'); // "not connected" also contains "connected"
  await tour(page);
  await step(page, 'Record and search');
  const note = `e2e ${Date.now()}`;
  await page.getByLabel('Note', { exact: true }).fill(note);
  await page.getByRole('button', { name: 'Save note' }).click();
  await page.getByLabel('Search notes').fill(note);
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByTestId('notes-status')).toHaveText('1 found, searched with fts5.');
  await page.getByRole('button', { name: 'Run self-check' }).click();
  await expect(page.getByText('OK', { exact: true })).toHaveCount(5);
  await step(page, 'Record and search');
  await page.getByLabel(`Delete note: ${note}`).click();
  await page.getByRole('button', { name: 'Yes', exact: true }).click();
  await expect(page.getByLabel(`Delete note: ${note}`)).toHaveCount(0);
  const left = await (await page.request.get(`${LOCAL_URL}api/search?q=${encodeURIComponent(note)}`)).json();
  expect(left.items).toEqual([]);
  // A site that points its own name at this computer gets nothing.
  const named = (host: string) => new Promise((done, bad) => http.get({ host: '127.0.0.1', port: new URL(LOCAL_URL).port, path: '/api/checkpoints', headers: { host } }, (r) => { r.resume(); done(r.statusCode); }).on('error', bad));
  expect([await named('another.example:8000'), await named('127.0.0.1:8000'), await named('localhost:8000')]).toEqual([400, 200, 200]);
  expect(errors).toEqual([]);
});

test('local: the page leads you through every task', async ({ page, context }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await open(page, LOCAL_URL);
  await expect(page.getByTestId('status')).toContainText('Backend: connected');
  const showMe = async (label: string) => {
    await page.getByRole('button', { name: 'Show me' }).click();
    await expect(page.locator('.here')).toBeFocused();
    expect(await page.locator('.here').evaluate((e) => e.getAttribute('aria-label') || e.textContent)).toBe(label);
    return page.locator('.here');
  };
  // Start at the end, as someone who skipped everything: the page must lead back.
  await step(page, 'Record and search');
  const note = `e2e ${Date.now()}`;
  await (await showMe('Note')).fill(note);
  await page.getByRole('button', { name: 'Save note' }).dblclick(); // a slow save must not be sent twice
  await expect(page.locator('.tasks li').first()).toContainText('✓'); // saving takes time on a real disk
  await (await showMe('Search notes')).fill(note);
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByTestId('notes-status')).toHaveText('1 found, searched with fts5.');
  await page.getByRole('button', { name: 'Go back to: Use it' }).click();
  const program = `e2e ${Date.now()}`;
  // Stand in for scripts/xlab.sh reporting that a program is open.
  await page.route('**/api/host/probe', async (r) => {
    const body = await (await r.fetch()).json();
    await r.fulfill({ json: { ...body, repo: '/r', programs: [{ name: 'Kate', command: 'kate -b' }], xlab: { windows: [{ name: 'try', display: '90', title: 'notes.txt', program }], used: ['window', 'terminal'], menu: ['Kate (XLibre 25.3.0)'], tests: [{ program: 'okular', status: 'empty', cause: 'program', seconds: 2, text: 'its window stayed empty', when: '2026-01-01T00:00:00Z', picture: '' }, { program: 'mpv', command: 'mpv --idle', needs: '--vo=x11', keys: 'saves', status: 'opened', seconds: 3, text: 'mpv', when: '2026-01-01T00:00:00Z', picture: '' }], log: [['2026-01-01T00:00:00Z', 'FAILURE', 'kate opened on your desktop']] } }, headers: { 'access-control-allow-origin': '*' } });
  });
  await expect(page.getByTestId('use-command')).toHaveText('/r/scripts/xlab.sh run try kate -b');
  await expect(page.getByTestId('use-status')).toContainText('notes.txt');
  await expect(page.getByTestId('use-log')).toContainText('Failed kate opened on your desktop');
  await expect(page.getByTestId('use-tests')).toContainText('okular opened, but stayed empty');
  await expect(page.getByTestId('use-tests')).toContainText('Not tested yet: 1 of the 1 programs');
  await page.getByRole('button', { name: 'Copy results as text' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('okular: opened, but stayed empty');
  await page.getByLabel('What do you want to do?').selectOption('many');
  await page.getByLabel('What do you want to do?').selectOption('menu');
  await expect(page.getByTestId('use-command')).toHaveText('/r/scripts/xlab.sh menu kate -b');
  await expect(page.getByTestId('use-menu')).toContainText('Kate (XLibre 25.3.0)');
  await expect(page.getByTestId('use-tests')).toContainText('25.3.0 is not the cause');
  await expect(page.getByTestId('use-tests')).toContainText('Typing and saving work');
  await expect(page.getByTestId('use-compare')).toBeVisible();
  await page.getByRole('button', { name: 'Use mpv on 25.3' }).click();
  await expect(page.getByTestId('use-command')).toHaveText('/r/scripts/xlab.sh run try mpv --idle');
  await page.getByLabel('What do you want to do?').selectOption('file');
  await page.getByLabel('File', { exact: true }).fill('/tmp/my photo.jpg');
  await expect(page.getByTestId('use-command')).toHaveText("/r/scripts/xlab.sh open '/tmp/my photo.jpg'");
  await page.getByLabel('What do you want to do?').selectOption('copyin');
  await expect(page.getByTestId('use-command')).toHaveText('/r/scripts/xlab.sh copy-in try');
  await page.getByLabel('What do you want to do?').selectOption('many');
  await page.getByLabel('Kate', { exact: true }).check();
  await expect(page.getByTestId('use-command')).toHaveText("/r/scripts/xlab.sh test 'kate -b'");
  const verdict = page.getByTestId('use-status');
  await verdict.getByRole('button', { name: 'It has a problem' }).click();
  await page.getByLabel(`What is wrong with ${program}?`).fill('menus stay blank');
  await verdict.getByRole('button', { name: 'Save problem' }).click();
  await expect(page.getByTestId('use-verdicts')).toContainText(`${program} has a problem: menus stay blank`);
  await expect(verdict).toContainText('You said: has a problem');
  await page.getByRole('button', { name: 'Copy command for the failed ones' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('/r/scripts/xlab.sh test okular');
  await page.getByRole('button', { name: 'Next: Explicit Sync' }).click();
  await (await showMe('Synchronization')).selectOption('unfenced');
  await page.getByLabel('Synchronization').selectOption('explicit');
  await page.getByRole('button', { name: 'Next: Xsixel' }).click();
  await (await showMe('What changed on screen')).selectOption('caret');
  await (await showMe('Download .six file')).click();
  await page.getByRole('button', { name: 'Next: Xnamespace' }).click();
  await (await showMe('A client in')).selectOption('root');
  await (await showMe('Copy test')).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('docker run');
  await page.getByRole('button', { name: 'Next: Xmodesetting' }).click();
  await (await showMe('Rotation')).selectOption('90');
  await (await showMe('Copy command')).click();
  await expect(page.getByText('All steps complete')).toBeVisible();
});

// The helper itself is tested by scripts/test_control.py. Here it is played by the test.
test('local: the control desk asks its helper, and copies commands without one', async ({ page, context }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await open(page, LOCAL_URL);
  await expect(page.getByTestId('desk-status')).toHaveText('Buttons copy commands');
  const box = page.getByLabel('Find or run anything');
  await box.fill('kate notes.txt');
  await box.press('Enter');
  await expect(page.getByTestId('desk-said')).toContainText('Copied');
  expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(/xlab\.sh run try kate notes\.txt$/);

  const asked: object[] = [];
  let films = '';
  const asks: Record<string, string>[] = []; // what the page wanted from the history
  const sounds: string[] = []; // which kind of sound the page asked for
  let on = true;
  let outdated = false; // the helper is older than the page
  let picture = Buffer.alloc(0);
  let far: http.ServerResponse | undefined; // what the shown desktop sends
  const endless = http.createServer((q, s) => {
    s.writeHead(200, { 'access-control-allow-origin': '*', ...(q.url === '/sound' ? { 'content-type': 'audio/opus' } : {}) });
    if (q.url === '/screen') { far = s; s.write(picture.subarray(0, 40)); setTimeout(() => s.write(picture.subarray(40)), 50); } else if (q.url!.startsWith('/tasks')) {
      const row = { pid: 7, start: 70, parent: 1, group: 7, comm: 'kate', name: 'kate', program: 'kate', grew: 0, command: 'kate -b', user: 'me', mine: true, needed: false, state: 'S', nice: 0, threads: 3, cpu: 12, mem: 90, gpu: -1, gmem: -1, engines: {}, exact: true };
      const all = { cpu: 30, cores: 4, load: 1, used: 2000, total: 8000, swap: 0, gpu: { driver: 'i915', busy: null, awake: 40, mhz: 650 } };
      for (const node of ['here', 'attic']) s.write(`${JSON.stringify({ node, all: { ...all, waits: { cpu: node === 'attic' ? 89 : 1, io: 0, memory: 0 } }, new: [row, { ...row, pid: 8, group: 7, cpu: 3 }, { ...row, pid: 9, start: 90, group: 9, name: 'gone soon' }], set: [], gone: [] })}\n`);
      s.write(`${JSON.stringify({ node: 'attic', all: { ...all, waits: { cpu: 89, io: 0, memory: 0 } }, new: [], set: [{ pid: 7, cpu: 50 }], gone: [9] })}\n`);
    } else { // 12 pieces of silence, packed, each with its length ahead of it, cut anywhere
      const sound = Buffer.concat(Array.from({ length: 12 }, () => Buffer.from([0, 3, 0xfc, 0xff, 0xfe])));
      s.write(sound.subarray(0, 7)); setTimeout(() => s.write(sound.subarray(7)), 50);
    }
  });
  await new Promise<void>((ok) => { endless.listen(0, '127.0.0.1', ok); });
  await page.route('http://127.0.0.1:45678/**', async (r) => {
    const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': 'authorization, content-type' };
    const url = new URL(r.request().url());
    const answer = (json: object, status = 200) => r.fulfill({ status, headers: cors, json });
    if (r.request().method() === 'OPTIONS') { await r.fulfill({ status: 204, headers: cors }); return; }
    if (url.pathname === '/key') { await answer({ key: 'k' }); return; }
    if (url.searchParams.get('since')) await new Promise((ok) => { setTimeout(ok, 500); }); // nothing new for a while
    if (!on || r.request().headers().authorization !== 'Bearer k') { await answer({ error: 'wrong key' }, 403); return; }
    if (url.pathname === '/do') {
      const want = r.request().postDataJSON();
      asked.push(want);
      if (want.do === 'why') {
        const p = { name: 'kate', pid: 7, start: 70, user: 'me', mine: true, needed: false, items: ['7:70', '8:70'], unit: '', scope: '', calls: '' };
        const cpu = (asked as { do: string }[]).filter((a) => a.do === 'why').length > 1 ? 12 : 89;
        await answer({ ok: true, said: { took: 6, waits: { cpu, io: 0, memory: 0 }, cores: 4, screen: { standby: true }, limited: [], paused: [], film: ['attic: the graphics card can unpack <b>H.264</b>.', '  1. The driver leaves it out.'], found: cpu < 25 ? [] : [{ what: 'cpu', share: cpu, unit: '%', who: [{ ...p, n: 117.2, for: [['its cache of web pages (Cache2 I/O)', 1.1]], files: [['~/<b>film</b>', 0.4]], by: 'bash', as: 'journalctl -k', from: '<b>shed</b>', runs: 2, since: 14, does: [['unpacking video', 96]], hand: true, asked: [['<b>asker</b>', 9]], about: 'It should do nothing' }, { ...p, pid: 3, name: 'Xorg', needed: true, n: 9 }], hurt: [{ ...p, name: 'firefox', n: 40 }] }] } });
        return;
      }
      const words: Record<string, object | string> = { prove: { proven: true, text: 'Proven: <b>kate</b> is a cause' }, wake: 'is on now', package: 'It opened in a terminal', about: { exe: '/usr/bin/kate', package: 'kate', version: '1-2', old: true, libraries: ['libQt6Core.so.6'], damaged: [], unit: '' } };
      if (words[want.do] || want.action === 'limit50') { await answer({ ok: true, said: words[want.do] || 'kate: takes at most half a processor' }); return; }
      await answer({ ok: true, said: want.what === 'look' ? [{ scope: 'user', name: 'watch.service', goal: 'watch.timer', about: 'Watcher', state: 'inactive (dead)', result: 'exit-code', restarts: 0, enabled: 'enabled', file: '/x/watch.service', runs: '/x/watch', commands: {}, text: 'TriggeredBy: <watch.timer>' }] : want.do === 'radio' ? { said: 'wlp2s0 works again: spare' } : 'done' });
      return;
    }
    if (url.pathname === '/screen') { // one red dot as a whole desktop, then nothing new for a while
      films = url.searchParams.get('film') || '';
      const dot = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC', 'base64');
      picture = Buffer.concat([Buffer.from(`${JSON.stringify({ n: 1, w: 1000, h: 500, rects: [[0, 0, 1, 1, dot.length, 'png']] })}\n`), dot,
        // Then a piece of film (VP8), all blue, of which two parts are new.
        Buffer.from(`${JSON.stringify({ n: 2, w: 1000, h: 500, ms: 9, rects: [[64, 64, 64, 64, FILM.length, 'vp8'], [512, 256, 64, 64, 0, 'vp8']] })}\n`), FILM]);
    }
    if (url.pathname === '/sound') sounds.push(url.searchParams.get('as') || '');
    if (['/screen', '/sound', '/tasks'].includes(url.pathname)) { // answers without an end need a real server
      await r.continue({ url: `http://127.0.0.1:${(endless.address() as AddressInfo).port}${url.pathname}` });
      return;
    }
    if (url.pathname === '/history') { // what was recorded, made up
      const said = { id: 1, node: 'attic', at: Date.now() / 1000 - 300, last: Date.now() / 1000 - 60, level: 3, guess: 0, source: 'journal', who: 'kate', unit: 'app.scope', pid: 7, program: 'kate', run: '7:70', text: 'it <b>broke</b>:\n  code 7', times: 4, speakers: 1 };
      const end = Number(url.searchParams.get('end')) || Date.now() / 1000;
      asks.push(Object.fromEntries(url.searchParams));
      await answer({
        net: { start: end - 900, end, step: 60, why: '', marks: [{ node: 'attic', at: end - 300, level: 4, who: 'connections', text: 'attic is now reached by 198.51.100.2, because <b>x</b>' }],
          nodes: { here: { ways: {}, cards: {} }, attic: { cards: {}, now: { now: '198.51.100.2', since: end - 300, slow: 'All 2 direct ways to attic are slow in the same step.', rows: [{ key: '', address: '192.0.2.2', kind: 'the usual address', card: '', hops: 1, ok: false, why: '<b>no answer</b>', at: end - 60 },
            { key: '198.51.100.2', address: '198.51.100.2', kind: 'Wi-Fi', card: 'wlp1s0', hops: 1, ok: true, ms: 5600, slowest: ['opening the session', 4100], why: '', at: end - 60, ping: 12, loss: 20 }, { key: '203.0.113.9', address: '203.0.113.9', kind: 'Wi-Fi', card: 'wlp2s0', hops: 1, ok: false, away: true, why: 'Network is unreachable', at: end - 60 }] },
          ways: { '': [[8, 12, 12, 9, 1, null], [9, 12, 6, 10, 1, null], [10, 12, 0, null, 0, 0], [11, 12, 0, null, 0, null]], '198.51.100.2': [[9, 12, 12, 11, 0, null], [10, 12, 12, 12, 1, 1]] } } } },
        repeats: { start: end - 3600, end, more: false, rows: [{ node: 'attic', who: 'watch', unit: 'watch.service', level: 3, n: 1200, kinds: 1, parts: [0, 3, 9], from: ['here'], callers: [], said: [{ n: 1200, at: end - 3600, last: end, level: 3, guess: 6, who: 'watch', text: 'Error: <i>locked</i>' }] }] },
        recent: { attic: [{ run: '7:70', bad: 4, odd: 0 }], here: [] },
        messages: { rows: [said], more: false },
        busiest: [{ node: 'attic', name: 'kate', command: 'kate -b', runs: 1, before: 20, cpu: 53, peak: 90, mem: 180 }],
        moment: { links: [], nodes: [{ node: 'attic', at: end, cpu: 70, cores: 4, used: 3000, programs: [{ pid: 7, start: 70, name: 'kate', command: 'kate -b', user: 'me', cpu: 80, mem: 200, gpu: null, parts: 2 }], marks: [] }] },
        links: { why: {}, links: [{ node: 'here', name: 'gone soon', run: '9:90', other: 'attic', oname: 'kate', orun: '7:70', port: 9000, up: 1250000, down: 500, rtt: 2.5, again: 0, n: 1 },
          { node: 'attic', name: 'kate', run: '7:70', other: '', oname: 'the Internet', orun: '', port: 0, up: 10, down: 10, rtt: null, again: 0, n: 3 }] },
        timeline: { start: end - 3600, end, step: 15, first: end - 600, last: end, size: 5000000, trouble: '', peaks: [{ node: 'attic', what: 'cpu', at: end - 600, value: 90, total: 8000 }], nodes: { attic: { health: [[200, 50, 90, 40, null], [201, 60, 60, 41, null], [239, 10, 10, 41, null]], said: [[236, 4, 1, 9]] }, here: { health: [], said: [] } } },
      }[url.searchParams.get('ask')!]!);
      return;
    }
    if (url.searchParams.get('node')) { await answer({ programs: [{ name: 'Far program', command: 'farp', icon: '' }], settings: [] }); return; }
    if (url.pathname === '/menus') { await answer({ programs: [{ name: 'Kate', command: 'kate -b', icon: '', kinds: ['Text editors'] }, { name: 'Calculator', command: 'xcalc', icon: '', kinds: ['Accessories'] }], settings: [{ name: 'Mouse', command: 'mouse-settings', icon: '' }] }); return; }
    await answer({ now: `a.${outdated}`, outdated, menus: 'm', screens: [{ name: 'work', windows: [{ id: '0x1', title: 'notes', active: true, hidden: false, zoomed: false }, { id: '0x2', title: 'later', active: false, hidden: true, zoomed: false }] }],
      jobs: [{ id: 1, label: 'test kate', state: 'running', text: 'opening', stoppable: true }],
      nodes: [{ name: 'home', address: '192.0.2.1', state: 'here' }, { name: 'attic', address: '192.0.2.2', state: 'ok', menus: 'x', desktop: ':0', health: { load: 0.5, cores: 4, memory: 40, disk: 50, up: 90000 }, windows: [{ id: '0x9', pid: 8, title: 'far notes', active: true, hidden: false, zoomed: false }],
        ways: { now: '198.51.100.2', since: Date.now() / 1000 - 300, rows: [{ key: '', address: '192.0.2.2', kind: 'the usual address', card: '', hops: 1, ok: false, why: '<b>no answer</b>', at: Date.now() / 1000 - 60 },
          { key: '198.51.100.2', address: '198.51.100.2', kind: 'Wi-Fi', card: 'wlp1s0', hops: 1, ok: true, ms: 210, why: '', at: Date.now() / 1000 - 60 }] },
        radios: { why: '', asleep: [{ uuid: '1', network: 'spare', card: 'wlp2s0' }, { uuid: '2', network: 'old', card: 'wlp9s9', gone: true }], causes: [{ card: 'wlp2s0', what: 'the network was not found', times: 3, at: 1, line: 'wlp2s0: <i>ssid-not-found</i>' }],
          cards: [{ card: 'wlp1s0', kind: 'Wi-Fi', usb: false, network: 'home', step: 5, state: 'healthy', why: '', order: 1, signal: -58, again: 11, router: 2.3, drops: [Date.now() / 1000 - 4000, Date.now() / 1000 - 600, Date.now() / 1000 - 300], restless: { drops: 3, calm: 1463 } }, { card: 'wlp2s0', kind: 'Wi-Fi', usb: true, network: '', step: 1, state: 'down', why: 'connecting failed: The Wi-Fi network could not be found', order: 0 }] },
        network: { watchdog: { overall: 'degraded', card: 'wlp1s0', why: ['no <i>lease</i>'], radios: { wlp1s0: 'healthy' }, at: Date.now() / 1000 } } },
        { name: 'shed', address: '192.0.2.3', state: 'key', why: 'it does not know a key of yours yet. Set up sign-in' }] });
  });
  await page.goto('about:blank');
  await page.goto(`${LOCAL_URL}#control=45678.once`);
  await expect(page.getByTestId('desk-status')).toHaveText('Buttons work directly');
  await expect(page.getByRole('button', { name: 'Settings (1)' })).toBeVisible();
  expect(page.url()).not.toContain('control');
  await page.getByTestId('desk-groups').getByRole('button', { name: /^Text editors/ }).click();
  await expect(page.getByTestId('desk-items').getByRole('button', { name: /^Pin/ })).toHaveAccessibleName('Pin Kate'); // one, and only this one
  await page.getByTestId('desk-groups').getByRole('button', { name: /^All/ }).click();
  await page.getByRole('button', { name: 'Pin Calculator' }).click();
  await page.keyboard.press('1');
  await page.getByRole('combobox', { name: /^Screen/ }).selectOption('work');
  await page.keyboard.press('Escape');
  await page.locator('h1').click();
  await page.keyboard.press('/');
  await page.keyboard.type('kate a.txt');
  await page.keyboard.press('Enter');
  await box.fill('ka');
  await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(2);
  await box.press('ArrowDown');
  await expect(page.getByRole('listbox').getByRole('option', { selected: true })).toContainText('run');
  await box.fill('mouse');
  await box.press('Enter');
  await box.fill('notes');
  await box.press('Enter');
  await page.getByRole('button', { name: 'Show: later' }).click();
  await page.getByRole('button', { name: 'Hide: notes' }).click();
  await page.getByRole('article', { name: 'Screen work' }).getByRole('button', { name: 'To front' }).click();
  await page.getByRole('button', { name: 'Stop it' }).click();
  await page.getByRole('button', { name: 'Tools', exact: true }).click();
  await page.getByRole('button', { name: /^Is 25\.3\.0 to blame\?/ }).click();
  // Another node: the same buttons, for that computer.
  const nodes = page.getByTestId('desk-nodes');
  await nodes.getByRole('button', { name: /^shed/ }).click();
  await page.getByRole('button', { name: 'Set up sign-in' }).click();
  await nodes.getByRole('button', { name: /^attic/ }).click();
  await expect(page.getByTestId('desk-far')).toContainText('memory 40 %');
  // Its usual address fails, so another way is used. What a node says is shown as it is, never as a part of the page.
  // One line says what needs you, the worst first. You can put one aside for a day; then the next one is told.
  const needs = page.getByTestId('desk-attention');
  await expect(needs).toContainText('shed cannot be reached');
  await expect(needs).toContainText('and 4 more');
  await needs.getByRole('button', { name: 'Hide for a day' }).click();
  await expect(needs).toContainText('attic is reached by another way since');
  // One view at a time. The arrow keys go from tab to tab, and only Enter opens one.
  const tab = (name: string | RegExp) => page.getByRole('tab', { name });
  await expect(page.getByRole('tab')).toHaveText(['Programs and windows', 'Desktop of attic', 'Task manager', 'Network']);
  await tab('Programs and windows').focus();
  await page.keyboard.press('ArrowLeft');
  await expect(tab('Network')).toBeFocused();
  await expect(tab('Network')).toHaveAttribute('aria-selected', 'false');
  // The network in one picture: the verdict first, then every way in time, then the first step of a card that fails.
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('desk-items')).toHaveCount(0);
  const ways = page.getByTestId('net-ways');
  await expect(page.getByTestId('net-dog')).toContainText('degraded · wlp1s0 healthy (first)no <i>lease</i>');
  await ways.getByRole('button', { name: 'Test all ways now' }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'ways', node: 'attic' });
  asked.pop();
  const net = page.getByTestId('desk-network');
  const verdict = net.getByTestId('net-verdict').getByRole('listitem');
  await expect(verdict).toHaveCount(6);
  await expect(verdict.first()).toContainText('shed cannot be reached'); // the worst first
  await expect(net.getByTestId('net-verdict')).toContainText('20 % of the pings to attic were lost');
  await expect(net.getByTestId('net-verdict')).toContainText('so there is no reserve');
  const attic = net.getByTestId('net-node').filter({ hasText: 'the usual address' });
  await expect(attic).toContainText('signing in takes 5.6 s, 4.1 s of it for opening the session');
  await expect(attic.getByTestId('net-slow')).toContainText('slow in the same step.');
  await expect(attic).toContainText('38 % answered, 9.5 ms, longest gap 2 minutes; 1 of 1 sign-ins failed');
  await expect(attic).toContainText('1 more of its addresses is in networks that this computer, or the node in between, is not in now');
  await expect(attic).toContainText('1 of 2 ways work · 0 of 2 cards steady');
  await expect(attic).toContainText('<b>no answer</b>');
  // What is closed stays closed after coming back, and its line still says how it is.
  await net.getByRole('button', { name: 'Close all' }).click();
  await expect(net.getByTestId('net-card')).toHaveCount(0);
  await tab('Task manager').click();
  await tab('Network').click();
  await expect(net.getByTestId('net-node').filter({ hasText: '1 of 2 ways work · 0 of 2 cards steady' })).toHaveCount(1);
  await expect(net.getByTestId('net-card')).toHaveCount(0);
  // A node that you pick opens, once: closed again, it does not come back by itself.
  const picked = net.getByTestId('net-node').filter({ hasText: '1 of 2 ways work · 0 of 2 cards steady' }).locator('.fold');
  await page.getByTestId('desk-nodes').getByRole('button', { name: /^attic/ }).click();
  await expect(picked).toHaveAttribute('aria-expanded', 'true');
  await picked.click();
  await tab('Task manager').click();
  await tab('Network').click();
  await expect(picked).toHaveAttribute('aria-expanded', 'false');
  await net.getByRole('button', { name: 'Open all' }).click();
  // A card that works now but keeps dropping out is not called fine; when it did is on the same time line.
  const shaky = net.getByTestId('net-card').filter({ hasText: 'wlp1s0' });
  await expect(shaky).toContainText('Unstable: it dropped out 3 times in the last hour. Without more trouble it counts as steady in 24 minutes.');
  await expect(attic.locator('.drop')).toHaveCount(2); // the third was before this time
  const lane = attic.getByRole('img').first();
  expect(await lane.locator('rect[fill="#dc3c3d"]').evaluateAll((all) => all.map((r) => Number(r.getAttribute('height'))))).toEqual([13, 26, 26]); // half lost, then all
  await lane.evaluate((e) => e.scrollIntoView({ block: 'center' }));
  const strip = (await lane.boundingBox())!;
  await page.mouse.move(strip.x + (strip.width * 9.5) / 15, strip.y + strip.height / 2); // the same moment in all rows
  await expect(attic).toContainText('6 of 12 answered, 10 ms');
  await expect(attic).toContainText('12 of 12 answered, 11 ms');
  await page.mouse.move(0, 0);
  await expect(net.getByTestId('net-marks')).toContainText('is now reached by 198.51.100.2, because <b>x</b>');
  const spare = net.getByTestId('net-card').filter({ hasText: 'wlp2s0' });
  await expect(spare.getByRole('listitem')).toHaveText([/✔ On/, /✖ Joined/, /· Address/, /· Router/, /· Internet/]);
  await spare.getByRole('button', { name: 'Connect it again' }).click();
  await page.getByRole('button', { name: 'Yes', exact: true }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'radio', node: 'attic', action: 'connect', card: 'wlp2s0' });
  await expect(net.getByRole('status')).toHaveText('wlp2s0 works again: spare');
  await spare.getByRole('button', { name: 'Let it connect by itself' }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'radio', node: 'attic', action: 'auto', card: 'wlp2s0' });
  await expect(spare).toContainText('belongs to wlp9s9, and attic has no such card now');
  await spare.getByRole('button', { name: 'Let this card use it' }).click();
  await page.getByRole('button', { name: 'Yes', exact: true }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'radio', node: 'attic', action: 'adopt', card: 'wlp2s0' });
  asked.splice(-3);
  // Its desktop: nothing is sent there before you say so. Then mouse, keys and a modifier.
  await tab('Desktop of attic').click();
  await expect(page.getByTestId('desk-network')).toHaveCount(0);
  const view = page.getByTestId('desk-screen');
  const canvas = view.locator('canvas');
  await expect.poll(() => canvas.evaluate((c: HTMLCanvasElement) => [c.width, ...c.getContext('2d')!.getImageData(0, 0, 1, 1).data])).toEqual([1000, 255, 0, 0, 255]);
  await expect(page.getByTestId('desk-sound')).toHaveCount(0); // the sound plays, so nothing is said about it
  await expect.poll(() => (asked as { seen?: number }[]).filter((a) => a.seen && 'ms' in a).at(-1)?.seen).toBe(2); // the brake is told
  await expect.poll(() => asked).toContainEqual(expect.objectContaining({ do: 'input', seen: 10, events: [] })); // and how much of the sound has arrived
  expect(sounds).toEqual(['opus']);
  expect(asked).toContainEqual(expect.objectContaining({ film: ['vp9', 'vp8'] })); // this browser can play both
  expect(films).toBe('vp9,vp8'); // and the node knows it before its first picture
  expect(await canvas.evaluate((c: HTMLCanvasElement) => [[70, 70], [520, 300], [200, 200]].map(([x, y]) => c.getContext('2d')!.getImageData(x, y, 1, 1).data[2] > 200))).toEqual([true, true, false]);
  // It says how long its own work took, so that the node does not take a slow browser for a slow way. And it can say why it is slow.
  expect((asked as { seen?: number, ms?: number, work?: number, waited?: boolean }[]).filter((a) => a.seen && 'ms' in a).every((a) => a.ms! >= 0 && a.work! >= 0 && typeof a.waited === 'boolean')).toBe(true);
  await view.getByRole('button', { name: 'Why is it slow?' }).click();
  await expect.poll(() => asked.filter((a) => (a as { do: string }).do === 'audit')).toEqual([{ do: 'audit', node: 'attic' }]);
  const before = (asked as { do: string }[]).findIndex((a) => a.do === 'input');
  asked.splice(before);
  await canvas.click();
  expect(asked.length).toBe(before);
  await view.getByRole('button', { name: 'Use mouse and keyboard' }).click();
  await expect.poll(() => asked).toContainEqual(expect.objectContaining({ clip: true })); // from now on it may tell what is copied there
  await canvas.click();
  await page.keyboard.press('Shift+KeyA');
  await page.keyboard.press('ArrowUp');
  const sent = () => (asked.splice(before) as { do: string, events: (string | number)[][] }[]).flatMap((a) => (a.do === 'input' ? a.events : [[a.do]]));
  const all: (string | number)[][] = [];
  await expect.poll(() => { all.push(...sent()); return all.filter(([kind]) => kind !== 'move'); }).toEqual([['button', 1, 1], ['button', 1, 0], ['hold', 'Shift', 1], ['key', 'A'], ['hold', 'Shift', 0], ['key', 'ArrowUp']]);
  expect(all.find(([kind]) => kind === 'move')).toEqual(['move', 500, 250]);
  // Copied there, pasted there again: the text goes ahead of the key, and Ctrl stays down until the key has gone.
  far!.write(`${JSON.stringify({ clip: 'över there' })}\n`);
  await expect(view.getByTestId('desk-copied')).toContainText('Copied from attic: 10 characters');
  all.length = 0;
  await page.keyboard.press('Control+v');
  await expect.poll(() => { all.push(...sent()); return all; }).toEqual([['hold', 'Control', 1], ['clip', 'över there'], ['key', 'v'], ['hold', 'Control', 0]]);
  far!.write(`${JSON.stringify({ clip: '', why: 'nothing was copied there' })}\n`);
  await expect(view.getByTestId('desk-copied')).toContainText('attic: nothing was copied there.');
  // A film with half the size fills the same place, and what the page does not know is no reason to stop.
  const how = { film: true, fine: 900, way: 8, now: 9, flow: 1.8, limit: 'way', half: true, changes: 1, cpu: 5, io: 66, memory: 0, monitor: 'standby', packets: true, lost: 7 };
  far!.write(Buffer.concat([Buffer.from(`${JSON.stringify({ n: 3, w: 2000, h: 1000, ms: 9, rects: [[128, 128, 128, 128, FILM.length, 'vp8']], how, new: 1 })}\n`), FILM]));
  await expect.poll(() => canvas.evaluate((c: HTMLCanvasElement) => [c.width, ...[[130, 130], [250, 250], [600, 600]].map(([x, y]) => c.getContext('2d')!.getImageData(x, y, 1, 1).data[2] > 200)])).toEqual([2000, true, true, false]);
  // A monitor in standby gives everything there one picture a second. It says so, and one button switches it on.
  await view.getByTestId('desk-asleep').getByRole('button', { name: 'Switch it on' }).click();
  await expect.poll(() => asked).toContainEqual(expect.objectContaining({ do: 'input', wake: true }));
  far!.write(`${JSON.stringify({ n: 4, w: 1000, h: 500, rects: [], opened: { 'signing in': 0.4, 'the first picture': 0.2 }, how: { ...how, monitor: '' } })}\n`);
  await expect(view.getByTestId('desk-asleep')).toHaveCount(0);
  await expect(view.getByTestId('desk-rate')).toContainText('Opened in 0.6 s: signing in 0.4 s, the first picture 0.2 s.');
  // That line needs 3 pictures within one second. On 1 Jan 2027 a busy disk pulled the few that were sent before apart, and it never came. So they are sent at once.
  let sentN = 4;
  await expect(async () => {
    const some = [1, 2, 3, 4].flatMap(() => [Buffer.from(`${JSON.stringify({ n: sentN += 1, w: 1000, h: 500, ms: 9, rects: [[128, 128, 128, 128, FILM.length, 'vp8']], how: { ...how, monitor: '' } })}\n`), FILM]);
    far!.write(Buffer.concat(some));
    await expect(view.getByTestId('desk-rate')).toContainText('7 of 100 packets get lost and are sent again.', { timeout: 1500 });
  }).toPass({ timeout: 20000 });
  // Full screen is all picture, and no message moves it or changes its size, neither there nor in the page.
  const place = () => view.locator('canvas').evaluate((c) => { const r = c.getBoundingClientRect(); return [r.x, r.y + (document.fullscreenElement ? 0 : scrollY), r.width, r.height].map(Math.round); });
  const before2 = await place();
  far!.write(`${JSON.stringify({ clip: 'more' })}\n`);
  await expect(view.getByTestId('desk-copied')).toContainText('4 characters');
  expect(await place()).toEqual(before2);
  await view.getByRole('button', { name: 'Full screen' }).click();
  const whole = () => page.evaluate(() => [0, 0, innerWidth, innerHeight]);
  await expect.poll(async () => (await place()).join()).toBe((await whole()).join());
  await expect(view.getByRole('button', { name: 'Leave full screen' })).toBeHidden(); // after some seconds
  far!.write(`${JSON.stringify({ clip: '', why: 'nothing was copied there' })}\n`);
  await view.getByRole('button', { name: 'Show the buttons' }).click();
  await expect(view.getByTestId('desk-copied')).toBeVisible();
  expect(await place()).toEqual(await whole());
  await view.getByRole('button', { name: 'Leave full screen' }).click();
  await expect.poll(place).toEqual(before2);
  await view.getByRole('button', { name: 'Stop using it' }).click();
  await view.getByRole('button', { name: 'Close the view' }).click();
  // Again and again, while the state changes each half second: never two of the same. Until 28 Dec 2026 copies were left over.
  for (let i = 0; i < 3; i += 1) {
    await tab('Desktop of attic').click();
    await expect(view.locator('canvas')).toHaveCount(1);
    await page.waitForTimeout(700);
    await tab('Programs and windows').click();
    await expect(needs).toHaveCount(1);
    await expect(page.getByRole('tabpanel')).toHaveCount(1);
    await expect(view).toHaveCount(0);
  }
  await page.getByRole('button', { name: 'Copy files' }).click();
  await page.getByLabel('File or folder').fill('a b');
  await page.getByRole('button', { name: 'Copy', exact: true }).click();
  await expect.poll(() => { all.push(...sent()); return all.at(-1); }).toEqual(['copy']);
  // From attic to this desktop, to its own, to a screen here. Then from here to attic.
  const places = page.getByTestId('desk-places');
  await expect(page.getByTestId('desk-route')).toContainText('run on attic and open on the desktop of home');
  await expect(places.getByRole('button', { name: 'shed' })).toBeDisabled();
  await page.getByRole('button', { name: 'Far program', exact: true }).click();
  await places.getByRole('button', { name: 'attic' }).click();
  await page.getByRole('button', { name: 'Far program', exact: true }).click();
  await places.getByRole('button', { name: '25.3.0 screen here' }).click();
  await page.getByRole('button', { name: 'Pin Far program' }).click();
  await box.fill('far program');
  await box.press('Enter');
  await page.getByRole('button', { name: 'Close: far notes on attic' }).click();
  await nodes.getByRole('button', { name: /^home/ }).click();
  await expect(page.getByTestId('desk-pins')).toContainText('Far program from attic');
  await places.getByRole('button', { name: 'attic' }).click();
  await page.getByRole('button', { name: 'Kate', exact: true }).click();
  await page.getByTestId('desk-pins').getByRole('button', { name: /Far program/ }).click();
  await expect.poll(() => asked).toEqual([{ do: 'run', command: 'xcalc', where: 'try', size: '1100x700' }, { do: 'run', command: 'kate a.txt', where: 'work' }, { do: 'setting', command: 'mouse-settings' },
    { do: 'go', screen: 'work', id: '0x1' }, { do: 'go', screen: 'work', id: '0x2' }, { do: 'window', screen: 'work', action: 'hide', id: '0x1' }, { do: 'screen', action: 'front', screen: 'work' },
    { do: 'stopjob', id: 1 }, { do: 'tool', tool: 'compare', command: 'kate -b' }, { do: 'signin', node: 'shed' },
    { do: 'run', node: 'attic', command: 'farp', where: 'desktop' }, { do: 'run', node: 'attic', command: 'farp', where: 'theirs' },
    { do: 'run', node: 'attic', command: 'farp', where: 'try', size: '1100x700' }, { do: 'window', node: 'attic', action: 'close', id: '0x9' },
    { do: 'run', command: 'kate -b', where: '@attic' }, { do: 'run', node: 'attic', command: 'farp', where: 'try', size: '1100x700' }]);
  // The task manager: programs of all nodes, what changed, and ending one after a question.
  await tab('Task manager').click();
  const manager = page.getByTestId('desk-tasks');
  await manager.getByRole('button', { name: 'All nodes' }).click();
  await expect(manager.locator('tbody tr')).toHaveCount(3); // the third one on attic has ended
  await expect(manager.locator('tbody tr').first()).toContainText(/kate × 2\s*attic\s*53 %\s*180 MB\s*\?\s*\?\s*me/); // the most work first; unknown is not 0
  await manager.locator('tbody .title').first().click();
  await page.keyboard.press('Delete');
  await page.getByRole('button', { name: 'Yes', exact: true }).click();
  await expect(page.getByTestId('task-said')).toHaveText('attic: done');
  expect(asked.at(-1)).toEqual({ do: 'task', node: 'attic', action: 'end', program: 'kate', items: ['7:70'] });
  // Its window, another node for it, several at once, and a comparison.
  await manager.getByRole('button', { name: 'Close window' }).click();
  await expect(page.getByTestId('task-said')).toContainText('Asked “far notes” to close');
  expect(asked.at(-1)).toEqual({ do: 'window', node: 'attic', action: 'close', id: '0x9' });
  await manager.getByLabel('Open kate on').selectOption('home');
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'run', command: 'kate', where: 'desktop' });
  await manager.getByLabel('Choose kate on attic').check();
  await manager.getByLabel('Choose gone soon on home').check();
  await expect(page.getByTestId('task-picks')).toContainText('2 chosen on 2 nodes');
  await page.getByTestId('task-picks').getByRole('button', { name: 'Pause' }).click();
  await expect(page.getByTestId('task-said')).toContainText('attic: done');
  expect(asked.slice(-2)).toEqual(expect.arrayContaining([{ do: 'task', node: 'attic', action: 'pause', program: 'kate', items: ['7:70', '8:70'] }, { do: 'task', node: 'here', action: 'pause', program: 'gone soon', items: ['9:90'] }]));
  await expect(manager.getByRole('button', { name: 'Compare from now' })).toBeHidden(); // it waits in the menu
  await manager.getByText('Options', { exact: true }).click();
  await manager.getByRole('button', { name: 'Only mine' }).click();
  await expect(manager.locator('summary').first()).toHaveText('Options (1 on)'); // nothing hidden changes the table unseen
  await manager.getByRole('button', { name: 'Only mine' }).click();
  await page.keyboard.press('Escape');
  await expect(manager.getByRole('button', { name: 'Only mine' })).toBeHidden();
  await manager.getByText('Options', { exact: true }).click();
  await manager.getByRole('button', { name: 'Compare from now' }).click();
  await expect(page.getByTestId('task-compared')).toContainText('0 new programs, 0 ended, 0 changed');
  await manager.getByRole('button', { name: 'Stop comparing' }).click();
  // An update without its last step: the helper is older than this page. It says so first, and one button starts it again.
  outdated = true;
  const attention = page.getByTestId('desk-attention');
  await expect(attention).toContainText('the helper behind these buttons still is the old one');
  await expect(attention.getByRole('button', { name: 'Hide for a day' })).toHaveCount(0);
  await attention.getByRole('button', { name: 'Start it again' }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'renew' });
  outdated = false;
  await expect(attention).not.toContainText('old one');
  // What holds a node up: who, the proof, and measured again after each step. Nothing is done to what the session needs.
  const stalls = manager.getByTestId('stalls').nth(1);
  await expect(stalls).toContainText('attic: in the last 10 s programs waited for a processor 89 % of the time');
  await stalls.getByRole('button', { name: 'What holds it up?' }).click();
  await expect(stalls.getByTestId('stall').first()).toContainText('Programs waited for a processor in 89 % of 6 s');
  await expect(stalls.getByTestId('stall-who')).toHaveCount(2);
  await expect(stalls.getByTestId('stall-who').nth(1).getByRole('button')).toHaveCount(0);
  await expect(stalls.getByTestId('stall-who').first()).toContainText('It used the disk for its cache of web pages (Cache2 I/O) 1.1 MB/s.It was started by bash, which came from <b>shed</b> through ssh, as journalctl -k. 2 of it run at the same time. So the cure is on <b>shed</b>.Connected to it meanwhile, so perhaps it works for them: <b>asker</b> (9 of 12 looks).It should do nothing.It went through ~/<b>film</b> 0.4 MB/s.');
  await expect(stalls.getByTestId('stall').first()).toContainText('attic: the graphics card can unpack <b>H.264</b>.1. The driver leaves it out.');
  await stalls.getByRole('button', { name: 'Prove it' }).click();
  await expect(stalls.getByTestId('stall-proof')).toHaveText('✔ Proven: <b>kate</b> is a cause.');
  await stalls.getByLabel('Limit kate').selectOption('limit50');
  await expect(stalls.getByTestId('stall-said')).toHaveText('kate: takes at most half a processor. Programs waited for a processor 89 % of the time before, 12 % now.');
  await stalls.getByRole('button', { name: 'Switch it on' }).click();
  await expect(stalls.getByTestId('stall-said')).toHaveText('attic: is on now.');
  expect((asked as { do: string }[]).filter((a) => ['why', 'prove', 'wake'].includes(a.do) || (a as { action?: string }).action === 'limit50')).toEqual([{ do: 'why', node: 'attic' }, { do: 'prove', node: 'attic', program: 'kate', items: ['7:70', '8:70'] },
    { do: 'task', node: 'attic', action: 'limit50', program: 'kate', items: ['7:70', '8:70'] }, { do: 'why', node: 'attic' }, { do: 'wake', node: 'attic' }]);
  await stalls.getByRole('button', { name: 'Close' }).click();
  await manager.getByRole('button', { name: 'Is it damaged or out of date?' }).click();
  await expect(manager.getByTestId('origin')).toContainText('It was updated while it ran');
  await manager.getByRole('button', { name: 'Install it anew' }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'package', node: 'attic', action: 'reinstall', package: 'kate' });
  // What was said, word for word, never as HTML; in the row of its program, and in the history.
  await expect(manager.locator('tbody tr').first()).toContainText('✖ 4');
  await expect(manager.getByTestId('messages').locator('pre')).toHaveText('it <b>broke</b>:\n  code 7');
  await manager.getByRole('button', { name: 'History and messages' }).click();
  await expect(manager.getByTestId('time-node')).toHaveCount(2);
  await expect(manager.getByTestId('time-node').filter({ hasText: 'home' })).toContainText('nothing recorded in this time yet');
  await expect(manager.getByTestId('messages')).toContainText('✖ error attic: kate[7], app.scope');
  await expect(manager.getByTestId('messages')).toContainText('× 4 since');
  await expect(manager.getByTestId('busiest')).toContainText('▲ 33 %');
  await expect(manager.getByTestId('peaks')).toContainText('attic work, 90 %');
  // What comes again and again: its words, the service behind it, and switching that off on the other node.
  const loops = manager.getByTestId('repeats');
  await expect(loops).toContainText('✖ attic: watch.service × 1,200');
  await expect(loops.locator('pre').first()).toHaveText('watch: error (sent as info): Error: <i>locked</i>');
  await expect(loops).toContainText('It names home, a node of yours.');
  await loops.getByRole('button', { name: 'What is it?' }).click();
  await expect(manager.getByTestId('service')).toContainText('last result: exit-code');
  await expect(manager.getByTestId('service').locator('pre')).toHaveText('TriggeredBy: <watch.timer>');
  await manager.getByTestId('service').getByRole('button', { name: 'Switch off' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Yes' }).click();
  await expect(manager.getByTestId('service').getByRole('status')).toHaveText('done');
  expect(asked).toContainEqual({ do: 'unit', what: 'off', scope: 'user', node: 'attic', unit: 'watch.timer' });
  // The mouse goes to a place in the window, so bring the time line there first: how far the clicks above scroll the page
  // depends on the fonts of the computer. Ref: https://playwright.dev/docs/api/class-mouse
  const timeline = async () => {
    await manager.locator('svg.time').evaluate((e) => e.scrollIntoView({ block: 'center' }));
    return (await manager.locator('svg.time').boundingBox())!;
  };
  let line = await timeline();
  await page.mouse.move(line.x + line.width * 0.5, line.y + 50);
  await page.mouse.down();
  await page.mouse.move(line.x + line.width * 0.9, line.y + 50, { steps: 4 });
  await page.mouse.up();
  await expect.poll(() => { const last = asks.filter((a) => a.ask === 'messages' && a.end).at(-1); return last ? Math.round((Number(last.end) - Number(last.start)) / 60) : 0; }).toBeGreaterThan(20);
  await manager.getByRole('button', { name: 'The whole time again' }).click();
  line = await timeline();
  await page.mouse.click(line.x + line.width * 0.8, line.y + 50);
  await manager.getByRole('button', { name: 'See that moment in 3D' }).click();
  // Who talks to whom: both ends, with what each said, and its program one click away.
  await manager.getByRole('button', { name: 'Connections' }).click();
  await expect(manager.getByTestId('link-line')).toHaveCount(1);
  await expect(manager.locator('tbody tr')).toHaveText(/gone soon home\s*kate attic, port 9000\s*10 Mbit\/s\s*4 kbit\/s\s*2\.5 ms/);
  await manager.locator('tbody .title').click();
  await expect(manager.getByTestId('link-more').locator('pre').last()).toContainText('it <b>broke</b>');
  await manager.getByLabel('Also the Internet').check();
  await expect(manager.getByTestId('link-line')).toHaveCount(2);
  await manager.getByRole('button', { name: '3D', exact: true }).click();
  // Without WebGL the page says so; the moment is asked for either way.
  await expect(manager.locator('.city, .warn').first()).toBeVisible();
  await expect.poll(() => asks.some((a) => a.ask === 'moment')).toBe(true);
  await manager.getByRole('button', { name: 'Back to now' }).click();
  await expect(manager.getByTestId('replay')).toContainText('Now');
  await manager.getByRole('button', { name: 'History and messages' }).click();
  await manager.getByRole('button', { name: 'Record all the time' }).click();
  await expect.poll(() => asked.at(-1)).toEqual({ do: 'record', on: true });
  await tab('Programs and windows').click();
  // Another tab gets a newer key, as after an update: this one takes it over, and goes on when the old one is refused.
  const second = await page.context().newPage();
  await second.goto(LOCAL_URL);
  await second.evaluate(() => localStorage.setItem('xlibre_25_3_control', JSON.stringify({ port: 45678, key: 'k', from: 'another tab' })));
  await second.close();
  await expect(page.getByTestId('desk-status')).toHaveText('Buttons work directly');
  on = false;
  endless.closeAllConnections(); endless.close();
  await expect(page.getByTestId('desk-status')).toHaveText('Buttons copy commands', { timeout: 8000 });
  await expect(page.getByTestId('desk-pins')).toContainText('Calculator'); // pins stay
});

test('local: an outdated copy of the page fetches the new one', async ({ page, request }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  const old = (await (await request.get(LOCAL_URL)).text()).replace(/index-[\w-]+\.js/, 'index-gone.js');
  await page.route(LOCAL_URL, (r) => r.fulfill({ contentType: 'text/html', body: old }));
  await page.goto(LOCAL_URL);
  await expect(page.locator('h1')).toHaveText('XLibre 25.3 Guided Explainer');
  expect(page.url()).toContain('fresh=');
});

test('local: notes written offline reach the backend later', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await page.route('**/api/**', (r) => r.abort());
  await open(page, LOCAL_URL);
  await step(page, 'Record and search');
  const note = `offline ${Date.now()}`;
  await page.getByLabel('Note', { exact: true }).fill(note);
  await page.getByRole('button', { name: 'Save note' }).click();
  await expect(page.locator('.notes li').first()).toContainText('not sent yet');
  await page.unroute('**/api/**');
  await page.reload();
  const row = page.locator('.notes li', { hasText: note });
  await expect(row).toHaveCount(1);
  await expect(row).not.toContainText('not sent yet');
});

test('local: one failed request does not leave the page offline', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await page.route('**/api/health', (r) => r.abort(), { times: 1 });
  await open(page, LOCAL_URL);
  await expect(page.getByTestId('status')).toContainText('not connected');
  await expect(page.getByTestId('status')).toContainText('Backend: connected', { timeout: 15000 });
});

// The browser holds the request while its permission prompt is open. Stand in for a slow answer.
test('GitHub Pages: a slow answer to the permission prompt still connects', async ({ page }) => {
  const reply = (body: object) => ({ json: body, headers: { 'access-control-allow-origin': '*' } });
  await page.route('http://127.0.0.1:8000/**', async (r) => {
    if (r.request().url().endsWith('/api/health')) await new Promise((ok) => { setTimeout(ok, 10000); });
    await r.fulfill(reply(r.request().url().includes('/api/checkpoints') ? { items: [] } : {}));
  });
  await open(page, PAGES_URL);
  await expect(page.getByTestId('status')).toContainText('choose Allow');
  await expect(page.getByTestId('status')).toContainText('Backend: connected', { timeout: 15000 });
});

test('GitHub Pages: when blocked, says why and offers the other address', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('xlibre_25_3_local_page', '"http://127.0.0.1:8081/"'));
  await page.route('http://127.0.0.1:8000/**', (r) => r.abort());
  await open(page, PAGES_URL);
  await step(page, 'Backend');
  await expect(page.getByTestId('blocked')).toContainText('uBlock');
  await expect(page.getByRole('link', { name: 'http://127.0.0.1:8081/' })).toBeVisible();
  const site = new URL(PAGES_URL); // the command that installs your own copy names the repository of this site
  await expect(page.getByText(`${site.hostname.split('.')[0]}${site.pathname}main/install.sh`)).toBeVisible();
});

test('GitHub Pages: connects to the real backend once allowed', async ({ page, context }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await context.grantPermissions(['local-network-access'], { origin: new URL(PAGES_URL).origin });
  await open(page, PAGES_URL);
  await expect(page.getByTestId('status')).toContainText('Backend: connected');
});

test('GitHub Pages: shows your own copy inside itself, with working buttons', async ({ page, context }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await context.grantPermissions(['local-network-access'], { origin: new URL(PAGES_URL).origin });
  const from: string[] = [];
  await page.route('http://127.0.0.1:45678/**', async (r) => {
    const headers = { 'access-control-allow-origin': '*', 'access-control-allow-headers': 'authorization, content-type' };
    const { pathname } = new URL(r.request().url());
    from.push((await r.request().allHeaders()).origin);
    if (r.request().method() === 'OPTIONS') { await r.fulfill({ status: 204, headers }); return; }
    await r.fulfill({ headers, json: pathname === '/key' ? { key: 'k' } : pathname === '/menus' ? { programs: [], settings: [] } : { now: 'a', menus: 'm', screens: [], jobs: [], nodes: [{ name: 'attic', address: '192.0.2.2', state: 'off', why: 'no answer' }] } });
  });
  await open(page, PAGES_URL);
  await page.getByRole('button', { name: 'Show my own copy here' }).waitFor();
  await page.goto('about:blank');
  await page.goto(`${PAGES_URL}#own=${new URL(LOCAL_URL).port}&control=45678.once`);
  const own = page.frameLocator('iframe[title="Your own copy"]');
  await expect(own.getByTestId('desk-status')).toHaveText('Buttons work directly');
  expect(page.url()).not.toContain('once');
  expect([...new Set(from)]).toEqual([new URL(LOCAL_URL).origin]); // the helper hears your own copy, never the public site
  await own.getByTestId('desk-nodes').getByRole('button', { name: /^attic/ }).click();
  await own.getByRole('button', { name: 'Remove' }).click();
  await own.getByRole('button', { name: 'No', exact: true }).click(); // a question can be asked there too
  await page.getByRole('button', { name: 'Back to the public copy' }).click();
  await expect(page.getByTestId('own-offer')).toBeVisible();
});

test('GitHub Pages: tour works without a backend', async ({ page }) => {
  const errors = await open(page, PAGES_URL);
  await tour(page);
  expect(errors).toEqual([]);
});

test('local: a film with half the size is drawn sharper than a canvas draws it', async ({ page }) => {
  test.skip(!LOCAL_URL, 'LOCAL_URL is not set');
  await page.goto(LOCAL_URL); // a browser unpacks films only for pages that came through https or from this computer
  await page.addScriptTag({ type: 'module', content: `${readFileSync('src/sharp.js', 'utf8')}\nwindow.sharper = sharper;` });
  const said = await page.evaluate(async () => {
    while (!(window as any).sharper) await new Promise((ok) => { setTimeout(ok, 20); });
    const [w, h] = [320, 192];
    const make = (wide: number, high: number) => { const c = new OffscreenCanvas(wide, high); return [c, c.getContext('2d', { alpha: false, willReadFrequently: true })!] as const; };
    // Waves that become finer from left to right, with a colour for each third, so that a picture upside down or with other colours would be seen.
    const [whole, on] = make(w, h);
    const dots = on.createImageData(w, h);
    for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) for (let c = 0; c < 4; c += 1) dots.data[(y * w + x) * 4 + c] = c === 3 ? 255 : 128 + (c === Math.floor((y * 3) / h) ? 40 : 0) + 60 * Math.sin((x * x) / 400 + y / 9);
    on.putImageData(dots, 0, 0);
    const [half, small] = make(w / 2, h / 2);
    small.drawImage(whole, 0, 0, w / 2, h / 2);
    const film = new VideoFrame(half, { timestamp: 0 });
    const large = (window as any).sharper(false)?.(film, w, h);
    if (!large) return 'this browser has no WebGL 2';
    const values = (picture: CanvasImageSource, fw: number, fh: number) => { const [, to] = make(w, h); to.drawImage(picture, 0, 0, fw, fh, 0, 0, w, h); return to.getImageData(0, 0, w, h).data; };
    const far = (data: Uint8ClampedArray) => { let sum = 0; for (let i = 0; i < data.length; i += 1) sum += (data[i] - dots.data[i]) ** 2; return sum / data.length; };
    return { canvas: far(values(film, w / 2, h / 2)), sharp: far(values(large, w, h)) };
  });
  test.skip(typeof said === 'string', String(said));
  console.log(`      mean square error: canvas ${(said as any).canvas.toFixed(1)}, sharp.js ${(said as any).sharp.toFixed(1)}`);
  expect((said as any).sharp).toBeLessThan((said as any).canvas * 0.7);
});
