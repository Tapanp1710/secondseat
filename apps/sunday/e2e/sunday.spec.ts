import { test, expect, type Page } from '@playwright/test';

const PASSWORD = process.env.E2E_PASSWORD || '';
const FOUNDER = 'founder@demo.sunday.app';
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

async function nav(page: Page, label: string) {
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: label }).click();
}

type P = { id: string; name: string; stock_milli: number; unit: string };
async function products(page: Page, biz: string, q: string): Promise<P[]> {
  const r = await page.request.get(`/api/sunday/b/${biz}/products?q=${encodeURIComponent(q)}`);
  expect(r.ok()).toBeTruthy();
  return (await r.json()).items;
}
async function stockOf(page: Page, biz: string, q: string): Promise<number> {
  const items = await products(page, biz, q);
  expect(items.length).toBeGreaterThan(0);
  return items[0].stock_milli;
}
async function decisions(page: Page, biz: string, status = 'all') {
  const r = await page.request.get(`/api/sunday/b/${biz}/decisions?status=${status}`);
  expect(r.ok()).toBeTruthy();
  return (await r.json()).items as any[];
}
/** Reject leftover active decisions for a product so the UI card for this test is unambiguous. */
async function clearActive(page: Page, biz: string, nameRe: RegExp) {
  for (const d of await decisions(page, biz)) {
    if (['pending', 'deferred', 'needs_clarification'].includes(d.status) && nameRe.test(d.proposal.product_name)) {
      await page.request.post(`/api/sunday/b/${biz}/decisions/${d.id}/reject`, { data: { idempotency_key: key(), reason: 'e2e cleanup' } });
    }
  }
}
async function endActiveCounter(page: Page, biz: string) {
  const r = await page.request.get(`/api/sunday/b/${biz}/conversations?kind=counter`);
  for (const c of (await r.json()).items) {
    if (c.status === 'active') await page.request.post(`/api/sunday/b/${biz}/conversations/${c.id}/end`);
  }
}

/** Opens a NEW counter conversation via the UI and sends the scripted lines. Returns the conversation id. */
async function runScript(page: Page, lines: string[]): Promise<string> {
  await endActiveCounter(page, 'kirana');
  await page.goto('/b/kirana/counter');
  const start = page.getByRole('button', { name: 'Start counter conversation' });
  await expect(start).toBeVisible();
  await expect(start).toBeDisabled(); // consent required
  await page.getByRole('checkbox').check();
  await start.click();
  await expect(page.getByText('Active', { exact: true })).toBeVisible();
  await page.getByLabel(/Scripted lines/).fill(lines.join('\n'));
  await page.getByRole('button', { name: 'Send lines' }).click();
  await expect(page.getByText(`Sent ${lines.length} typed lines.`)).toBeVisible({ timeout: 40_000 });
  const r = await page.request.get('/api/sunday/b/kirana/conversations?kind=counter');
  const active = (await r.json()).items.find((c: any) => c.status === 'active');
  expect(active).toBeTruthy();
  return active.id;
}

/** The decision created from conversation cid (poll; ends the conversation if the pipeline waits for that). */
async function decisionFor(page: Page, cid: string) {
  const find = async () => (await decisions(page, 'kirana')).find((d) => d.conversation_id === cid);
  try { await expect.poll(find, { timeout: 8_000 }).toBeTruthy(); } catch { /* maybe only created on end */ }
  let d = await find();
  if (!d) {
    await page.request.post(`/api/sunday/b/kirana/conversations/${cid}/end`);
    await expect.poll(find, { timeout: 15_000 }).toBeTruthy();
    d = await find();
  }
  return d;
}

const potatoLines = ['customer: I need one kg of potatoes for 50 rupees', 'shopkeeper: It is 60', 'customer: 55?', 'shopkeeper: Okay, 55'];

test.describe.configure({ mode: 'serial' });

test('1. public home shows only the orb, Kaira and Sign in', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Kaira' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Sign in' })).toBeVisible();
  await expect(page.locator('canvas, svg, [class*="orb" i]').first()).toBeVisible();
  await expect(page.getByRole('navigation')).toHaveCount(0);
  await expect(page.getByText(/Dashboard|Revenue|Pending decisions|Orders/)).toHaveCount(0);
  await expect(page.locator('article, [class*="card" i]')).toHaveCount(0);
  const me = await page.request.get('/api/auth/me');
  expect(me.status()).toBe(401);
});

