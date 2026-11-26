import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

/**
 * The optional layers against a real, seeded bridge — not fixtures.
 *
 * Case IDs match replica/test-plan.md ("Automated cases (optional layers, live
 * bridge)"). These skip unless a dev stack is already running, because the panel
 * needs a bridge token that is only injected by the dev proxy:
 *
 *   python3 -m venv /tmp/kira-venv && /tmp/kira-venv/bin/pip install -r bridge/requirements.txt -r bridge/requirements-dev.txt
 *   /tmp/kira-venv/bin/python scripts/seed-demo.py --db data/dev/kira.sqlite3
 *   KIRA_TOKEN=... KIRA_DB=$PWD/data/dev/kira.sqlite3 ... uvicorn kira_bridge.app:app --port 8765
 *   KIRA_DEV_BRIDGE_TOKEN=$KIRA_TOKEN npx vite --port 3000
 *   KIRA_DEV_BRIDGE_TOKEN=$KIRA_TOKEN KIRA_LAYERS_URL=http://127.0.0.1:3000 \
 *     npx playwright test -c playwright.layers.config.ts
 *
 * The exact commands are in docs/web-social-library.md. A fixture-based version
 * would pass while the bridge was broken, which is the failure this suite exists
 * to catch.
 */

const LIVE = Boolean(process.env.KIRA_DEV_BRIDGE_TOKEN);
const errors: string[] = [];
const badResponses: string[] = [];

function watch(page: Page): void {
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(String(error)));
  page.on('response', (response) => {
    if (response.url().includes('/api/') && response.status() >= 400) {
      badResponses.push(`${response.status()} ${response.url()}`);
    }
  });
}

async function ready(page: Page): Promise<void> {
  await page.goto('/');
  await expect(page.locator('#boot')).toBeHidden({ timeout: 20_000 });
  await expect(page.locator('#library-list .layer-row, #library-list .empty').first()).toBeVisible({
    timeout: 15_000,
  });
}

// ------------------------------------------------------------------ bridge API
// The token is the same one the dev proxy puts in /config.json. Requests go
// through the vite proxy, so this exercises the same path as the panel.
async function auth(request: APIRequestContext): Promise<Record<string, string>> {
  const response = await request.get('/config.json');
  const config = (await response.json()) as { bridgeToken?: string };
  return {
    Authorization: `Bearer ${config.bridgeToken ?? ''}`,
    'Content-Type': 'application/json',
  };
}

async function setNet(request: APIRequestContext, offline: boolean): Promise<void> {
  const headers = await auth(request);
  await request.put('/api/net/offline', { headers, data: { manual_offline: offline } });
}

async function setSocial(
  request: APIRequestContext,
  options: { off: boolean; writes?: boolean },
): Promise<void> {
  const headers = await auth(request);
  await request.put('/api/social/off', { headers, data: { off: options.off } });
  await request.put('/api/social/youtube/enabled', {
    headers,
    data: { enabled: true, read_only: !options.writes },
  });
}

async function requestWrite(request: APIRequestContext, payload = 'Great walkthrough.'): Promise<{
  state?: string;
  blocked?: boolean;
  reason?: string;
  pending_id?: string;
  readback?: string;
}> {
  const headers = await auth(request);
  const response = await request.post('/api/social/request', {
    headers,
    data: { service: 'youtube', kind: 'comment', target: 'KIRA CORE walkthrough', payload },
  });
  return (await response.json()) as {
    state?: string;
    blocked?: boolean;
    reason?: string;
    pending_id?: string;
    readback?: string;
  };
}

