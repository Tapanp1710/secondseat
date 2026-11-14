import { expect, test } from '@playwright/test';
import { login } from './helpers';

// Journeys added in v1.2: early warnings, contributed memory with corrections,
// decision precedents/follow-up, scenario comparison and the honest scorecard.
test.describe('intelligence journeys', () => {
  test.beforeEach(async ({ page }) => { await login(page, 'manager'); });

  test('overview shows the attention strip and early warnings can be acknowledged', async ({ page }) => {
    await expect(page.getByTestId('attention')).toBeVisible();
    await page.goto('/alerts');
    await page.getByLabel('Status').selectOption('open');
    const list = page.getByTestId('alert-list');
    const empty = page.getByTestId('empty');
    await expect(list.or(empty)).toBeVisible();
    if (await empty.isVisible()) return; // every alert already handled in this database
    await list.getByRole('button').first().click();
    await expect(page.getByTestId('alert-detail')).toBeVisible();
    await page.getByLabel('Note (optional for status changes)').fill('Checking with the supplier (e2e)');
    await page.getByRole('button', { name: 'Acknowledge' }).click();
    await expect(page.getByTestId('alert-history')).toContainText('Acknowledged');
  });

  test('memory note is added, then corrected without losing the original', async ({ page }) => {
    const tag = Date.now().toString(36);
    await page.goto('/memory');
    await page.getByRole('button', { name: 'Add to memory' }).click();
    await page.getByLabel('Title').fill(`Courier pickup window ${tag}`);
    await page.getByLabel('Details').fill(`Bluedart collects at 4pm on weekdays (${tag}).`);
    await page.getByRole('button', { name: 'Save note' }).click();
    const drawer = page.getByTestId('drawer');
    await expect(drawer).toContainText(`Courier pickup window ${tag}`);
    await drawer.getByRole('button', { name: 'Correct or retract…' }).click();
    await drawer.getByLabel('Corrected text').fill(`Bluedart collects at 5pm on weekdays (${tag}).`);
    await drawer.getByLabel('Reason (required)').fill('Schedule changed');
    await drawer.getByRole('button', { name: 'Record correction' }).click();
    await expect(page.getByTestId('note-history')).toBeVisible();
    await expect(page.getByTestId('note-history').locator('li')).toHaveCount(2);
  });

  test('decision review shows precedents and records a lesson', async ({ page }) => {
    await page.goto('/decisions');
    await page.getByLabel('Proposal').fill('Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?');
    await page.getByRole('button', { name: 'Review proposal' }).click();
    await expect(page.getByTestId('verdict')).toBeVisible({ timeout: 45_000 });
    await expect(page.getByTestId('precedents')).toContainText('Management decision');
    await page.getByRole('button', { name: 'Record management decision' }).click();
    await expect(page.getByTestId('final-recorded')).toBeVisible();
    await page.getByLabel('Lesson learned').fill('Partial acceptance protected retail stock (e2e)');
    await page.getByRole('button', { name: 'Add', exact: true }).click();
    await expect(page.getByTestId('review-notes')).toContainText('Partial acceptance protected retail stock');
  });

  test('scenario variants are compared with an explicit rule', async ({ page }) => {
    await page.goto('/scenarios');
    await page.getByLabel('Scenario type').selectOption('demand_supply_shock');
    await page.getByLabel(/Compare demand changes/).fill('0, 25, 50');
    await page.getByRole('button', { name: /Compare 3 variants/ }).click();
    await expect(page.getByTestId('scenario-compare')).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId('compare-rule')).toContainText('Rule:');
    await expect(page.getByTestId('scenario-compare').getByTestId('hypothetical-label')).toBeVisible();
  });

  test('scorecard states model-vs-baseline verdicts with sample sizes', async ({ page }) => {
    await page.goto('/predictions');
    for (const d of ['demand', 'stockout', 'supplier_delay']) {
      await expect(page.getByTestId(`assessment-${d}`)).toContainText('evaluated forecasts');
    }
  });
});