test('2a. founder sees both businesses and opens Kirana', async ({ page }) => {
  await login(page, FOUNDER);
  await expect(page.getByRole('link', { name: /Kirana/i })).toBeVisible();
  await expect(page.getByRole('link', { name: /WovenWhale/i })).toBeVisible();
  await page.getByRole('link', { name: /Kirana/i }).click();
  await expect(page).toHaveURL(/\/b\/kirana\/kaira/); // the business home is Kaira's own page (the orb)
  await expect(page.getByRole('navigation', { name: 'Workspace' })).toBeVisible();
});

test('2b. ravi sees only Kirana and cannot reach WovenWhale', async ({ page }) => {
  await login(page, RAVI);
  await expect(page.getByRole('link', { name: /Kirana/i })).toBeVisible();
  await expect(page.getByRole('link', { name: /WovenWhale/i })).toHaveCount(0);
  await page.goto('/b/wovenwhale/dashboard');
  await expect(page.getByText('This business is not available.')).toBeVisible();
  const r = await page.request.get('/api/sunday/b/wovenwhale/summary');
  expect(r.status()).toBe(404);
});

test('3. storefront: search, add to cart, checkout, order + exact stock decrease', async ({ page }) => {
  // Regression: the cart used to stay empty (numeric API ids vs string cart keys); fixed in store/page.tsx.
  await login(page, FOUNDER);
  const before = await stockOf(page, 'kirana', 'Sugar');
  await page.goto('/b/kirana/store');
  await page.getByLabel('Search products').fill('Sugar');
  const name = (await products(page, 'kirana', 'Sugar'))[0].name;
  await page.waitForResponse((r) => r.url().includes('/products') && r.url().includes('q=Sugar'));
  const row = page.getByRole('listitem').filter({ hasText: name }).first();
  await expect(row).toBeVisible();
  await expect(page.getByRole('button', { name: /^Details for / })).toHaveCount(1);
  await row.getByRole('button', { name: new RegExp(`^Add .* of ${name}$`) }).click();
  const cart = page.getByRole('complementary', { name: 'Cart' });
  await expect(cart.getByText(name)).toBeVisible();
  await cart.getByLabel(/Customer name/).fill('E2E Shopper');
  await cart.getByRole('button', { name: 'Place order' }).click();
  await expect(page.getByText(/Order placed:/)).toBeVisible();
  await nav(page, 'Orders');
  await expect(page.getByRole('button', { name: /E2E Shopper/ }).first()).toBeVisible();
  const after = await stockOf(page, 'kirana', 'Sugar');
  expect(before - after).toBe(500); // one 0.5 kg step
});

test('4. counter negotiation -> decision -> confirm', async ({ page }) => {
  await login(page, FOUNDER);
  await clearActive(page, 'kirana', /potato/i);
  const before = await stockOf(page, 'kirana', 'Potato');
  const cid = await runScript(page, potatoLines);

  const neg = page.getByRole('heading', { name: 'Negotiations' }).locator('..');
  await expect(neg.getByText(/Agreed ₹55/)).toBeVisible({ timeout: 20_000 });
  await expect(neg.getByText(/Agreed ₹(50|60)\b/)).toHaveCount(0);

  const d = await decisionFor(page, cid);
  expect(d.proposal.unit_price_paise).toBe(5500);
  expect(d.proposal.qty_milli).toBe(1000);
  expect(await stockOf(page, 'kirana', 'Potato')).toBe(before);

  await page.goto('/b/kirana/decisions');
  const card = page.getByRole('region', { name: 'Waiting for you' }).getByRole('article', { name: /Record sale: 1 kg Potato.* at ₹55\/kg = ₹55$/ });
  await expect(card).toHaveCount(1);
  expect(await stockOf(page, 'kirana', 'Potato')).toBe(before);
  await card.getByRole('button', { name: 'Confirm' }).click();
  await expect(card.getByText(/You are about to approve exactly this/)).toBeVisible();
  await card.getByRole('button', { name: 'Yes, record this sale' }).click();

  await expect.poll(async () => (await decisions(page, 'kirana')).find((x) => x.id === d.id)?.status).toBe('confirmed');
  const done = (await decisions(page, 'kirana')).find((x) => x.id === d.id);
  await expect(page.getByText(`Applied as order ${done.applied_order_id}`)).toBeVisible();
  expect(before - (await stockOf(page, 'kirana', 'Potato'))).toBe(1000);

  await nav(page, 'Orders');
  const counterRow = page.getByRole('listitem').filter({ hasText: 'counter' }).filter({ hasText: '₹55.00' }).first();
  await expect(counterRow).toBeVisible();
});

