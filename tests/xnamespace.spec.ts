import { test, expect, Page } from '@playwright/test';

const LOCAL_URL = process.env.LOCAL_URL || '';
const PAGES_URL = process.env.PAGES_URL || 'https://swipswaps.github.io/xlibre-25-3-explainer/';

const NAMESPACE_CASES = [
  'Xnamespace: root -> non-root allowed',
  'Xnamespace: cross non-root blocked',
  'Xnamespace: superpower non-root -> other allowed',
];

async function waitForApp(page: Page) {
  // 1. React root mounted.
  await page.waitForSelector('#root', { state: 'attached', timeout: 30000 });
  // 2. Root actually has children (React rendered, not just the mount node).
  await page.waitForFunction(
    () => {
      const root = document.querySelector('#root');
      return Boolean(root && root.childElementCount > 0);
    },
    { timeout: 30000 }
  );
  // 3. Loading state gone (header stops saying "probing").
  await page.waitForFunction(
    () => {
      const header = document.querySelector('header p');
      return Boolean(header && !/probing/i.test(header.textContent || ''));
    },
    { timeout: 30000 }
  );
  // 4. Heading present.
  await expect(page.locator('h1')).toContainText('XLibre 25.3 Guided Explainer', { timeout: 30000 });
}

async function runSelfCheck(page: Page) {
  await waitForApp(page);
  const runBtn = page.getByRole('button', { name: /Run self-check/ });
  await expect(runBtn).toBeVisible();
  await runBtn.click();
  await expect(runBtn).toBeEnabled({ timeout: 90000 });
}

test.describe('local Docker frontend', () => {
  test.skip(!LOCAL_URL, 'no local frontend reachable');

  test('self-check shows all three Xnamespace cases PASS and backend OK', async ({ page }) => {
    await page.goto(LOCAL_URL, { waitUntil: 'domcontentloaded' });
    await runSelfCheck(page);

    for (const name of NAMESPACE_CASES) {
      const row = page.locator('li', { hasText: name }).first();
      await expect(row, `missing row: ${name}`).toBeVisible();
      await expect(row, `row should be OK: ${name}`).toContainText('OK');
    }
    await expect(page.locator('li', { hasText: 'Backend /api/health' }).first()).toContainText('OK');
    await expect(page.locator('li', { hasText: 'Backend POST then GET round-trip' }).first()).toContainText('OK');
  });

  test('interactive Xnamespace lab reflects evaluateNsAccess', async ({ page }) => {
    await page.goto(LOCAL_URL, { waitUntil: 'domcontentloaded' });
    await waitForApp(page);
    await page.getByRole('button', { name: /3\. Xnamespace lab/ }).click();

    await expect(page.getByText(/Access blocked:/)).toBeVisible({ timeout: 5000 });

    const sourceSelect = page.locator('select').filter({ has: page.locator('option[value="browser-a"]') }).first();
    await sourceSelect.selectOption('xfce-panel');
    await expect(page.getByText(/Access allowed:/)).toBeVisible({ timeout: 5000 });

    await sourceSelect.selectOption('browser-a');
    await expect(page.getByText(/Access blocked:/)).toBeVisible({ timeout: 5000 });

    const browserCard = page.locator('div:has(> strong:text-is("browser-a"))').first();
    await browserCard.locator('input[type="checkbox"]').first().check();
    await expect(page.getByText(/Access allowed:/)).toBeVisible({ timeout: 5000 });
  });
});

test.describe('GitHub Pages deployment', () => {
  test('self-check shows Xnamespace cases PASS (backend optional)', async ({ page }) => {
    await page.goto(PAGES_URL, { waitUntil: 'domcontentloaded' });
    await runSelfCheck(page);

    for (const name of NAMESPACE_CASES) {
      const row = page.locator('li', { hasText: name }).first();
      await expect(row, `missing row: ${name}`).toBeVisible();
      await expect(row, `row should be OK: ${name}`).toContainText('OK');
    }
  });
});
