import { expect, test, type Page } from '@playwright/test';

// The intelligence layer end to end in the browser against the real API and database:
// negotiation → pending decision → human confirm → stock + revenue → background memory extraction → ask/analytics,
// operations (approve exact terms, verify), proactive notifications, WovenWhale meeting questions, and isolation.
// Typed counter input (labelled "typed"), not speech: speech is covered by live-voice / demo-recording specs.

const PASSWORD = process.env.E2E_PASSWORD || '';
const RAVI = 'ravi.kirana@demo.sunday.app';
const ANANYA = 'ananya.wovenwhale@demo.sunday.app';
const key = () => `e2e-${Date.now()}-${Math.random().toString(36).slice(2)}`;

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}
async function api<T = any>(page: Page, method: 'GET' | 'POST', url: string, data?: unknown): Promise<T> {
  const r = method === 'GET' ? await page.request.get(url) : await page.request.post(url, { data: data ?? {} });
  expect(r.ok(), `${method} ${url} → ${r.status()} ${await r.text()}`).toBeTruthy();
  return r.json();
}
async function product(page: Page, q: string) {
  const items = (await api(page, 'GET', `/api/sunday/b/kirana/products?q=${encodeURIComponent(q)}`)).items;
  return items[0] as { id: number; name: string; stock_milli: number; price_paise: number; low_stock_milli: number };
}

test('Kirana: negotiation → decision → confirm → stock/revenue → memory → ask', async ({ page }) => {
  test.setTimeout(150_000);
  await login(page, RAVI);
  const before = await product(page, 'potato');
  const summary0 = await api(page, 'GET', '/api/sunday/b/kirana/summary');

  const conv = await api(page, 'POST', '/api/sunday/b/kirana/conversations', { kind: 'counter', consent: true });
  const lines: [string, string][] = [['customer', 'Give me 1 kg potatoes'], ['shopkeeper', '60 rupees'], ['customer', '50?'],
    ['shopkeeper', '55'], ['customer', 'Okay'], ['shopkeeper', 'Agreed']];
  for (const [role, text] of lines) await api(page, 'POST', `/api/sunday/b/kirana/conversations/${conv.id}/utterances`, { text, speaker_role: role, client_key: key() });
  const full = await api(page, 'GET', `/api/sunday/b/kirana/conversations/${conv.id}`);
  const d = full.decisions.find((x: any) => x.status === 'pending');
  expect(d.proposal.unit_price_paise).toBe(5500);
  // agreement alone changes nothing
  expect((await product(page, 'potato')).stock_milli).toBe(before.stock_milli);

  await api(page, 'POST', `/api/sunday/b/kirana/decisions/${d.id}/confirm`, { idempotency_key: key(), expected_version: d.version,
    expected_unit_price_paise: 5500, expected_qty_milli: 1000, expected_total_paise: 5500 });
  expect((await product(page, 'potato')).stock_milli).toBe(before.stock_milli - 1000);
  const summary1 = await api(page, 'GET', '/api/sunday/b/kirana/summary');
  expect(JSON.stringify(summary1)).not.toEqual(JSON.stringify(summary0));

  // the background worker extracts a verified memory of the confirmed sale (event hook → job queue)
  await expect.poll(async () => {
    const m = await api(page, 'GET', `/api/sunday/b/kirana/memories?q=potatoes&limit=50`);
    return m.items.some((x: any) => x.source_type === 'decision' && String(x.source_id) === String(d.id) && x.status === 'verified');
  }, { timeout: 60_000, intervals: [2_000] }).toBe(true);

  await page.goto('/b/kirana/memory');
  await page.getByLabel('Search business memory').fill('potatoes');
  await expect(page.getByText(/55/).first()).toBeVisible();

  await page.goto('/b/kirana/ask');
  await page.getByLabel('Your question').fill('why did sales decline this week');
  await page.getByRole('button', { name: 'Ask' }).click();
  await expect(page.getByText(/Sales over the last/)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText('Computed from your records')).toBeVisible();
  await expect(page.getByText(/synthetic demo data/i).first()).toBeVisible();
});