test('4b. the oldest waiting sale is shown as text when the shopkeeper chooses; Kaira never speaks', async ({ page }) => {
  // count every speech-synthesis call: Sunday must never talk at the counter (customers hear it, the mic picks it up)
  await page.addInitScript(() => {
    const w = window as unknown as { __spoken: number };
    w.__spoken = 0;
    if (window.speechSynthesis) window.speechSynthesis.speak = () => { w.__spoken++; };
  });
  await login(page, FOUNDER);
  await runScript(page, ['customer: one kg onions for 45', 'shopkeeper: okay 45']);
  await page.getByRole('button', { name: /Show the oldest one/ }).click();
  await expect(page.getByTestId('sunday-question')).toContainText(/Should I record this sale: .+ at ₹.+ = ₹/);
  await expect(page.getByTestId('sunday-question').getByRole('link', { name: 'Answer in Decisions' })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __spoken: number }).__spoken)).toBe(0);
});

test('5. reject a tomato decision: stock unchanged, status rejected', async ({ page }) => {
  await login(page, FOUNDER);
  await clearActive(page, 'kirana', /tomato/i);
  const before = await stockOf(page, 'kirana', 'Tomato');
  const cid = await runScript(page, ['customer: I need one kg of tomatoes for 30 rupees', 'shopkeeper: It is 40', 'customer: 35?', 'shopkeeper: Okay, 35']);
  const d = await decisionFor(page, cid);
  await page.goto('/b/kirana/decisions');
  const card = page.getByRole('region', { name: 'Waiting for you' }).getByRole('article', { name: /Record sale: 1 kg Tomato.* at ₹35\/kg = ₹35$/ });
  await expect(card).toHaveCount(1);
  await card.getByRole('button', { name: 'Reject' }).click();
  await card.getByRole('button', { name: 'Reject sale' }).click();
  await expect.poll(async () => (await decisions(page, 'kirana')).find((x) => x.id === d.id)?.status).toBe('rejected');
  await expect(page.getByRole('region', { name: 'Waiting for you' }).getByRole('article', { name: /Tomato/ })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'History' }).getByText('Rejected').first()).toBeVisible();
  expect(await stockOf(page, 'kirana', 'Tomato')).toBe(before);
});

test('6. Not now defers the decision and keeps it queued', async ({ page }) => {
  await login(page, FOUNDER);
  await clearActive(page, 'kirana', /tomato/i);
  const cid = await runScript(page, ['customer: I need one kg of tomatoes for 20 rupees', 'shopkeeper: It is 30', 'customer: 25?', 'shopkeeper: Okay, 25']);
  const d = await decisionFor(page, cid);
  await page.goto('/b/kirana/decisions');
  const queue = page.getByRole('region', { name: 'Waiting for you' });
  const card = queue.getByRole('article', { name: /Record sale: 1 kg Tomato.* at ₹25\/kg = ₹25$/ });
  await expect(card).toHaveCount(1);
  await card.getByRole('button', { name: 'Not now' }).click();
  await expect.poll(async () => (await decisions(page, 'kirana')).find((x) => x.id === d.id)?.status).toBe('deferred');
  await expect(card.getByText('Not now', { exact: true })).toBeVisible();
  await expect(card).toHaveCount(1); // still in the queue
  await page.reload();
  await expect(queue.getByRole('article', { name: /Tomato.* at ₹25\/kg/ })).toHaveCount(1);
});

