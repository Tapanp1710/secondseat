import { test, expect, type Page } from '@playwright/test';

// R6: a vague deadline ("next week") is shown as said, never as a made-up date; a line saying a task cannot proceed until
// something happens is listed as a blocker and the task it holds is shown as blocked (not open, never overdue). Synthetic
// transcript.

const PASSWORD = process.env.E2E_PASSWORD || '';
const ANANYA = 'ananya.wovenwhale@demo.sunday.app';

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}

test('meetings page: a vague deadline is shown as said and a blocker holds its task', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, ANANYA);
  const title = `QA deadlines ${Date.now()}`;
  const lines = [
    'Ananya: Kabir, get the quokka labels reprinted next week.',
    'Ananya: Meera, print the quokka ID cards by Friday.',
    'Meera: Photos kavali, vaallu inka ivvaledu. Photos lekunda print avvadu.',
  ];
  await page.goto('/b/wovenwhale/meetings');
  await page.getByLabel('Title').fill(title);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Create meeting' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await page.getByLabel(/Type lines/).fill(lines.join('\n'));
  await page.getByRole('button', { name: 'Add typed lines' }).click();
  await expect(page.getByRole('log', { name: 'Live transcript' }).getByText('Photos lekunda print avvadu.')).toBeVisible();
  await page.getByRole('button', { name: 'Analyse', exact: true }).click();

  const actions = page.getByRole('region', { name: 'Action items', exact: true });
  const labels = actions.getByRole('listitem').filter({ hasText: 'quokka labels' });
  await expect(labels.getByTestId('action-due')).toHaveText('Due: next week', { timeout: 30_000 });
  const cards = actions.getByRole('listitem').filter({ hasText: 'quokka ID cards' });
  await expect(cards.getByTestId('action-due')).toHaveText(/Due: \d{4}-\d{2}-\d{2}/);
  await expect(cards.getByTestId('action-blocked')).toHaveText('Blocked: waits on Photos lekunda');
  const blockers = page.getByRole('region', { name: 'Blockers', exact: true });
  await expect(blockers.getByTestId('blocker-text')).toHaveText('Photos lekunda print avvadu.');
  await expect(page.getByText(/NaN|undefined/)).toHaveCount(0);
});