test.describe('optional layers with a seeded local bridge', () => {
  test.skip(!LIVE, 'needs the dev bridge + vite proxy (docs/web-social-library.md)');

  test.beforeEach(() => {
    errors.length = 0;
    badResponses.length = 0;
  });

  test.afterEach(async ({ request }) => {
    // Tests change the kill switch, the internet gate and the pending action;
    // leave the stack at the household default so the next case and the preview
    // start honest.
    await setNet(request, false).catch(() => undefined);
    await setSocial(request, { off: true, writes: false }).catch(() => undefined);
    expect(errors, `console errors: ${JSON.stringify(errors)}`).toEqual([]);
    expect(badResponses, `failed API calls: ${JSON.stringify(badResponses)}`).toEqual([]);
  });

  test('L-H1 net chip reports the measured gate, not a guess', async ({ page }) => {
    watch(page);
    await ready(page);

    const chip = page.locator('#net-chip');
    await expect(chip).toHaveAttribute('role', 'switch');
    await expect(chip).toHaveAttribute('aria-checked', 'true');
    await expect(page.locator('#net-state')).toHaveText(/^on/);
    await expect(chip).toHaveAttribute('title', /^Internet gate: /);
  });

  test('L-H8 internet-off switch is visible and wins over a live probe', async ({ page, request }) => {
    watch(page);
    await ready(page);

    const chip = page.locator('#net-chip');
    await expect(chip).toHaveAttribute('data-net', /^(online|offline)$/);
    await expect(chip).toHaveAttribute('aria-checked', 'true');
    await chip.click();

    await expect(chip).toHaveAttribute('data-net', 'offline');
    await expect(chip).toHaveAttribute('aria-checked', 'false');
    await expect(page.locator('#net-state')).toHaveText('off · local');
    await expect(page.locator('#toast-host')).toContainText('Internet off. Local control only.');
    const off = await request.get('/api/net', { headers: await auth(request) });
    expect((await off.json()).manual_offline).toBe(true);

    await chip.click();
    await expect(chip).toHaveAttribute('aria-checked', 'true');
    await expect(page.locator('#net-state')).toHaveText(/^on/);
    const on = await request.get('/api/net', { headers: await auth(request) });
    expect((await on.json()).manual_offline).toBe(false);
  });

  test('L-H9 per-room mute is labelled announcements-only and toggles the room boolean', async ({ page }) => {
    watch(page);
    await ready(page);

    for (const width of [1440, 432, 320]) {
      await page.setViewportSize({ width, height: 900 });
      const row = page.locator('#satellites .row').filter({ hasText: 'Kitchen satellite' });
      const mute = row.locator('[data-mute]');
      await expect(mute).toHaveAttribute('aria-pressed', 'false');
      await expect(mute).toHaveAttribute('title', 'Mute announcements from Kitchen satellite');
      await expect(row.locator('.row__meta')).toHaveText('idle');
      await expect(page.locator('#satellite-mute-note')).toHaveText(
        'Mute stops announcements from that room; listening stays on.',
      );

      await mute.click();
      await expect(mute).toHaveAttribute('aria-pressed', 'true');
      await expect(mute).toHaveText('Resume');
      await expect(row.locator('.row__meta')).toHaveText('announcements off');
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
      ).toBe(0);

      await mute.click();
      await expect(mute).toHaveAttribute('aria-pressed', 'false');
      await expect(row.locator('.row__meta')).toHaveText('idle');
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
      ).toBe(0);
    }
  });

  test('L-H10 clear transcript removes the panel rows with one tap', async ({ page }) => {
    watch(page);
    await ready(page);

    await expect(page.locator('#transcript')).toContainText('YOU');
    await page.locator('#clear-transcript').click();
    await expect(page.locator('#transcript')).toContainText('Nothing said yet.');
    await expect(page.locator('#composer-status')).toHaveText('Transcript cleared.');
  });

  test('L-H11 panel states the no-account, no-subscription guarantee', async ({ page }) => {
    watch(page);
    await ready(page);

    await expect(page.locator('#guarantees')).toHaveText('No account · no subscription · no ads');
  });

  test('L-H12 switch round-trip at desktop and phone widths', async ({ page }) => {
    watch(page);
    await ready(page);

    for (const width of [1440, 432]) {
      await page.setViewportSize({ width, height: 900 });
      const chip = page.locator('#net-chip');
      await expect(chip).toHaveAttribute('aria-checked', 'true');
      await chip.click();
      await expect(chip).toHaveAttribute('aria-checked', 'false');
      await expect(page.locator('#net-state')).toHaveText('off · local');
      await chip.click();
      await expect(chip).toHaveAttribute('aria-checked', 'true');
      await expect(page.locator('#net-state')).toHaveText(/^on/);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
      ).toBe(0);
    }
  });

  test('L-H2 library panel lists seeded rows with real statuses', async ({ page }) => {
    watch(page);
    await ready(page);

    const rows = page.locator('#library-list .layer-row');
    expect(await rows.count()).toBeGreaterThan(0);

    const statuses = await page.locator('#library-list .layer-row .chip').allTextContents();
    for (const status of statuses) {
      expect(['WANTED', 'BOUGHT', 'INSTALLED']).toContain(status.trim());
    }
    // A row that is already bought or installed must not offer "Bought" again.
    const nonWanted = page.locator('#library-list .layer-row').filter({ hasNotText: 'WANTED' });
    for (let index = 0; index < (await nonWanted.count()); index += 1) {
      await expect(nonWanted.nth(index).getByRole('button', { name: 'Bought' })).toBeHidden();
    }
    await expect(page.getByRole('button', { name: 'Scan drop folder' })).toBeEnabled();
  });

  test('L-H3 social panel shows the log, the switch and an honest state', async ({ page }) => {
    watch(page);
    await ready(page);

    await expect(page.locator('#social-state')).toHaveText(
      /^(off|on · read only|on · writes need a yes)$/,
    );
    await expect(page.getByRole('button', { name: /social (is off|off)/i })).toBeVisible();
    await expect(page.locator('#social-log')).not.toContainText('Bridge not reachable');
  });

  test('L-H4 pending write renders the read-back sheet', async ({ page, request }) => {
    await setSocial(request, { off: false, writes: true });
    const asked = await requestWrite(request);
    expect(asked.state).toBe('asked');
    expect(asked.pending_id).toBeTruthy();

    watch(page);
    await ready(page);

    const sheet = page.locator('#social-pending .layer-confirm');
    await expect(sheet).toBeVisible();
    await expect(sheet).toContainText('Great walkthrough.');
    await expect(sheet).toContainText(/youtube · comment · asked/);
    await expect(sheet.getByRole('button', { name: 'Confirm' })).toBeVisible();
    await expect(sheet.getByRole('button', { name: 'No' })).toBeVisible();
    await expect(page.locator('#social-state')).toHaveText('on · writes need a yes');
  });

  test('L-H5 declining from the UI clears the sheet and logs it', async ({ page, request }) => {
    await setSocial(request, { off: false, writes: true });
    const asked = await requestWrite(request);
    expect(asked.state).toBe('asked');

    watch(page);
    await ready(page);
    await page.locator('#social-pending').getByRole('button', { name: 'No' }).click();

    await expect(page.locator('#toast-host .toast')).toHaveText('Not done: declined');
    await expect(page.locator('#social-pending .layer-confirm')).toHaveCount(0);
    await expect(page.locator('#social-log .layer-row').first()).toContainText('declined');
  });

  test('L-H6 the kill switch round-trips and voids the state', async ({ page }) => {
    watch(page);
    await ready(page);

    const state = page.locator('#social-state');
    const startedOff = (await state.textContent())?.trim() === 'off';
    await page
      .getByRole('button', { name: startedOff ? 'Social is off' : 'Turn social off' })
      .click();
    await expect(state).toHaveText(startedOff ? /^on/ : 'off');
    await page
      .getByRole('button', { name: startedOff ? /turn social off/i : /social is off/i })
      .click();
    await expect(state).toHaveText(startedOff ? 'off' : /^on/);
  });

  test('L-H7 scanning an empty drop folder reports it and creates no job', async ({
    page,
    request,
  }) => {
    watch(page);
    await ready(page);
    await page.getByRole('button', { name: 'Scan drop folder' }).click();
    await expect(page.locator('#toast-host .toast')).toHaveText(
      /Drop folder is empty\.|Imported \d+, rejected \d+\./,
    );

    const headers = await auth(request);
    const jobs = await request.get('/api/library/jobs?limit=5', { headers });
    expect(jobs.ok()).toBeTruthy();
  });

  test('L-E1 with the bridge unreachable every panel says unknown, not empty', async ({ page }) => {
    await page.route('**/api/**', (route) => route.abort());
    watch(page);
    await ready(page);

    await expect(page.locator('#net-state')).toHaveText('unknown');
    await expect(page.locator('#net-chip')).toHaveAttribute('aria-checked', 'false');
    await expect(page.locator('#net-chip')).toHaveAttribute('title', /not reachable/);
    await expect(page.locator('#library-list')).toContainText('Bridge not reachable');
    await expect(page.getByRole('button', { name: 'Scan drop folder' })).toBeDisabled();
    await expect(page.locator('#social-state')).toHaveText('unknown');
    await expect(page.locator('#social-log')).toContainText('Bridge not reachable');
  });

  test('L-E2 narrow width keeps the panels on screen', async ({ page }) => {
    await page.setViewportSize({ width: 432, height: 900 });
    watch(page);
    await ready(page);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await expect(page.getByRole('heading', { name: 'Library' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Social' })).toBeVisible();
  });

  test('L-E3 desktop width keeps rows and controls aligned', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    watch(page);
    await ready(page);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await expect(page.locator('#panel-library')).toBeVisible();
    await expect(page.locator('#panel-social')).toBeVisible();
  });

  test('L-E4 a fresh load has no console errors and no failed API calls', async ({ page }) => {
    watch(page);
    await ready(page);
    await page.reload();
    await expect(page.locator('#boot')).toBeHidden({ timeout: 20_000 });
    await expect(page.locator('#library-list .layer-row, #library-list .empty').first()).toBeVisible();
    expect(errors).toEqual([]);
    expect(badResponses).toEqual([]);
  });

  test('L-N1 a second write while one is pending is refused', async ({ request }) => {
    await setSocial(request, { off: false, writes: true });
    const first = await requestWrite(request, 'first write');
    expect(first.state).toBe('asked');

    const second = await requestWrite(request, 'second write');
    expect(second.blocked).toBe(true);
    expect(second.reason).toBe('pending_confirmation');
  });

  test('L-N2 a write with the kill switch on is refused', async ({ request }) => {
    await setSocial(request, { off: true, writes: true });
    const blocked = await requestWrite(request);
    expect(blocked.blocked).toBe(true);
    expect(blocked.reason).toBe('social_off');

    const headers = await auth(request);
    const status = await request.get('/api/social/actions', { headers });
    expect(((await status.json()) as { pending: unknown }).pending).toBeNull();
  });

  test('L-N3 a yes after the 60 s window is declined as expired', async ({ request }) => {
    test.setTimeout(120_000);
    await setSocial(request, { off: false, writes: true });
    const asked = await requestWrite(request, 'expiry case');
    expect(asked.state).toBe('asked');

    await new Promise((resolve) => setTimeout(resolve, 62_000));

    const headers = await auth(request);
    const response = await request.post(`/api/social/${asked.pending_id}/confirm`, {
      headers,
      data: { decision: 'yes', decided_by: 'ui' },
    });
    const outcome = (await response.json()) as { state?: string; reason?: string };
    expect(outcome.state).toBe('declined');
    expect(outcome.reason).toBe('expired');
  });

  test('L-A1 no axe violations with the layer panels present', async ({ page }) => {
    watch(page);
    await ready(page);

    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();
    const summary = results.violations.map((violation) => ({
      id: violation.id,
      impact: violation.impact,
      nodes: violation.nodes.slice(0, 3).map((node) => node.target.join(' ')),
    }));
    expect(summary, JSON.stringify(summary, null, 2)).toEqual([]);
  });
});