test('7. edit quantity shows new total and stays pending', async ({ page }) => {
  await login(page, FOUNDER);
  await clearActive(page, 'kirana', /potato/i);
  const before = await stockOf(page, 'kirana', 'Potato');
  const cid = await runScript(page, ['customer: I need one kg of potatoes for 40 rupees', 'shopkeeper: It is 50', 'customer: 45?', 'shopkeeper: Okay, 45']);
  const d = await decisionFor(page, cid);
  await page.goto('/b/kirana/decisions');
  const card = page.getByRole('region', { name: 'Waiting for you' }).getByRole('article', { name: /Record sale: 1 kg Potato.* at ₹45\/kg = ₹45$/ });
  await expect(card).toHaveCount(1);
  await card.getByRole('button', { name: 'Edit' }).click();
  await card.getByLabel(/Quantity/).fill('2');
  await expect(card.getByText(/New total: ₹90/)).toBeVisible();
  await card.getByRole('button', { name: 'Save new version' }).click();
  // scoped to the open queue: rejected decisions from earlier runs with the same label are listed in the history
  await expect(page.getByRole('region', { name: 'Waiting for you' }).getByRole('article', { name: /Record sale: 2 kg Potato.* = ₹90$/ })).toHaveCount(1);
  const nd = (await decisions(page, 'kirana')).find((x) => x.id === d.id);
  expect(nd.status).toBe('pending');
  expect(nd.proposal.qty_milli).toBe(2000);
  expect(nd.proposal.total_paise).toBe(9000);
  expect(nd.version).toBeGreaterThan(d.version);
  expect(await stockOf(page, 'kirana', 'Potato')).toBe(before);
  await clearActive(page, 'kirana', /potato/i);
});

test('8. WovenWhale meeting: analyse and memory search', async ({ page }) => {
  await login(page, ANANYA);
  await page.getByRole('link', { name: /WovenWhale/i }).click();
  await nav(page, 'Meetings');
  const title = `E2E sync ${Date.now()}`;
  await page.getByLabel('Title').fill(title);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Create meeting' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await page.getByLabel(/Type lines/).fill([
    "Ananya: We've decided to keep the linen kurta at ₹1,899.",
    "Rohit: I'll confirm the fabric shipment by Friday.",
    'Meera: When does the autumn campaign launch?',
  ].join('\n'));
  await page.getByRole('button', { name: 'Add typed lines' }).click();
  await expect(page.getByText('When does the autumn campaign launch?').first()).toBeVisible();
  await page.getByRole('button', { name: 'Analyse', exact: true }).click();
  const decisionsSec = page.getByRole('region', { name: 'Decisions' });
  await expect(decisionsSec.getByTestId('decision-text').filter({ hasText: /linen kurta/i })).toBeVisible();
  const actions = page.getByRole('region', { name: 'Action items' });
  await expect(actions.getByTestId('action-text').filter({ hasText: /fabric shipment/i })).toBeVisible();
  await expect(actions.getByText('Owner: Rohit')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Open questions' }).getByTestId('question-text').filter({ hasText: /autumn campaign/i })).toBeVisible();

  await nav(page, 'Memory');
  await page.getByLabel('Search conversation memory').fill('linen');
  await page.getByRole('button', { name: 'Search' }).click();
  await expect(page.getByRole('listitem').filter({ hasText: /linen/i }).first()).toBeVisible();
});

test('9. sign out and protected pages redirect to login', async ({ page }) => {
  await login(page, FOUNDER);
  await page.getByRole('link', { name: /Kirana/i }).click();
  await page.getByRole('button', { name: 'Sign out' }).first().click();
  await expect(page).toHaveURL(/\/(login)?$/);
  expect((await page.request.get('/api/auth/me')).status()).toBe(401);
  for (const path of ['/select', '/b/kirana/dashboard', '/b/kirana/decisions']) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login/);
  }
});

test.describe('mobile 375px', () => {
  test.use({ viewport: { width: 375, height: 800 } });
  for (const p of ['counter', 'decisions']) {
    test(`no horizontal page scroll on ${p}`, async ({ page }) => {
      await login(page, FOUNDER);
      await page.goto(`/b/kirana/${p}`);
      await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
      await page.waitForTimeout(800);
      const { sw, cw } = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
      expect(sw).toBeLessThanOrEqual(cw);
    });
  }
});
