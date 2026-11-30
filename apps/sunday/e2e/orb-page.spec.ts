import { expect, test, type Page } from '@playwright/test';

// Kaira's own page (the large orb) and the small orb docked in the navigation: the orb shows only real status, travels
// between page and dock (shrink on leaving, grow on returning), never animates under reduced motion, never starts the
// microphone, and the page fits a 375 px phone.

const PASSWORD = process.env.E2E_PASSWORD || '';

async function login(page: Page) {
  // count microphone requests: the orb page must never make one
  await page.addInitScript(() => {
    const w = window as unknown as { __micCalls: number };
    w.__micCalls = 0;
    const md = navigator.mediaDevices;
    if (md?.getUserMedia) { const real = md.getUserMedia.bind(md); md.getUserMedia = (c) => { w.__micCalls++; return real(c); }; }
  });
  await page.goto('/login');
  await page.getByLabel('Email').fill('ravi.kirana@demo.sunday.app');
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
  await page.getByRole('link', { name: /Kirana/ }).first().click();
  await expect(page).toHaveURL(/\/b\/kirana\/kaira$/);
}

const heroOrb = (page: Page) => page.locator('[data-orb-hero] [data-orb-state]:visible');
const dockBox = (page: Page) => page.locator('[data-orb-dock-box]');
/** transform-animations currently running on the element (Web Animations API) */
const running = (page: Page, sel: string) => page.evaluate((s) => {
  const el = document.querySelector(s);
  return el ? el.getAnimations().filter((a) => a.playState === 'running').length : -1;
}, sel);

test('the business home is the orb page; its status matches the real pending decisions', async ({ page }) => {
  await login(page);
  const box = await heroOrb(page).boundingBox();
  expect(box!.width).toBeGreaterThanOrEqual(300); // large on desktop
  const pending: number = (await (await page.request.get('/api/sunday/b/kirana/summary')).json()).pending_decisions ?? 0;
  await expect(heroOrb(page)).toHaveAttribute('data-orb-state', pending > 0 ? 'confirmation' : 'idle');
  if (pending > 0) await expect(page.getByRole('link', { name: new RegExp(`${pending} decisions? waiting`) })).toBeVisible();
  // no live orb in the dock while the large one is on screen, and the microphone is never requested here
  await expect(dockBox(page).locator('[data-orb-state]')).toHaveCount(0);
  await page.waitForTimeout(500);
  expect(await page.evaluate(() => (window as unknown as { __micCalls: number }).__micCalls)).toBe(0);
});

test('leaving the page shrinks the orb into the dock; the dock grows it back', async ({ page }) => {
  await login(page);
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Dashboard' }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(dockBox(page).locator('[data-orb-state]')).toHaveCount(1); // the small live orb is docked
  expect(await running(page, '[data-orb-dock-box]')).toBeGreaterThan(0);  // ...and arrived by animation
  await expect.poll(() => running(page, '[data-orb-dock-box]'), { timeout: 3000 }).toBe(0); // and settles
  const dock = await dockBox(page).boundingBox();
  expect(dock!.width).toBeLessThanOrEqual(40);

  await page.getByTestId('orb-dock').click();
  await expect(page).toHaveURL(/\/kaira$/);
  expect(await running(page, '[data-orb-hero]')).toBeGreaterThan(0);     // grows from the dock
  await expect.poll(() => running(page, '[data-orb-hero]'), { timeout: 3000 }).toBe(0);
});

test.describe('reduced motion', () => {
  test.use({ reducedMotion: 'reduce' });
  test('the orb moves between page and dock without animating', async ({ page }) => {
    await login(page);
    await expect(heroOrb(page)).toHaveAttribute('data-orb-reduced', 'true');
    await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Dashboard' }).click();
    await expect(dockBox(page).locator('[data-orb-state]')).toHaveCount(1);
    expect(await running(page, '[data-orb-dock-box]')).toBe(0);
    await page.getByTestId('orb-dock').click();
    await expect(page).toHaveURL(/\/kaira$/);
    expect(await running(page, '[data-orb-hero]')).toBe(0);
  });
});

test.describe('mobile 375px', () => {
  test.use({ viewport: { width: 375, height: 812 } });
  test('orb page fits without horizontal scroll; both actions reachable', async ({ page }) => {
    await login(page);
    const w = (await heroOrb(page).boundingBox())!.width;
    expect(w).toBeGreaterThan(200);
    expect(w).toBeLessThanOrEqual(375);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    await expect(page.getByRole('link', { name: /Talk at the counter/ })).toBeVisible();
    await expect(page.getByRole('link', { name: /Ask Kaira/ })).toBeVisible();
  });
});
