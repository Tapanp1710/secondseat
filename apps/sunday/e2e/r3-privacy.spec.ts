import { test, expect, type Page } from '@playwright/test';

// Consent withdrawn (POST /conversations/{cid}/redact, migration 0037): the owner removes a meeting after a confirmation
// that says it cannot be undone; the transcript then shows only the removal marker, analysis and capture controls are
// gone, and staff never see the action. Synthetic typed lines.

const PASSWORD = process.env.E2E_PASSWORD || '';
const ANANYA = 'ananya.wovenwhale@demo.sunday.app';
const MARKER = "[removed at the owner's request: consent withdrawn]";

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
}

test('owner removes a meeting (consent withdrawn): confirmation, marker transcript, no analyse or capture', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, ANANYA);
  const title = `QA consent ${Date.now()}`;
  await newMeeting(page, title, ['Priya: My phone number is 9876543210.', "Kabir: Let's ship the quokka capsule on Friday."]);

  let calls = 0;
  page.on('request', (r) => { if (r.url().endsWith('/redact')) calls++; });
  await page.getByRole('button', { name: 'Remove this conversation (consent withdrawn)' }).click();
  const dlg = page.getByRole('alertdialog', { name: 'Remove this conversation?' });
  await expect(dlg).toContainText('This cannot be undone');
  await expect(dlg).toContainText('Sales that were already recorded stay exactly as they are');
  // backing out sends nothing
  await dlg.getByRole('button', { name: 'Keep it' }).click();
  expect(calls).toBe(0);
  await page.getByRole('button', { name: 'Remove this conversation (consent withdrawn)' }).click();
  const sent = page.waitForRequest((r) => r.url().endsWith('/redact'));
  await page.getByRole('alertdialog').getByRole('button', { name: 'Yes, remove it permanently' }).click();
  const body = (await sent).postDataJSON();
  expect(body).toMatchObject({ reason: 'consent withdrawn', confirm: true });
  expect(body.idempotency_key).toMatch(/^[A-Za-z0-9_.:-]{8,80}$/);

  await expect(page.getByTestId('redacted-notice')).toContainText("Removed at the owner's request");
  const log = page.getByRole('log', { name: 'Live transcript' });
  await expect(log.getByText(MARKER)).toHaveCount(2);
  await expect(log.getByText(/9876543210|quokka/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Analyse', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Capture from microphone' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Remove this conversation (consent withdrawn)' })).toHaveCount(0);
  expect(calls).toBe(1);
  // the list marks it removed; the API refuses to analyse it again
  await expect(page.getByRole('button', { name: new RegExp(title) }).getByText('Removed')).toBeVisible();
  const conv = (await (await page.request.get('/api/sunday/b/wovenwhale/conversations?kind=meeting')).json()).items.find((c: any) => c.title === title);
  expect(conv.redacted_at).toBeTruthy();
  const again = await page.request.post(`/api/sunday/b/wovenwhale/conversations/${conv.id}/analyse`);
  expect(again.status()).toBe(409);
});

test('staff do not see the removal action (and the API needs an explicit confirmation)', async ({ page }) => {
  await login(page, ANANYA);
  const title = `QA staff view ${Date.now()}`;
  await newMeeting(page, title, ['Priya: We decided to ship on Friday.']);
  const conv = (await (await page.request.get('/api/sunday/b/wovenwhale/conversations?kind=meeting')).json()).items.find((c: any) => c.title === title);
  const noConfirm = await page.request.post(`/api/sunday/b/wovenwhale/conversations/${conv.id}/redact`,
    { data: { reason: 'consent withdrawn', idempotency_key: `e2e-${Date.now()}`, confirm: false } });
  expect(noConfirm.status()).toBe(422);
  expect((await noConfirm.json()).error.code).toBe('confirmation_required');

  // The demo data has no staff account, so the membership answer is rewritten to role "staff" in the browser only: this
  // checks what the UI shows a staff member (the API's own 403 for staff is covered by the backend tests).
  await page.route('**/api/sunday/businesses', async (route) => {
    const res = await route.fetch();
    const j = await res.json();
    j.items = j.items.map((b: any) => ({ ...b, role: 'staff' }));
    await route.fulfill({ response: res, json: j });
  });
  await page.goto('/b/wovenwhale/meetings');
  await page.getByRole('button', { name: new RegExp(title) }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Add typed lines' })).toBeVisible();
  await expect(page.getByRole('button', { name: /Remove this conversation/ })).toHaveCount(0);
  await page.request.post(`/api/sunday/b/wovenwhale/conversations/${conv.id}/end`);
});