test('Kirana: dashboard analytics render from the real API', async ({ page }) => {
  await login(page, RAVI);
  await page.goto('/b/kirana/dashboard');
  await expect(page.getByTestId('analytics-label')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole('heading', { name: 'Best sellers' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Negotiation patterns' })).toBeVisible();
});

test('Kirana: operations — approve exact terms, executed and verified; drafts never sent', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page, RAVI);
  await page.goto('/b/kirana/operations');
  await page.getByRole('button', { name: 'Daily report' }).click();
  await expect(page.getByText('Daily report proposed.')).toBeVisible();
  const op = (await api(page, 'GET', '/api/sunday/b/kirana/operations?status=all')).items.find((x: any) => x.kind === 'daily_report' && x.status === 'proposed');
  expect(op).toBeTruthy();
  const card = page.getByRole('listitem').filter({ hasText: op.title }).first();
  await card.getByRole('button', { name: 'Approve these terms' }).click();
  await expect.poll(async () => (await api(page, 'GET', `/api/sunday/b/kirana/operations/${op.id}`)).status, { timeout: 30_000 }).toBe('executed');
  const done = await api(page, 'GET', `/api/sunday/b/kirana/operations/${op.id}`);
  expect(done.verified).toBe(true);
  expect(done.events.map((e: any) => e.event)).toEqual(expect.arrayContaining(['approved', 'executed']));
  // approving again with a stale version is refused (no second execution)
  const again = await page.request.post(`/api/sunday/b/kirana/operations/${op.id}/approve`,
    { data: { expected_version: op.version, idempotency_key: key(), expected_payload_hash: op.payload_hash } });
  expect(again.status()).toBe(409);

  // inventory adjustment through the approval flow, then a reorder draft and a low-stock notification
  const g = await product(page, 'ginger');
  const delta = -(g.stock_milli - Math.max(0, g.low_stock_milli - 500));
  if (delta < 0) {
    const adj = (await api(page, 'POST', '/api/sunday/b/kirana/operations',
      { kind: 'inventory_adjustment', product_id: g.id, delta_milli: delta, reason: 'e2e: counted stock', idempotency_key: key() })).action;
    await api(page, 'POST', `/api/sunday/b/kirana/operations/${adj.id}/approve`, { expected_version: adj.version, idempotency_key: key(), expected_payload_hash: adj.payload_hash });
    expect((await product(page, 'ginger')).stock_milli).toBe(g.stock_milli + delta);
  }
  await page.reload();
  await page.getByRole('button', { name: 'Purchase order draft' }).click();
  await expect(page.getByText('Purchase order draft proposed.')).toBeVisible();
  await expect(page.getByText('Draft, not sent').first()).toBeVisible();
  const stockAfterDraft = (await product(page, 'ginger')).stock_milli;
  const po = (await api(page, 'GET', '/api/sunday/b/kirana/operations?status=all')).items.find((x: any) => x.kind === 'purchase_order_draft' && x.status === 'proposed');
  await api(page, 'POST', `/api/sunday/b/kirana/operations/${po.id}/approve`, { expected_version: po.version, idempotency_key: key(), expected_payload_hash: po.payload_hash });
  expect((await product(page, 'ginger')).stock_milli).toBe(stockAfterDraft); // a PO draft never changes stock
  const pos = (await api(page, 'GET', '/api/sunday/b/kirana/purchase-orders')).items;
  expect(pos.some((p: any) => p.status === 'draft' && p.sent === false)).toBe(true);

  // the proactive scan (queued by the events above) notifies low stock once
  await expect.poll(async () => (await api(page, 'GET', '/api/sunday/b/kirana/notifications')).items.some((n: any) => n.kind === 'low_stock'),
    { timeout: 60_000, intervals: [2_000] }).toBe(true);
  await page.reload();
  await page.getByRole('button', { name: /notification/i }).click();
  await expect(page.getByRole('dialog', { name: 'Notifications' })).toBeVisible();
});

test('WovenWhale: meeting questions; Kirana pages are not reachable', async ({ page }) => {
  await login(page, ANANYA);
  await page.goto('/b/wovenwhale/ask');
  await page.getByLabel('Your question').fill('what are the open action items from our meetings');
  await page.getByRole('button', { name: 'Ask' }).click();
  // answered from WovenWhale's analysed meetings (or an honest "none yet"), never from Kirana's records
  await expect(page.getByText(/Latest analysed meeting|No analysed meetings|no meetings|any analysed meetings/i).first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Potatoes|kirana/i)).toHaveCount(0);
  const r = await page.request.post('/api/sunday/b/kirana/ask', { data: { question: 'what should I reorder' } });
  expect(r.status()).toBe(404);
  for (const path of ['memories', 'operations', 'analytics?days=7', 'notifications']) {
    expect((await page.request.get(`/api/sunday/b/kirana/${path}`)).status()).toBe(404);
  }
});

test('mobile width: new pages have no horizontal scroll', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await login(page, RAVI);
  for (const p of ['dashboard', 'ask', 'operations', 'memory']) {
    await page.goto(`/b/kirana/${p}`);
    await page.waitForLoadState('networkidle');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, p).toBeLessThanOrEqual(1);
  }
});
