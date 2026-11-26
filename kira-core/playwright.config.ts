import { defineConfig } from '@playwright/test';

/**
 * Headless checks for the panel. Runs against `vite dev` with no config.json,
 * which puts the dashboard in mock mode: no Home Assistant, no bridge, no GPU
 * services required. That is the only way to test the panel in CI, and it is why
 * the mock backend exists.
 *
 * Screenshots are written to ../replica/clone-screens/ for the diff stage.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 45_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:4173',
    trace: 'off',
    video: 'off',
    screenshot: 'off',
  },
  webServer: {
    command: 'npm run dev -- --port 4173 --strictPort',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: true,
    timeout: 90_000,
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 } } },
  ],
});
