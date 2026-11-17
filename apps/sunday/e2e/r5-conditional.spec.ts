import { test, expect, type Page } from '@playwright/test';

// R5: a conditional decision ("If the samples look good, we're going with Jaipur") is shown with its condition
// ("Conditional: <condition>") in its own section of the meetings page, never as a current decision; the task that depends on
// it is blocked; a later line that confirms the condition and the go-ahead makes it accepted. Synthetic transcript.

const PASSWORD = process.env.E2E_PASSWORD || '';
const ANANYA = 'ananya.wovenwhale@demo.sunday.app';

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}

async function newMeeting(page: Page, title: string, lines: string[]) {
  await page.goto('/b/wovenwhale/meetings');
  await page.getByLabel('Title').fill(title);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Create meeting' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await page.getByLabel(/Type lines/).fill(lines.join('\n'));
  await page.getByRole('button', { name: 'Add typed lines' }).click();
  await expect(page.getByRole('log', { name: 'Live transcript' }).getByText(lines[lines.length - 1].split(': ')[1])).toBeVisible();
  await page.getByRole('button', { name: 'Analyse', exact: true }).click();
}

test('meetings page: a conditional decision shows its condition, is not a decision, and blocks its task', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, ANANYA);
  await newMeeting(page, `QA conditional ${Date.now()}`, [
    "Ananya: If the tapir samples look good, we're going with the okapi printer for the tapir prints.",
    'Ananya: Kabir, send the tapir purchase order to the okapi printer by Friday.',
    "Lakshmi: I'll get the tapir samples checked by Wednesday.",
  ]);
  const conditional = page.getByRole('region', { name: 'Conditional decisions', exact: true });
  await expect(conditional.getByTestId('conditional-condition')).toHaveText('Conditional: If the tapir samples look good', { timeout: 30_000 });
  await expect(conditional.getByTestId('conditional-decision')).toHaveAttribute('data-status', 'conditional');
  await expect(conditional.getByTestId('lifecycle-status').first()).toContainText('Conditional');
  await expect(conditional.getByTestId('insight-evidence').first()).toContainText('Said by Ananya');
  // never listed as a decision
  const decisions = page.getByRole('region', { name: 'Decisions', exact: true });
  await expect(decisions.getByTestId('decision-text').filter({ hasText: /okapi printer/ })).toHaveCount(0);
  // the dependent task is blocked and says on what; the prerequisite check stays an ordinary task
  const actions = page.getByRole('region', { name: 'Action items', exact: true });
  await expect(actions.getByTestId('action-blocked')).toHaveCount(1);
  await expect(actions.getByTestId('action-blocked')).toContainText('Blocked: Conditional: If the tapir samples look good');
  await expect(page.getByText(/NaN|undefined/)).toHaveCount(0);
});

test('meetings page: a confirmed condition makes the decision current, with the confirming line', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, ANANYA);
  await newMeeting(page, `QA conditional met ${Date.now()}`, [
    "Ananya: If the tapir samples look good, we're going with the okapi printer for the tapir prints.",
    'Meera: The tapir samples came in great, so the okapi printer it is.',
  ]);
  const conditional = page.getByRole('region', { name: 'Conditional decisions', exact: true });
  await expect(conditional.getByTestId('conditional-decision')).toHaveAttribute('data-status', 'accepted', { timeout: 30_000 });
  await expect(conditional.getByTestId('conditional-condition')).toHaveText('Conditional: If the tapir samples look good');
  await expect(conditional.getByTestId('condition-evidence')).toContainText(/came in great/);
  const decisions = page.getByRole('region', { name: 'Decisions', exact: true });
  await expect(decisions.getByTestId('decision-condition-met')).toContainText('Condition met (If the tapir samples look good)');
});
