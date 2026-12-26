import { test, expect, Page } from '@playwright/test';

const LOCAL_URL = process.env.LOCAL_URL || '';
const PAGES_URL = process.env.PAGES_URL || 'https://swipswaps.github.io/xlibre-25-3-explainer/';

const NAMESPACE_CASES = [
  'Xnamespace: root -> non-root allowed',
  'Xnamespace: cross non-root blocked',
  'Xnamespace: superpower non-root -> other allowed',
];

async function runSelfCheck(page: Page) {
  await expect(page.locator('h1')).toContainText('XLibre 25.3 Guided Explainer', { timeout: 10000 });
  await page.waitForFunction(() => {
    const header = document.querySelector('header p');
    return header && !/probing/.test(header.textContent || '');
  }, { timeout: 15000 });

  const runBtn = page.getByRole('button', { name: /Run self-check/ });
  await expect(runBtn).toBeVisible();
  await runBtn.click();
  await expect(runBtn).toBeEnabled({ timeout: 60000 });
}

test.describe('local Docker frontend', () => {
  test.skip(!LOCAL_URL, 'no local frontend reachable');

  test('self-check shows all three Xnamespace cases PASS and backend OK', async ({ page }) => {
    await page.goto(LOCAL_URL, { waitUntil: 'networkidle' });
    await runSelfCheck(page);

    for (const name of NAMESPACE_CASES) {
      const row = page.locator('li', { hasText: name }).first();
      await expect(row, `missing row: ${name}`).toBeVisible();
      await expect(row, `row should be OK: ${name}`).toContainText('OK');
    }

    const healthRow = page.locator('li', { hasText: 'Backend /api/health' }).first();
    await expect(healthRow).toContainText('OK');

    const roundTripRow = page.locator('li', { hasText: 'Backend POST then GET round-trip' }).first();
    await expect(roundTripRow).toContainText('OK');
  });

  test('interactive Xnamespace lab reflects evaluateNsAccess', async ({ page }) => {
    await page.goto(LOCAL_URL, { waitUntil: 'networkidle' });
    await page.getByRole('button', { name: /3\. Xnamespace lab/ }).click();

    // Default: browser-a (ns-work) -> term-b (ns-ssh), both non-superpower -> blocked
    await expect(page.getByText(/Access blocked:/)).toBeVisible({ timeout: 5000 });

    // Source select = first select that has option[value="browser-a"]
    const sourceSelect = page.locator('select').filter({ has: page.locator('option[value="browser-a"]') }).first();

    await sourceSelect.selectOption('xfce-panel');
    await expect(page.getByText(/Access allowed:/)).toBeVisible({ timeout: 5000 });

    await sourceSelect.selectOption('browser-a');
    await expect(page.getByText(/Access blocked:/)).toBeVisible({ timeout: 5000 });

    // browser-a card = div whose direct child strong has text browser-a
    const browserCard = page.locator('div:has(> strong:text-is("browser-a"))').first();
    await browserCard.locator('input[type="checkbox"]').first().check();
    await expect(page.getByText(/Access allowed:/)).toBeVisible({ timeout: 5000 });
  });
});

test.describe('GitHub Pages deployment', () => {
  test('self-check shows Xnamespace cases PASS (backend optional)', async ({ page }) => {
    await page.goto(PAGES_URL, { waitUntil: 'networkidle' });
    await runSelfCheck(page);

    for (const name of NAMESPACE_CASES) {
      const row = page.locator('li', { hasText: name }).first();
      await expect(row, `missing row: ${name}`).toBeVisible();
      await expect(row, `row should be OK: ${name}`).toContainText('OK');
    }

    // Backend from HTTPS Pages may show offline-localStorage (mixed content); not asserted.
    const healthRow = page.locator('li', { hasText: 'Backend /api/health' }).first();
    const text = (await healthRow.textContent()) || '';
    console.log('[INFO] Pages backend health row:', text.trim().slice(0, 200));
  });
});
