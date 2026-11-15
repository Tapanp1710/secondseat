import { expect, test } from '@playwright/test';

// Regression: a slow page-load /api/auth/me (sent before signing in, so it answers 401) must not sign the user out when it
// arrives after a successful sign-in. Found as the unexplained 1-in-10 failure of the live browser test (cold API, 2.1 s
// /me). Made deterministic here by holding that response until the login has completed.
test('a stale "not signed in" answer arriving after sign-in does not sign the user out', async ({ page }) => {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
  let release!: () => void;
  const loggedIn = new Promise<void>((r) => { release = r; });
  let held = 0;
  await page.route('**/api/auth/me', async (route) => {
    if (held++ === 0) {
      // the server answers before sign-in (no session yet: 401); the answer reaches the page only after sign-in
      const early = await route.fetch();
      expect(early.status()).toBe(401);
      await loggedIn;
      await route.fulfill({ response: early });
      return;
    }
    await route.continue();
  });
  page.on('response', (r) => { if (r.url().includes('/api/auth/login') && r.status() === 200) release(); });

  await page.goto('/login');
  await page.getByLabel('Email').fill('rohan.mehta@demo.secondseat.app');
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('user-name')).toBeVisible();
  // the held /me (401) is released by now; give it time to land, then the user must still be signed in
  await expect.poll(() => held).toBeGreaterThanOrEqual(1);
  await page.waitForTimeout(1000);
  await expect(page.getByTestId('user-name')).toBeVisible();
  await expect(page).not.toHaveURL(/\/login/);
});
