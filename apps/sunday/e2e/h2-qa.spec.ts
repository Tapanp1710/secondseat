import { test, expect, type Page } from '@playwright/test';

// H2 QA: proposals and withdrawn decisions (migration 0031) are shown in their own sections of the meetings page, never as
// decisions, each with its source line; the withdrawn one also shows the line that withdrew it. Synthetic transcript.

const PASSWORD = process.env.E2E_PASSWORD || '';
const ANANYA = 'ananya.wovenwhale@demo.sunday.app';

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}

test('meetings page: proposals and withdrawn decisions in their own sections, not as decisions', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, ANANYA);
  await page.goto('/b/wovenwhale/meetings');
  const title = `QA proposals ${Date.now()}`;
  await page.getByLabel('Title').fill(title);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Create meeting' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();

  await page.getByLabel(/Type lines/).fill([
    'Priya: Maybe we could move the zebrafinch launch to March.',
    'Kabir: Sounds good.',
    'Priya: We decided to ship the quokka capsule through Delhivery.',
    "Kabir: Forget that, we're switching to Bluedart for the quokka capsule.",
    "Priya: Let's launch the linen dupattas next month.",
    "Kabir: I agree, let's do it.",
  ].join('\n'));
  await page.getByRole('button', { name: 'Add typed lines' }).click();
  await expect(page.getByRole('log', { name: 'Live transcript' }).getByText(/I agree, let's do it/)).toBeVisible();
  await page.getByRole('button', { name: 'Analyse', exact: true }).click();

  const decisions = page.getByRole('region', { name: 'Decisions', exact: true });
  await expect(decisions.getByText(/Bluedart/).first()).toBeVisible({ timeout: 30_000 });
  await expect(decisions.getByText(/zebrafinch/)).toHaveCount(0);
  // the replaced Delhivery decision is never listed as a decision; it may only be quoted in the Bluedart decision's
  // "Replaces an earlier decision" relationship (round 3 lifecycle), which is asserted below
  await expect(decisions.getByTestId('decision-text').filter({ hasText: /through Delhivery/ })).toHaveCount(0);
  await expect(decisions.getByTestId('decision-text').filter({ hasText: /Bluedart/ })).toHaveCount(1);
  // a ratified proposal is a decision on the proposal's line, with the agreeing line shown as "Agreed"
  await expect(decisions.getByText(/linen dupattas next month/).first()).toBeVisible();
  await expect(decisions.getByText(/^Agreed:/)).toBeVisible();
  await expect(decisions.getByTestId('insight-evidence').filter({ hasText: /I agree, let's do it/ })).toBeVisible();

  const proposals = page.getByRole('region', { name: 'Proposals, not agreed', exact: true });
  await expect(proposals.getByText(/zebrafinch launch to March/).first()).toBeVisible();
  await expect(proposals.getByTestId('insight-evidence').first()).toContainText('Said by Priya');

  const withdrawn = page.getByRole('region', { name: 'Withdrawn decisions', exact: true });
  await expect(withdrawn.locator('.line-through', { hasText: /through Delhivery/ })).toBeVisible();
  // the Delhivery decision was replaced (superseded) by the Bluedart one: the lifecycle says so, with the replacing line
  await expect(withdrawn.getByTestId('lifecycle-status').first()).toHaveAttribute('data-status', 'superseded');
  await expect(withdrawn.getByTestId('replaced-by')).toContainText(/^Replaced by:/);
  await expect(withdrawn.getByTestId('insight-evidence').filter({ hasText: /switching to Bluedart/ })).toBeVisible();

  // lifecycle: current decisions say Current, the proposal says not agreed, the replacing decision names what it replaces
  await expect(decisions.getByTestId('lifecycle-status').first()).toHaveAttribute('data-status', 'accepted');
  await expect(decisions.getByTestId('lifecycle-status').first()).toContainText('Current');
  await expect(proposals.getByTestId('lifecycle-status').first()).toContainText(/Proposed, not agreed/);
  await expect(decisions.getByTestId('decision-replaces')).toContainText(/through Delhivery/);
  // evidence of the ratified decision: both lines, each with who said it and when (IST clock time for typed lines)
  await expect(decisions.getByTestId('decision-evidence')).toContainText(/Based on 2 lines: Priya at \d{1,2}:\d{2}:\d{2}.*; Kabir at /);
  await expect(page.getByText(/NaN|undefined/)).toHaveCount(0);
});
