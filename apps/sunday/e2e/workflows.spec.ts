import { test, expect, type Page } from '@playwright/test';
import { existsSync } from 'node:fs';
import { join } from 'node:path';

// End-to-end user workflows in the browser against the real API, plus the UI gaps found in the frontend audit:
// decision evidence never shows "NaN", clarify keeps the sale unrecorded, edit refuses bad input with a reason,
// orders history shows the confirmed counter sale, meeting insights cite their transcript line, alert settings
// never claim to save a value they dropped, switching business never shows the previous business's data, and an
// expired session sends the person to sign-in.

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
async function get<T = any>(page: Page, path: string): Promise<T> {
  const r = await page.request.get(path);
  expect(r.ok(), path).toBeTruthy();
  return r.json();
}
async function clearActive(page: Page, nameRe: RegExp) {
  for (const d of (await get(page, '/api/sunday/b/kirana/decisions?status=all')).items) {
    if (['pending', 'deferred', 'needs_clarification'].includes(d.status) && nameRe.test(d.proposal.product_name)) {
      await page.request.post(`/api/sunday/b/kirana/decisions/${d.id}/reject`, { data: { idempotency_key: key(), reason: 'e2e cleanup' } });
    }
  }
}
async function endActiveCounter(page: Page) {
  for (const c of (await get(page, '/api/sunday/b/kirana/conversations?kind=counter')).items) {
    if (c.status === 'active') await page.request.post(`/api/sunday/b/kirana/conversations/${c.id}/end`);
  }
}
async function negotiate(page: Page, lines: string[]) {
  await endActiveCounter(page);
  await page.goto('/b/kirana/counter');
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await expect(page.getByRole('button', { name: 'End conversation' })).toBeVisible();
  await page.getByLabel(/Scripted lines/).fill(lines.join('\n'));
  await page.getByRole('button', { name: 'Send lines' }).click();
  await expect(page.getByText(`Sent ${lines.length} typed lines.`)).toBeVisible({ timeout: 30_000 });
  await page.getByRole('button', { name: 'End conversation' }).click();
  await expect(page.getByRole('button', { name: 'Start counter conversation' })).toBeVisible({ timeout: 20_000 });
}
const card = (page: Page, re: RegExp) => page.getByRole('article').filter({ has: page.getByRole('heading', { name: re }) }).first();

test.describe.configure({ mode: 'serial' });

