import { expect, test, type Page } from '@playwright/test';

// Manager console (/team). rohan.mehta manages a reporting line that includes priya.nambiar (but not deepa.kulkarni)
// and cannot decide the pending client requests; kabir.ahluwalia has nobody reporting to him. E2E_PASSWORD is the
// shared demo password. These tests never click Approve/Reject (that writes data).

async function loginAs(page: Page, email: string) {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('user-name')).toBeVisible();
}

test.describe('manager console', () => {
  test('a manager sees an evidence-backed team view scoped to their reporting line', async ({ page }) => {
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    await page.goto('/team');
    const summary = page.getByTestId('team-summary');
    await expect(summary).toBeVisible();
    await expect(summary.getByTestId('evidence-chip').first()).toBeVisible();
    await expect(summary.getByTestId('basis-badge').first()).toBeVisible();
    await expect(page.getByTestId('team-not-included')).toContainText('Private notes and conversations are never included');

    const projects = page.getByTestId('team-projects');
    await expect(projects.getByTestId('health-red').first()).toBeVisible();
    await expect(page.getByTestId('team-health-rule')).toBeVisible();

    const people = page.getByTestId('team-people');
    await expect(people.getByTestId('team-person-name').filter({ hasText: 'Priya Nambiar' })).toHaveCount(1);
    await expect(people).not.toContainText('Deepa Kulkarni');
    await expect(page.getByTestId('team-bottleneck-rule')).toBeVisible();

    const approvals = page.getByTestId('team-approvals');
    await expect(approvals).toBeVisible();
    await expect(approvals.getByTestId('team-request').first()).toBeVisible();
    await expect(approvals.getByRole('button', { name: 'Approve' })).toHaveCount(0);
    await expect(approvals.getByTestId('team-cannot-decide').first()).toContainText(/\S+/);

    await expect(page.getByTestId('team-forecasts-link')).toHaveAttribute('href', '/predictions');
    await expect(page.getByRole('link', { name: 'My team' }).first()).toBeAttached();
  });

  test('someone with nobody reporting to them sees the no-team state', async ({ page }) => {
    await loginAs(page, 'kabir.ahluwalia@demo.secondseat.app');
    await page.goto('/team');
    await expect(page.getByTestId('team-none')).toContainText('No team');
    await expect(page.getByTestId('team-summary')).toHaveCount(0);
  });

  test('the console has no page-level horizontal scroll at 375px', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 800 });
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    await page.goto('/team');
    await expect(page.getByTestId('team-summary')).toBeVisible();
    await expect(page.getByTestId('team-projects')).toBeVisible();
    await expect(page.getByTestId('team-approvals')).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
