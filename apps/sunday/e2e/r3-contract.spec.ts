import { test, expect, type Page } from '@playwright/test';

// Round 3 contract in the browser, against the real API: owner decisions 1 and 2 (a "Not agreed" quote confirmed only with
// the explicit terms on screen; a revised price → needs clarification → the customer's acceptance → confirm), the
// revision_not_accepted refusal, Ask clarification buttons, the reorder explanation and settings, and logout revoking the
// session. Synthetic counter lines (typed, labelled "Scripted demo").

const PASSWORD = process.env.E2E_PASSWORD || '';
const RAVI = 'ravi.kirana@demo.sunday.app';
const key = () => `e2e-${Date.now()}-${Math.random().toString(36).slice(2)}`;

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}
async function get<T = any>(page: Page, path: string): Promise<T> {
  const r = await page.request.get(path);
  expect(r.ok(), path).toBeTruthy();
  return r.json();
}
async function clearOpen(page: Page, nameRe: RegExp) {
  for (const d of (await get(page, '/api/sunday/b/kirana/decisions?status=all')).items) {
    if (['pending', 'deferred', 'needs_clarification'].includes(d.status) && nameRe.test(d.proposal.product_name)) {
      await page.request.post(`/api/sunday/b/kirana/decisions/${d.id}/reject`, { data: { idempotency_key: key(), reason: 'e2e cleanup' } });
    }
  }
  for (const c of (await get(page, '/api/sunday/b/kirana/conversations?kind=counter')).items) {
    if (c.status === 'active') await page.request.post(`/api/sunday/b/kirana/conversations/${c.id}/end`);
  }
}
async function startCounter(page: Page) {
  await page.goto('/b/kirana/counter');
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await expect(page.getByRole('button', { name: 'End conversation' })).toBeVisible();
}
async function sendLines(page: Page, lines: string[]) {
  await page.getByLabel(/Scripted lines/).fill(lines.join('\n'));
  await page.getByRole('button', { name: 'Send lines' }).click();
  await expect(page.getByText(`Sent ${lines.length} typed line${lines.length === 1 ? '' : 's'}.`)).toBeVisible({ timeout: 30_000 });
}
const card = (page: Page, re: RegExp) => page.getByRole('article').filter({ has: page.getByRole('heading', { name: re }) }).first();
const stockOf = async (page: Page, q: string) => (await get(page, `/api/sunday/b/kirana/products?q=${q}`)).items[0].stock_milli as number;

test.describe.configure({ mode: 'serial' });

test('Not agreed: labelled, confirmed only with the exact terms shown, which are the terms sent', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, RAVI);
  await clearOpen(page, /sugar/i);
  const s0 = await stockOf(page, 'sugar');
  await startCounter(page);
  await sendLines(page, ['customer: 2 kg sugar', 'shopkeeper: 88 rupees', 'customer: 80?']);
  await page.getByRole('button', { name: 'End conversation' }).click();
  await expect(page.getByRole('button', { name: 'Start counter conversation' })).toBeVisible({ timeout: 20_000 });

  await page.goto('/b/kirana/decisions');
  const c = card(page, /Record sale: 2 kg Sugar at ₹40\/kg = ₹80/);
  await expect(c.getByTestId('agreement-badge')).toHaveText('Not agreed');
  await expect(c.getByTestId('agreement-explain')).toContainText('did not accept this price');
  expect(await stockOf(page, 'sugar')).toBe(s0); // a quote is not a sale

  await c.getByRole('button', { name: 'Confirm' }).click();
  const panel = c.getByTestId('confirm-panel');
  await expect(panel).toContainText('The customer did not agree to this price');
  const shown = panel.getByRole('definition');
  await expect(shown).toHaveText(['Sugar', '2 kg', '₹40/kg', '₹80']);
  const sent = page.waitForRequest((r) => r.url().endsWith('/confirm') && r.method() === 'POST');
  await panel.getByRole('button', { name: 'Yes, record at these terms' }).click();
  const body = (await sent).postDataJSON();
  expect(body).toMatchObject({ expected_qty_milli: 2000, expected_unit_price_paise: 4000, expected_total_paise: 8000 });
  expect(typeof body.expected_product_id).toBe('number');
  await expect(card(page, /2 kg Sugar at ₹40\/kg = ₹80/).getByText(/Applied as order \d+/)).toBeVisible();
  expect(await stockOf(page, 'sugar')).toBe(s0 - 2000);
});