test('Kirana workflow: negotiation → clarify → edit (validated) → confirm → stock, revenue, orders history → ask', async ({ page }) => {
  test.setTimeout(150_000);
  await login(page, RAVI);
  await clearActive(page, /onion/i);
  const onion0 = (await get(page, '/api/sunday/b/kirana/products?q=onion')).items[0];
  const sum0 = await get(page, '/api/sunday/b/kirana/summary');
  // ids, not a count: the orders list shows the newest 100, so a count stops growing once the business has 100 orders
  const orders0 = new Set(((await get(page, '/api/sunday/b/kirana/orders')).items as { id: number }[]).map((o) => o.id));

  await negotiate(page, ['customer: I need one kg of onions for 40 rupees', 'shopkeeper: It is 50', 'customer: 45?', 'shopkeeper: Okay, 45']);

  // The counter orb asks for attention only because real decisions are waiting.
  const pending = (await get(page, '/api/sunday/b/kirana/decisions?status=pending')).items.length;
  expect(pending).toBeGreaterThan(0);
  await expect(page.locator('canvas[data-orb-state]')).toHaveAttribute('data-orb-state', 'confirmation');

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Decisions' }).click();
  const c = card(page, /Record sale: 1 kg Onions at ₹45\/kg = ₹45/);
  await expect(c).toBeVisible();
  // evidence is shown with speakers and never with a broken timestamp
  await expect(c.getByText('I need one kg of onions for 40 rupees')).toBeVisible();
  await expect(page.getByText(/NaN/)).toHaveCount(0);

  // clarify: stays unrecorded
  await c.getByRole('button', { name: 'Ask for clarification' }).click();
  await c.getByLabel('What needs clarifying?').fill('Was it red or white onions?');
  await c.getByRole('button', { name: 'Send' }).click();
  await expect(c.getByText('Needs clarification')).toBeVisible();
  expect((await get(page, '/api/sunday/b/kirana/products?q=onion')).items[0].stock_milli).toBe(onion0.stock_milli);

  // edit: bad input is refused with a reason; a valid edit makes a new version
  await c.getByRole('button', { name: 'Edit' }).click();
  const qty = c.getByLabel('Quantity (kg)');
  const save = c.getByRole('button', { name: 'Save new version' });
  for (const [v, msg] of [['', /Enter a quantity/], ['-2', /greater than 0/], ['abc', /greater than 0/], ['5000', /too large/]] as const) {
    await qty.fill(v);
    await expect(c.getByRole('alert')).toHaveText(msg);
    await expect(save).toBeDisabled();
  }
  await qty.fill('2');
  await c.getByLabel('Price per kg (₹)').fill('0');
  await expect(c.getByRole('alert')).toHaveText(/greater than 0/);
  await c.getByLabel('Price per kg (₹)').fill('44');
  await expect(c.getByText(/New total: ₹88/)).toBeVisible();
  await save.click();
  const c2 = card(page, /Record sale: 2 kg Onions at ₹44\/kg = ₹88/);
  await expect(c2).toBeVisible();
  await c2.getByRole('button', { name: 'Confirm' }).click();
  await c2.getByRole('button', { name: 'Yes, record this sale' }).click();
  await expect(card(page, /2 kg Onions at ₹44\/kg = ₹88/).getByText(/Applied as order \d+/)).toBeVisible();

  // stock and revenue move by exactly the confirmed terms
  expect((await get(page, '/api/sunday/b/kirana/products?q=onion')).items[0].stock_milli).toBe(onion0.stock_milli - 2000);
  const sum1 = await get(page, '/api/sunday/b/kirana/summary');
  expect(sum1.revenue_today_paise - sum0.revenue_today_paise).toBe(8800);

  // orders history lists the counter sale with its line
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Orders' }).click();
  const orders = (await get(page, '/api/sunday/b/kirana/orders')).items;
  const added = (orders as { id: number; total_paise: number }[]).filter((o) => !orders0.has(o.id));
  expect(added.map((o) => o.total_paise)).toEqual([8800]); // exactly one new order: this sale
  expect(orders[0].id).toBe(added[0].id);
  const first = page.getByRole('listitem').filter({ hasText: '₹88.00' }).first();
  await expect(first.getByText('counter', { exact: true })).toBeVisible();
  await first.getByRole('button').click();
  await expect(first.getByText(/Onions · 2 kg at ₹44\/kg/)).toBeVisible();
  await expect(first.getByRole('link', { name: 'Confirmed from a decision' })).toBeVisible();

  // ask about it, grounded in the records
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Ask' }).click();
  await page.getByLabel('Your question').fill('How much revenue did I make today?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.locator('canvas[data-orb-state]')).not.toHaveAttribute('data-orb-state', 'error');
  await expect(page.getByText(/Computed from your records|Intent:/).first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Cannot reach|went wrong/)).toHaveCount(0);
});

