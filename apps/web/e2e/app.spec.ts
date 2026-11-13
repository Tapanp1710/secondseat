import { expect, test } from '@playwright/test';
import { login } from './helpers';

test.describe('unauthenticated', () => {
  test('redirects to /login', async ({ page }) => {
    await page.goto('/operations');
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
  });

  test('login page lists demo accounts and fills email on click', async ({ page }) => {
    await page.goto('/login');
    const first = page.getByRole('region', { name: 'Demo accounts' }).getByRole('button').first();
    await expect(first).toBeVisible();
    await first.click();
    await expect(page.getByLabel('Email')).not.toHaveValue('');
  });
});

test.describe('signed in', () => {
  test.beforeEach(async ({ page }) => {
    await login(page);
  });

  test('overview renders KPIs, banner and chrome', async ({ page }) => {
    for (const id of ['revenue', 'orders', 'aov', 'margin', 'stockouts']) {
      await expect(page.getByTestId(`kpi-${id}`)).toBeVisible();
    }
    await expect(page.getByTestId('demo-banner')).toContainText('SYNTHETIC');
    await expect(page.getByTestId('user-role')).toBeVisible();
    await expect(page.getByTestId('observations')).toBeVisible();
  });

  test('navigates to every page', async ({ page }) => {
    const pages: [string, RegExp][] = [
      ['Operations', /Operations/], ['Early warnings', /Early warnings/], ['Memory', /Organisational memory/], ['Decision Room', /Decision Room/],
      ['Predictions', /Predictive accountability/], ['Voice Console', /Voice Console/], ['Assistant', /Assistant/],
      ['Scenarios', /Scenario simulator/], ['Overview', /Executive overview/],
    ];
    const nav = page.getByRole('navigation', { name: 'Main' });
    for (const [link, heading] of pages) {
      await nav.getByRole('link', { name: link }).click();
      await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible();
    }
    await nav.getByRole('link', { name: 'Admin' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Admin' })).toBeVisible();
  });

  test('operations tabs render', async ({ page }) => {
    await page.goto('/operations');
    for (const tab of ['Inventory', 'Suppliers', 'Fulfilment', 'Risks', 'Sales']) {
      await page.getByRole('tab', { name: tab }).click();
      await expect(page.getByRole('tab', { name: tab })).toHaveAttribute('aria-selected', 'true');
    }
    await page.getByRole('tab', { name: 'Suppliers' }).click();
    await page.getByTestId('supplier-row').first().getByRole('button').click();
    await expect(page.getByTestId('drawer')).toBeVisible();
  });

  test('memory search', async ({ page }) => {
    await page.goto('/memory');
    await expect(page.getByTestId('memory-list')).toBeVisible();
    await page.getByLabel('Search memory').fill('supplier');
    await expect(page.getByTestId('memory-list').or(page.getByTestId('empty'))).toBeVisible();
    await page.getByRole('tab', { name: 'Commitments' }).click();
    await expect(page.getByTestId('commitment-row').first()).toBeVisible();
  });

  test('decision room submits and shows a verdict', async ({ page }) => {
    await page.goto('/decisions');
    await page.getByLabel('Proposal').fill('Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?');
    await page.getByRole('button', { name: 'Review proposal' }).click();
    await expect(page.getByTestId('verdict')).toBeVisible({ timeout: 45_000 });
    await expect(page.getByText('Management retains final authority').first()).toBeVisible();
  });

  test('predictions table and detail', async ({ page }) => {
    await page.goto('/predictions');
    await expect(page.getByTestId('disclaimer').first()).toBeVisible();
    await expect(page.getByTestId('chain-badge')).toBeVisible();
    await page.getByRole('button', { name: 'Verify now' }).click();
    await expect(page.getByTestId('chain-badge')).toBeVisible();
    const row = page.getByTestId('prediction-row').first();
    await expect(row).toBeVisible();
    await row.getByRole('link').click();
    await expect(page).toHaveURL(/\/predictions\/.+/);
    await expect(page.getByTestId('pred-hash')).toBeVisible();
    await expect(page.getByTestId('pred-when')).toBeVisible();
  });

  test('scenario run shows HYPOTHETICAL label', async ({ page }) => {
    await page.goto('/scenarios');
    await expect(page.getByTestId('hypothetical-label').first()).toContainText('HYPOTHETICAL');
    await page.getByLabel('Scenario type').selectOption('delivery_commitment');
    await page.getByRole('button', { name: 'Run scenario' }).click();
    await expect(page.getByTestId('scenario-result')).toBeVisible({ timeout: 45_000 });
    await expect(page.getByTestId('scenario-result').getByTestId('hypothetical-label')).toContainText('HYPOTHETICAL');
  });

  test('voice page text fallback produces a reply', async ({ page }) => {
    await page.goto('/voice');
    await expect(page.getByTestId('mic-button')).toBeVisible();
    await page.getByLabel('Message').fill('What are our biggest operational risks right now?');
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByTestId('msg-assistant').first()).toBeVisible({ timeout: 60_000 });
  });

  test('sign out returns to login', async ({ page }) => {
    await page.getByRole('button', { name: 'Sign out' }).click();
    await expect(page).toHaveURL(/\/login$/);
  });
});