test('revised price → needs clarification (cannot confirm, revision_not_accepted) → customer accepts → confirm', async ({ page }) => {
  test.setTimeout(150_000);
  await login(page, RAVI);
  await clearOpen(page, /tomato/i);
  const t0 = await stockOf(page, 'tomato');
  await startCounter(page);
  await sendLines(page, ['customer: 1 kg tomato', 'shopkeeper: 35', 'customer: ok', 'shopkeeper: Wait, 40 now.']);

  await page.goto('/b/kirana/decisions');
  const c = card(page, /Record sale: 1 kg Tomatoes at ₹40\/kg = ₹40/);
  await expect(c.getByTestId('agreement-badge')).toHaveText('Not agreed: price revised');
  await expect(c.getByText('Needs clarification', { exact: true })).toBeVisible();
  await expect(c.getByTestId('price-history')).toContainText('₹35 total → ₹40 total, said by the shopkeeper');
  await expect(c.getByTestId('price-history')).toContainText('Heard: “Wait, 40 now.”');
  // the old approval never covers the new price: no Confirm at all, a clear reason, and Reject is offered
  await expect(c.getByRole('button', { name: 'Confirm' })).toHaveCount(0);
  await expect(c.getByTestId('confirm-blocked')).toContainText('Waiting for the customer to accept the revised price');
  await expect(c.getByRole('button', { name: 'Reject' })).toBeVisible();
  // the API refuses it too, even with the exact new terms
  const d = (await get(page, '/api/sunday/b/kirana/decisions?status=needs_clarification')).items.find((x: any) => /Tomato/.test(x.proposal.product_name));
  const p = d.proposal;
  const r = await page.request.post(`/api/sunday/b/kirana/decisions/${d.id}/confirm`, { data: {
    idempotency_key: key(), expected_version: d.version, expected_product_id: p.product_id, expected_qty_milli: p.qty_milli,
    expected_unit_price_paise: p.unit_price_paise, expected_total_paise: p.total_paise } });
  expect(r.status()).toBe(409);
  expect((await r.json()).error.code).toBe('revision_not_accepted');
  expect(await stockOf(page, 'tomato')).toBe(t0);

  // the customer accepts the revised price at the counter
  await page.goto('/b/kirana/counter');
  await sendLines(page, ['customer: ok fine']);
  await page.goto('/b/kirana/decisions');
  const c2 = card(page, /Record sale: 1 kg Tomatoes at ₹40\/kg = ₹40/);
  await expect(c2.getByTestId('agreement-badge')).toHaveCount(0);
  await expect(c2.getByText('Pending', { exact: true })).toBeVisible();
  await expect(c2.getByTestId('price-history')).toContainText('Customer accepted the revised price ₹40 total');
  await c2.getByRole('button', { name: 'Confirm' }).click();
  await c2.getByRole('button', { name: 'Yes, record this sale' }).click();
  await expect(card(page, /1 kg Tomatoes at ₹40\/kg = ₹40/).getByText(/Applied as order \d+/)).toBeVisible();
  expect(await stockOf(page, 'tomato')).toBe(t0 - 1000);
  await page.request.post(`/api/sunday/b/kirana/conversations/${d.conversation_id}/end`);
});

test('a decision that changes while its approval panel is open cannot be approved on the old terms', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, RAVI);
  await clearOpen(page, /tomato/i);
  await startCounter(page);
  await sendLines(page, ['customer: 1 kg tomato', 'shopkeeper: 35', 'customer: ok']);
  const conv = (await get(page, '/api/sunday/b/kirana/conversations?kind=counter')).items.find((x: any) => x.status === 'active');
  await page.goto('/b/kirana/decisions');
  const c = card(page, /Record sale: 1 kg Tomatoes at ₹35\/kg = ₹35/);
  await c.getByRole('button', { name: 'Confirm' }).click();
  // the price is revised at the counter while the owner looks at ₹35
  await page.request.post(`/api/sunday/b/kirana/conversations/${conv.id}/utterances`,
    { data: { text: 'Wait, 40 now.', speaker_role: 'shopkeeper', client_key: key(), origin: 'demo_script' } });
  await c.getByRole('button', { name: 'Yes, record this sale' }).click();
  await expect(page.getByRole('alert').filter({ hasText: /changed since you looked at it/ })).toBeVisible();
  // nothing was recorded and the refreshed card shows the revised, unaccepted price
  await expect(card(page, /1 kg Tomatoes at ₹40\/kg = ₹40/).getByTestId('agreement-badge')).toHaveText('Not agreed: price revised');
  await clearOpen(page, /tomato/i);
});