test('WovenWhale workflow: meeting → upload + typed transcript with speakers/timestamps → insights with evidence → memory → ask', async ({ page }) => {
  test.setTimeout(240_000);
  await login(page, ANANYA);
  await page.goto('/b/wovenwhale/meetings');
  const title = `Workflow sync ${Date.now()}`;
  await page.getByLabel('Title').fill(title);
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Create meeting' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();

  // a recording upload (only when the server has speech recognition and a recording exists: public/demo/*.wav is generated
  // by scripts/make_demo_audio.ps1 and gitignored, so a fresh checkout has none unless NEGOTIATION_WAV points at one)
  const prov = await get(page, '/api/sunday/live/provider');
  const wav = process.env.NEGOTIATION_WAV || join(__dirname, '..', 'public', 'demo', 'counter_clear.wav');
  if (prov.ready && existsSync(wav)) {
    await page.locator('input[type=file]').setInputFiles(wav);
    await expect(page.getByText('Recording').first()).toBeVisible({ timeout: 120_000 });
  }

  await page.getByLabel(/Type lines/).fill([
    'Ananya: We have decided to move the festive launch to the 3rd of October.',
    'Rohit: I will send the revised lookbook to the printer by Thursday.',
    'Meera: Who is booking the photographer?',
  ].join('\n'));
  await page.getByRole('button', { name: 'Add typed lines' }).click();
  const transcript = page.getByRole('log', { name: 'Live transcript' });
  await expect(transcript.getByText('Who is booking the photographer?')).toBeVisible();
  await expect(page.getByLabel(/Type lines/)).toHaveValue('');
  // speakers and timestamps on every line. A typed line has no offset into a recording, so it shows its IST clock time
  // ("3:37:43 am", lib/format.ts evidenceTime / formatClock, unit-tested since ae375d4); a recorded line shows its offset
  // ("1:05"). This spec expected only the offset form, so it failed for typed lines (on 6eb066b too): the spec was wrong.
  await expect(transcript.getByText('Rohit', { exact: true })).toBeVisible();
  await expect(transcript.getByText(/^(?:\d+:\d{2}|\d{1,2}:\d{2}:\d{2}\s?[ap]m)$/i).first()).toBeVisible();

  await page.getByRole('button', { name: 'Analyse', exact: true }).click();
  const dec = page.getByRole('region', { name: 'Decisions' });
  await expect(dec.getByText(/festive launch/i).first()).toBeVisible({ timeout: 30_000 });
  await expect(dec.getByTestId('insight-evidence').first()).toContainText('Said by Ananya');
  const actions = page.getByRole('region', { name: 'Action items' });
  const lookbook = actions.getByRole('listitem').filter({ hasText: /lookbook/i }).first();
  await expect(lookbook.getByText('Owner: Rohit')).toBeVisible();
  await expect(lookbook.getByText(/Due: (?!no date)/)).toBeVisible();
  await expect(lookbook.getByTestId('insight-evidence')).toContainText('revised lookbook');
  await expect(page.getByRole('region', { name: 'Open questions' }).getByText(/photographer/i).first()).toBeVisible();
  await expect(page.getByText(/NaN/)).toHaveCount(0);

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Memory' }).click();
  await page.getByLabel('Search conversation memory').fill('lookbook');
  await page.getByRole('button', { name: 'Search' }).click();
  await expect(page.getByRole('listitem').filter({ hasText: /lookbook/i }).first()).toBeVisible();

  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Ask' }).click();
  await page.getByLabel('Your question').fill('What are the open action items from the last meeting?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page.getByText(/lookbook/i).first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Potatoes|Onions/)).toHaveCount(0);
});

test('alert settings: invalid values are refused with a reason, never reported as saved', async ({ page }) => {
  await login(page, RAVI);
  await page.goto('/b/kirana/operations');
  const f = page.getByLabel('Low stock days cover');
  await expect(f).toBeVisible();
  const before = await f.inputValue();
  await f.fill('0');
  await page.getByRole('button', { name: 'Save settings' }).click();
  await expect(page.getByText(/Not saved\. Low stock days cover: must be between 1 and 60/)).toBeVisible();
  await expect(page.getByText('Alert settings saved.')).toHaveCount(0);
  await f.fill(before || '3');
  await page.getByRole('button', { name: 'Save settings' }).click();
  await expect(page.getByText('Alert settings saved.')).toBeVisible();
});

test('switching business never shows the previous business data', async ({ page }) => {
  await login(page, FOUNDER);
  await page.getByRole('link', { name: /Kirana/i }).click();
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Inventory' }).click();
  await expect(page.getByText('Potatoes').first()).toBeVisible();
  await page.getByRole('link', { name: 'Switch business' }).click(); // the KAIRA wordmark now opens the orb page
  await page.getByRole('link', { name: /WovenWhale/i }).click();
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Inventory' }).click();
  await expect(page).toHaveURL(/wovenwhale\/inventory/);
  await expect(page.getByRole('table')).toBeVisible();
  await expect(page.getByText(/Potatoes|Onions|Basmati/)).toHaveCount(0);
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Orders' }).click();
  await page.waitForLoadState('networkidle');
  // Kirana product names only: "Counter customer" is the generic label of ANY business's counter sale (WovenWhale has its own)
  await expect(page.getByText(/Potatoes|Onions|Basmati/)).toHaveCount(0);
});

test('expired session: the next action sends the person to sign in', async ({ page }) => {
  await login(page, RAVI);
  await page.goto('/b/kirana/ask');
  await expect(page.getByLabel('Your question')).toBeVisible();
  await page.waitForLoadState('networkidle');
  await page.context().clearCookies();
  await page.getByLabel('Your question').fill('What sold best this week?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test('API unreachable: pages say so with a retry instead of an empty screen', async ({ page }) => {
  await login(page, RAVI);
  await page.route('**/api/sunday/b/kirana/orders', (r) => r.abort());
  await page.goto('/b/kirana/orders');
  await expect(page.getByRole('main').getByRole('alert')).toContainText('Cannot reach the Kaira API');
  await page.unroute('**/api/sunday/b/kirana/orders');
  await page.getByRole('button', { name: 'Retry' }).click();
  await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);
});
