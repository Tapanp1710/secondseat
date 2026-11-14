import { expect, test, type Page } from '@playwright/test';

// Employee workspace (/me). Uses specific demo accounts: priya.nambiar is linked to an employee record;
// neha.kapoor is a login that is not linked to any employee (unmapped). E2E_PASSWORD is the shared demo password.

async function loginAs(page: Page, email: string) {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('user-name')).toBeVisible();
}

test.describe('employee workspace', () => {
  test('a linked employee sees an evidence-backed weekly summary and unapproved client requests', async ({ page }) => {
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    await page.goto('/me');
    await expect(page.getByTestId('me-name')).toBeVisible();
    const weekly = page.getByTestId('weekly-summary');
    await expect(weekly).toBeVisible();
    await expect(weekly.getByTestId('evidence-chip').first()).toBeVisible();
    await expect(weekly.getByTestId('basis-badge').first()).toBeVisible();
    const cr = page.getByTestId('me-client-requests-card');
    await expect(cr.getByTestId('not-approved-scope').first()).toContainText('Not approved scope');
    await expect(page.getByRole('link', { name: 'My work' }).first()).toBeAttached();
    await page.getByTestId('me-handover-load').click();
    await expect(page.getByTestId('handover')).toBeVisible();
    await expect(page.getByTestId('handover-unverified')).toBeVisible();
  });

  test('the workspace has no page-level horizontal scroll at 375px', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 800 });
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    await page.goto('/me');
    await expect(page.getByTestId('weekly-summary')).toBeVisible();
    await expect(page.getByTestId('me-client-requests')).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test('an account not linked to an employee sees the unlinked state', async ({ page }) => {
    await loginAs(page, 'neha.kapoor@demo.secondseat.app');
    await page.goto('/me');
    await expect(page.getByTestId('me-unlinked')).toContainText("isn't linked to an employee record");
    await expect(page.getByTestId('weekly-summary')).toHaveCount(0);
  });
});