test('Ask: a clarification offers its readings as buttons that re-ask; language shown; evidence kept', async ({ page }) => {
  await login(page, RAVI);
  await page.goto('/b/kirana/ask');
  await page.getByLabel('Your question').fill('bikri aur stock');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  const group = page.getByRole('group', { name: 'Which did you mean?' });
  await expect(group.getByRole('button')).toHaveCount(3, { timeout: 30_000 });
  await expect(page.getByTestId('ask-language')).toHaveText('Question read as Hindi (romanised)');
  await expect(page.getByText('Intent: needs clarification')).toBeVisible();
  const first = group.getByRole('button').first();
  const q = (await first.locator('span').nth(1).innerText()).replace(/[“”]/g, '');
  await first.click();
  await expect(page.getByLabel('Your question')).toHaveValue(q);
  await expect(page.getByText(/Intent: (?!needs clarification)/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole('group', { name: 'Which did you mean?' })).toHaveCount(0);

  await page.getByLabel('Your question').fill('What should I reorder and why?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByText('Intent: reorder')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole('list', { name: 'Evidence' }).first()).toBeVisible();
  await expect(page.getByText(/milli-/)).toHaveCount(0); // figures are in units, never raw milli-units
});

test('reorder: Insights explain every input; product and business reorder settings validate like the API', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, RAVI);
  await page.goto('/b/kirana/dashboard');
  const item = page.getByTestId('reorder-item').first();
  await expect(item).toBeVisible({ timeout: 30_000 });
  await item.getByText('How this was worked out').click();
  const ex = item.getByTestId('reorder-explain');
  for (const k of ['Daily rate', 'Sales history', 'Target', 'Usable stock', 'Confirmed incoming', 'Pack size', 'Order']) {
    await expect(ex.getByRole('term').filter({ hasText: new RegExp(`^${k}$`) })).toBeVisible();
  }

  await page.goto('/b/kirana/inventory');
  const row = page.getByRole('row').filter({ hasText: 'Sugar' }).first();
  await row.getByRole('button', { name: 'Reorder settings' }).click();
  const g = row.getByRole('group', { name: /Reorder settings for/ });
  await expect(g.getByTestId('reorder-in-effect')).toContainText('business setting');
  await g.getByLabel(/Cover days/).fill('0');
  await g.getByRole('button', { name: 'Save reorder settings' }).click();
  await expect(g.getByRole('alert')).toContainText('Cover days: a whole number from 1 to 90');
  await g.getByLabel(/Cover days/).fill('21');
  await g.getByLabel(/Level multiplier/).fill('2.5');
  await g.getByLabel(/Pack size/).fill('5');
  await g.getByRole('button', { name: 'Save reorder settings' }).click();
  await expect(g.getByText('Reorder settings saved.')).toBeVisible();
  await expect(g.getByTestId('reorder-in-effect')).toContainText('21 days of demand, 2.5 × low-stock level, packs of 5 kg (this product)');
  // empty boxes clear the overrides (null) back to the business rule
  for (const l of [/Cover days/, /Level multiplier/, /Pack size/]) await g.getByLabel(l).fill('');
  await g.getByRole('button', { name: 'Save reorder settings' }).click();
  await expect(g.getByTestId('reorder-in-effect')).toContainText('business setting');

  await page.goto('/b/kirana/operations');
  const mult = page.getByLabel(/Reorder: multiple of the low-stock level/);
  const before = await mult.inputValue();
  await mult.fill('2.55');
  await page.getByRole('button', { name: 'Save settings' }).click();
  await expect(page.getByText(/Not saved\. Reorder: multiple of the low-stock level: use at most one decimal place/)).toBeVisible();
  await expect(page.getByText('Alert settings saved.')).toHaveCount(0);
  await mult.fill(before || '2');
  await page.getByRole('button', { name: 'Save settings' }).click();
  await expect(page.getByText('Alert settings saved.')).toBeVisible();
});

test('logout revokes the session on the server; the old cookie no longer works', async ({ page, context }) => {
  await login(page, RAVI);
  await page.goto('/b/kirana/dashboard');
  const old = await context.cookies();
  expect((await page.request.get('/api/auth/me')).status()).toBe(200);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login$/);
  await context.addCookies(old); // replay the pre-logout session cookie
  expect((await page.request.get('/api/auth/me')).status()).toBe(401);
  await page.goto('/b/kirana/dashboard');
  await expect(page).toHaveURL(/\/login$/);
});
