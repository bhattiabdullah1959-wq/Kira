import { defineConfig } from '@playwright/test';

/**
 * The live-layer suite. Deliberately not part of playwright.config.ts: that one
 * starts `vite dev` with no bridge, which is the mock-mode suite. Here the dev
 * stack must already be running, because a bridge token has to come from the
 * environment (the dev proxy injects it into /config.json).
 *
 *   KIRA_LAYERS_URL=http://127.0.0.1:3000 KIRA_DEV_BRIDGE_TOKEN=... \
 *     npx playwright test -c playwright.layers.config.ts
 */
export default defineConfig({
  testDir: './e2e',
  testMatch: '**/layers.spec.ts',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  reporter: [['list']],
  use: {
    baseURL: process.env.KIRA_LAYERS_URL || 'http://127.0.0.1:3000',
    trace: 'off',
    video: 'off',
    screenshot: 'off',
  },
  projects: [{ name: 'layers-desktop', use: { viewport: { width: 1440, height: 900 } } }],
});
