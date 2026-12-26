import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './tests',
  timeout: 90000,
  expect: { timeout: 20000 },
  fullyParallel: false,
  reporter: [['list']],
  use: { headless: true, ignoreHTTPSErrors: true, viewport: { width: 1280, height: 900 } },
});
