import { expect, test } from '@playwright/test';

// Multi-organisation flow (API contract v1.5). Skips when the deployment serves only one organisation.
// Uses the shared demo password from E2E_PASSWORD (same convention as helpers.ts); E2E_ORG_EMAIL overrides the account and E2E_ORG the organisation (default wovenwhale).
const ORG = process.env.E2E_ORG || 'wovenwhale';
const DEFAULT_EMAIL = `analyst@${ORG}.demo.secondseat.app`;

test.describe('organisations', () => {
  test.beforeEach(async ({ request }) => {
    const res = await request.get('/api/auth/orgs');
    const body: { orgs?: { key: string }[] } = res.ok() ? await res.json() : {};
    const keys = (body.orgs ?? []).map((o) => o.key);
    test.skip(keys.length < 2 || !keys.includes(ORG), `the ${ORG} organisation is not configured on this deployment`);
    const acc = await request.get(`/api/auth/demo-accounts?org=${ORG}`);
    const accounts: unknown[] = acc.ok() ? await acc.json() : [];
    test.skip(accounts.length === 0, `the ${ORG} database has no demo accounts yet (dataset not loaded)`);
  });

  test('sign in to WovenWhale, read Business pages and ask the assistant', async ({ page }) => {
    const password = process.env.E2E_PASSWORD;
    if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
    const email = process.env.E2E_ORG_EMAIL || DEFAULT_EMAIL;

    await page.goto(`/login?org=${ORG}`);
    const picker = page.getByTestId('org-picker');
    await expect(picker).toBeVisible();
    await expect(picker.locator(`input[value="${ORG}"]`)).toBeChecked();
    await page.getByLabel('Email').fill(email);
    await page.getByLabel('Password').fill(password);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByTestId('org-switcher')).toBeVisible();

    const nav = page.getByRole('navigation', { name: 'Main' });
    await nav.getByRole('link', { name: 'Business' }).click();
    await expect(page).toHaveURL(/\/business$/);
    await expect(page.getByTestId('biz-kpi-net-revenue')).toBeVisible();
    await expect(page.getByTestId('source-tables').first()).toBeVisible();

    await page.getByRole('navigation', { name: 'Business sections' }).getByRole('link', { name: 'Decisions' }).click();
    await expect(page).toHaveURL(/\/business\/decisions$/);
    const first = page.getByTestId('biz-decision-link').first();
    await expect(first.or(page.getByTestId('empty'))).toBeVisible();
    if (await first.isVisible()) {
      await first.click();
      await expect(page.getByTestId('decision-title')).toBeVisible();
      await expect(page.getByTestId('decision-discussion')).toBeVisible();
    }

    await nav.getByRole('link', { name: 'Assistant' }).click();
    await expect(page.getByTestId('suggested-questions')).toContainText('Which courier is underperforming?');
    await page.getByLabel('Message').fill('What is happening in the business right now?');
    await page.getByRole('button', { name: 'Send' }).click();
    const reply = page.getByTestId('msg-assistant').last();
    await expect(reply).toBeVisible({ timeout: 45_000 });
    await expect(reply.getByTestId('reply-evidence')).toBeVisible();
    await expect(reply.getByTestId('evidence').first()).toBeVisible();
  });
});
