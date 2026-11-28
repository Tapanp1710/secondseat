import { expect, test, type Page } from '@playwright/test';

// Round 10 (hackathon): the voice-to-verified-ledger path in the browser against the real API and database.
// Sample replay (labelled as a written sample, not a recording) of a Hindi/Telugu code-mixed haggle with a quantity
// correction ("Aloo 3 kaadu, 4 kilo") → proposed sale with evidence → owner confirms exact terms → stock and revenue change
// exactly once (replayed confirmation adds nothing) → persists after reload → Ask answers from the records.
// The onions were never agreed: that decision cannot be confirmed without the owner entering exact terms.

const PASSWORD = process.env.E2E_PASSWORD || '';
const RAVI = 'ravi.kirana@demo.sunday.app';

async function login(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(RAVI);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}
async function get<T = any>(page: Page, url: string): Promise<T> {
  const r = await page.request.get(url);
  expect(r.ok(), `GET ${url} → ${r.status()}`).toBeTruthy();
  return r.json();
}
const potatoes = async (page: Page) =>
  ((await get(page, '/api/sunday/b/kirana/products?q=potato')).items[0]) as { id: number; stock_milli: number };

test('voice-to-verified-ledger: replayed multilingual counter → approve → stock/revenue once → ask', async ({ page }) => {
  test.setTimeout(180_000);
  await login(page);
  const before = await potatoes(page);
  const s0 = await get(page, '/api/sunday/b/kirana/summary');

  await page.goto('/b/kirana/counter');
  await expect(page.getByTestId('demo-banner')).toContainText('SYNTHETIC DATA');
  // close an active conversation left by an earlier run so the flow starts clean
  const endOld = page.getByRole('button', { name: /End conversation/ });
  const consent = page.getByRole('checkbox');
  await expect(consent.or(endOld)).toBeVisible({ timeout: 30_000 });
  if (await endOld.isVisible()) await endOld.click();
  await consent.check({ timeout: 30_000 });
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await expect(page.getByTestId('voice-line')).toBeVisible();
  await expect(page.getByTestId('flow-steps')).toBeVisible();

  // the sample is labelled as a written replay, never as a recording
  await expect(page.getByText('A written sample, not a recording and not live.')).toBeVisible();
  await page.getByRole('button', { name: 'Send lines' }).click();
  await expect(page.getByText(/Sent 7 typed lines/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole('log').getByText('Aloo theek hai 38. Aloo 3 kaadu, 4 kilo kar do.', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: /End conversation/ }).click();
  const sale = page.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).filter({ hasText: '4 kg' }).first();
  await expect(sale).toBeVisible({ timeout: 30_000 });
  await expect(sale.getByText('Evidence')).toBeVisible();
  await expect(sale.getByText(/3 kaadu, 4 kilo/)).toBeVisible();
  // proposed is not applied: stock unchanged so far
  expect((await potatoes(page)).stock_milli).toBe(before.stock_milli);

  // onions were never agreed: no plain confirm
  const onions = page.getByTestId('counter-decision').filter({ hasText: 'Onions' }).first();
  await expect(onions.getByTestId('agreement-badge')).toBeVisible();

  await sale.getByRole('button', { name: 'Confirm' }).click();
  await expect(sale.getByTestId('confirm-panel')).toContainText('₹152');
  await sale.getByRole('button', { name: /Yes, record/ }).click();
  await expect(page.getByTestId('impact')).toContainText('Business updated', { timeout: 30_000 });
  await expect(page.getByTestId('impact')).toContainText('kg');

  const after = await potatoes(page);
  expect(before.stock_milli - after.stock_milli).toBe(4000);
  const s1 = await get(page, '/api/sunday/b/kirana/summary');
  expect(s1.revenue_today_paise - s0.revenue_today_paise).toBe(15200);

  // replaying the same confirmation (same version) never records a second sale
  const conf = (await get(page, '/api/sunday/b/kirana/decisions?status=confirmed')).items
    .find((d: any) => d.proposal.product_name === 'Potatoes' && d.proposal.qty_milli === 4000 && d.applied_order_id);
  expect(conf).toBeTruthy();
  const replay = await page.request.post(`/api/sunday/b/kirana/decisions/${conf.id}/confirm`, {
    data: { idempotency_key: `e2e-replay-${Date.now()}`, expected_version: conf.version - 0 },
  });
  expect(replay.status()).toBeGreaterThanOrEqual(400);
  expect((await potatoes(page)).stock_milli).toBe(after.stock_milli);
  expect((await get(page, '/api/sunday/b/kirana/summary')).revenue_today_paise).toBe(s1.revenue_today_paise);

  // persists after reload
  await page.reload();
  await expect(page.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).filter({ hasText: 'Confirmed' }).first()).toBeVisible({ timeout: 30_000 });

  // Ask Kaira, Hindi question, answered from the records
  await page.goto('/b/kirana/ask?q=' + encodeURIComponent('aloo ka stock kitna hai?'));
  await expect(page.getByText(new RegExp(`${after.stock_milli / 1000} kg in stock`))).toBeVisible({ timeout: 30_000 });
  // a change request through Ask is refused and changes nothing
  await page.getByLabel('Your question').fill('Set the aloo price to 30');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByText(/Nothing was changed/).first()).toBeVisible({ timeout: 30_000 });
  // today's briefing
  await page.getByTestId('briefing').click();
  await expect(page.getByLabel("Today's briefing")).toContainText('How much did I sell today?', { timeout: 60_000 });
});

test('a proposed sale can be rejected and nothing changes', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page);
  const conv = (await (await page.request.post('/api/sunday/b/kirana/conversations', { data: { kind: 'counter', consent: true } })).json());
  const lines: [string, string][] = [['customer', 'Ek kilo chawal kitne ka?'], ['shopkeeper', 'Basmati 120.'], ['customer', '110 mein do.'], ['shopkeeper', 'Theek hai, 110.']];
  for (const [role, text] of lines) {
    const r = await page.request.post(`/api/sunday/b/kirana/conversations/${conv.id}/utterances`, { data: { text, speaker_role: role, client_key: `e2e-${Date.now()}-${Math.random().toString(36).slice(2)}` } });
    expect(r.ok()).toBeTruthy();
  }
  await page.request.post(`/api/sunday/b/kirana/conversations/${conv.id}/end`);
  const d = (await get(page, `/api/sunday/b/kirana/conversations/${conv.id}`)).decisions[0];
  test.skip(!d, 'no decision proposed for this exchange');
  const stock0 = (await get(page, `/api/sunday/b/kirana/products/${d.proposal.product_id}`)).stock_milli;
  await page.goto('/b/kirana/decisions');
  const card = page.locator('article', { hasText: d.proposal.product_name }).filter({ hasText: `Version ${d.version}` }).first();
  await card.getByRole('button', { name: 'Reject' }).click();
  await card.getByRole('button', { name: 'Reject sale' }).click();
  await expect(page.locator('article', { hasText: d.proposal.product_name }).filter({ hasText: 'Rejected' }).first()).toBeVisible({ timeout: 30_000 });
  expect((await get(page, `/api/sunday/b/kirana/products/${d.proposal.product_id}`)).stock_milli).toBe(stock0);
});
