import { expect, test, type Page } from '@playwright/test';

// KAIRA voice agent page. Headless Chrome has no microphone, so the lines go through the agent's "type a line" box, the
// same path every recognised line takes. Checks: the agreed sale is recorded on its own (no confirmation), stock and the
// order change once, KAIRA speaks (the server voice is requested), and "Hey Kaira, ..." is answered.

const PASSWORD = process.env.E2E_PASSWORD || '';
const LINES = ['ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?', 'కిలో 40 రూపాయలు.', '3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.', 'సరే, 38.'];

async function login(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Email').fill('ravi.kirana@demo.sunday.app');
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
  await page.getByRole('link', { name: /Kirana/ }).first().click();
  await expect(page).toHaveURL(/\/b\/kirana\/kaira$/);
}

async function potatoes(page: Page): Promise<number> {
  const r = await page.request.get('/api/sunday/b/kirana/products');
  return (await r.json()).items.find((p: { name: string }) => p.name === 'Potatoes').stock_milli;
}

test('the agent records an agreed counter sale on its own, says so, and answers "Hey Kaira"', async ({ page }) => {
  test.setTimeout(120_000);
  await login(page);
  const speakCalls: string[] = [];
  page.on('request', (r) => { if (r.url().endsWith('/speak')) speakCalls.push(r.postData() || ''); });
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Agent', exact: true }).click();
  await expect(page).toHaveURL(/\/b\/kirana\/agent$/);
  const before = await potatoes(page);

  const box = page.getByLabel('Type a line');
  for (const l of LINES) {
    await box.fill(l);
    await page.getByRole('button', { name: 'Add', exact: true }).click();
    await expect(page.getByTestId('agent-log').getByText(l, { exact: true })).toBeVisible({ timeout: 30_000 });
  }
  const sale = page.getByTestId('agent-log').locator('[data-kind="sale"]').first();
  await expect(sale).toContainText('Potatoes 4 kg at ₹38/kg = ₹152', { timeout: 30_000 });
  await expect(page.getByTestId('agent-log').locator('[data-kind="kaira"]').first()).toContainText('Recorded', { timeout: 30_000 });
  expect(await potatoes(page)).toBe(before - 4000);
  expect(speakCalls.some((b) => b.includes('Recorded'))).toBe(true);

  await box.fill('Hey Kaira, how much did I sell today?');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByTestId('agent-log').locator('[data-kind="answer"]').first()).toContainText(/Today .*₹/, { timeout: 30_000 });
  await expect(page.getByTestId('agent-log').locator('[data-kind="kaira"]').first()).toContainText(/rupees from/, { timeout: 30_000 });
});

test('an unclear deal is not recorded; KAIRA asks aloud instead', async ({ page }) => {
  test.setTimeout(90_000);
  await login(page);
  await page.goto('/b/kirana/agent');
  const box = page.getByLabel('Type a line');
  for (const l of ['2 soap dijiye', '35 rupaye each']) {
    await box.fill(l);
    await page.getByRole('button', { name: 'Add', exact: true }).click();
    await expect(page.getByTestId('agent-log').getByText(l, { exact: true })).toBeVisible({ timeout: 30_000 });
  }
  await expect(page.getByTestId('agent-log').locator('[data-kind="ask"]').first()).toContainText(/Soap.*price/, { timeout: 45_000 });
  await expect(page.getByTestId('agent-log').locator('[data-kind="sale"]')).toHaveCount(0);
});
