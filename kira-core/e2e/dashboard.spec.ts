import AxeBuilder from '@axe-core/playwright';
import { expect, test, type ConsoleMessage, type Page } from '@playwright/test';

/**
 * The panel's flows, headless, against the mock backend.
 *
 * What this covers: boot, every panel renders with data, toggles call a service,
 * a typed command round-trips, the low-power switch works, keyboard focus, and
 * an axe scan (which includes colour contrast).
 *
 * What it cannot cover: real HA, the bridge, the orb's GPU behaviour, camera
 * frames, and the voice loop. Those are hardware/integration checks listed in
 * replica/test-plan.md.
 */

const consoleErrors: { page: string; text: string }[] = [];

function watch(page: Page): void {
  page.on('console', (message: ConsoleMessage) => {
    if (message.type() === 'error') consoleErrors.push({ page: page.url(), text: message.text() });
  });
  page.on('pageerror', (error) => consoleErrors.push({ page: page.url(), text: String(error) }));
}

async function ready(page: Page): Promise<void> {
  await page.goto('/');
  // The boot overlay is dismissed after the sequence; wait for it to go.
  await expect(page.locator('#boot')).toBeHidden({ timeout: 20_000 });
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/KIRA CORE/i);
}

test.afterEach(() => {
  const unexpected = consoleErrors.filter(
    // The mock backend logs nothing at error level; anything here is ours.
    (entry) => !entry.text.includes('favicon'),
  );
  consoleErrors.length = 0;
  expect(unexpected, `console errors: ${JSON.stringify(unexpected, null, 2)}`).toEqual([]);
});

test('boots and shows live panels', async ({ page }, testInfo) => {
  watch(page);
  await ready(page);

  await expect(page.getByRole('heading', { name: 'Core' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Transcript' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'House' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Cameras' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'System' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Satellites' })).toBeVisible();

  await expect(page.locator('#orb-state-value')).toHaveText('idle');
  await expect(page.locator('.line').first()).toBeVisible();
  await expect(page.locator('#devices .row').first()).toBeVisible();
  await expect(page.locator('#services .row')).toHaveCount(8);

  // Mock mode must be stated, not disguised as live data.
  await expect(page.locator('#bridge-state')).toHaveText(/mock data|link ok/);

  await page.screenshot({
    path: `../replica/clone-screens/C02-${testInfo.project.name}.png`,
    fullPage: true,
  });
});

test('toggles a light and a scene through the service layer', async ({ page }) => {
  watch(page);
  await ready(page);

  const toggle = page.locator('#devices button.toggle').first();
  const before = await toggle.getAttribute('aria-pressed');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', before === 'true' ? 'false' : 'true');

  const scene = page.locator('#scenes button').first();
  await expect(scene).toBeEnabled();
  await scene.click();
  await expect(page.locator('#composer-status')).not.toHaveText(/did not accept/);
});

test('room tabs switch the device list', async ({ page }) => {
  watch(page);
  await ready(page);

  const kitchen = page.getByRole('tab', { name: 'Kitchen' });
  await kitchen.click();
  await expect(kitchen).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#devices .row')).not.toHaveCount(0);
});

test('a typed command round-trips and updates the transcript', async ({ page }) => {
  watch(page);
  await ready(page);

  const input = page.getByLabel('Ask KIRA');
  await input.fill('turn off the kitchen lights');
  await input.press('Enter');

  await expect(page.locator('.line--kira').last()).toContainText(/lights off/i);
  await expect(page.getByText(/KIRA answered in \d+ ms via/)).toBeVisible();
  await expect(page.locator('#orb-state-value')).not.toHaveText('idle');
});

test('low power mode is a real switch, not decoration', async ({ page }) => {
  watch(page);
  await ready(page);

  const power = page.getByRole('button', { name: /low power/i }).first();
  await power.click();
  await expect(page.locator('html')).toHaveAttribute('data-power', 'low');
  await power.click();
  await expect(page.locator('html')).toHaveAttribute('data-power', 'high');
});

test('keyboard only: focus the composer and send with Enter', async ({ page }) => {
  watch(page);
  await ready(page);

  await page.locator('body').click({ position: { x: 5, y: 5 } });
  await page.keyboard.press('/');
  await expect(page.getByLabel('Ask KIRA')).toBeFocused();
  await page.keyboard.type('what is on the shopping list');
  await page.keyboard.press('Enter');
  await expect(page.locator('.line--kira').last()).toBeVisible();
});

test('camera alert opens a dismissible dialog', async ({ page }, testInfo) => {
  watch(page);
  await ready(page);

  await expect(page.locator('#alert')).toBeHidden();
  await page.evaluate(() => {
    window.dispatchEvent(
      new CustomEvent('kira:alert', {
        detail: {
          event: {
            id: 'e2e-alert',
            camera: 'front_door',
            description: 'A person in a dark jacket carrying a cardboard box.',
            created_at: new Date().toISOString(),
          },
          spoken: 'Someone at the front door.',
        },
      }),
    );
  });

  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.locator('#alert-title')).toContainText(/front door/i);
  await expect(page.locator('#alert-text')).toContainText(/dark jacket/i);
  await expect(page.locator('#orb-state-value')).toHaveText('alert');

  await page.screenshot({
    path: `../replica/clone-screens/C05-alert-${testInfo.project.name}.png`,
    fullPage: false,
  });

  await page.keyboard.press('Escape');
  await expect(page.locator('#alert')).toBeHidden();
});

test('no axe violations on the dashboard', async ({ page }) => {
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
