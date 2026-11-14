import { expect, test, type Page } from '@playwright/test';
import { login } from './helpers';

// Journeys added by the completion run: premise challenges and option comparison, human forecast,
// outcome evaluation, new scenarios, conversation continuity, voice (mocked browser speech) and audit.

test.describe('decision intelligence and accountability', () => {
  test('a contradicted premise is challenged and options are compared', async ({ page }) => {
    await login(page, 'manager');
    await page.goto('/decisions');
    await page.getByLabel('Proposal').fill('Accept 200 units of the Indigo Slub Linen Shirt within 10 days. Kaveri Weaves is always on time.');
    await page.getByRole('button', { name: 'Review proposal' }).click();
    await expect(page.getByTestId('verdict')).toBeVisible({ timeout: 45_000 });
    const ch = page.getByTestId('challenges');
    await expect(ch).toContainText('Kaveri Weaves is always on time');
    await expect(ch.locator('[data-verdict="contradicted"]')).toHaveCount(1);
    const opts = page.getByTestId('options');
    await expect(opts).toBeVisible();
    await expect(opts.locator('[data-recommended="true"]')).toHaveCount(1);
    await expect(page.getByText('Assumptions this analysis makes')).toBeVisible();
    await expect(page.getByTestId('sensitivity')).toContainText('Demand 20% higher');
  });

  test('an executive records a human forecast against a live model forecast', async ({ page }) => {
    await login(page, 'executive');
    const me = (await (await page.request.get('/api/auth/me')).json()).user;
    const list = await (await page.request.get('/api/predictions?origin=live&status=awaiting_outcome&limit=200')).json();
    type P = { id: string; domain: string; model_version: string; entity: { id: string }; target_start: string; target_end: string };
    const items: P[] = list.items;
    let target: P | undefined;
    for (const p of items.filter((x) => !x.model_version.startsWith('human:') && x.domain === 'demand').slice(0, 25)) {
      const same = await (await page.request.get(`/api/predictions?entity_id=${encodeURIComponent(p.entity.id)}&origin=live&limit=200`)).json();
      const taken = (same.items as P[]).some((h) => h.model_version === `human:${me.email}` && h.domain === p.domain
        && h.target_start === p.target_start && h.target_end === p.target_end);
      if (!taken) { target = p; break; }
    }
    test.skip(!target, 'every open live demand forecast already has a human challenge from this account');
    await page.goto(`/predictions/${target!.id}`);
    const form = page.getByTestId('pred-challenge');
    await expect(form).toBeVisible();
    await form.getByLabel('Your forecast (units)').fill('42');
    await form.getByLabel('Rationale').fill('Festival orders from two wholesale buyers (e2e).');
    await form.getByRole('button', { name: 'Record my forecast' }).click();
    await expect(page).not.toHaveURL(new RegExp(target!.id));
    await expect(page.getByTestId('pred-what')).toContainText('human:');
  });

  test('an evaluated prediction shows its actual outcome and score', async ({ page }) => {
    await login(page, 'analyst');
    await page.goto('/predictions');
    await page.getByLabel('Status').selectOption('evaluated');
    const row = page.getByTestId('prediction-row').first();
    await expect(row).toBeVisible();
    await row.getByRole('link').click();
    await expect(page.getByTestId('pred-outcome')).toBeVisible();
    await expect(page.getByTestId('pred-hash')).toBeVisible();
  });

  test('the scorecard includes the revenue domain with an honest verdict', async ({ page }) => {
    await login(page, 'analyst');
    await page.goto('/predictions');
    await expect(page.getByTestId('domain-revenue')).toBeVisible();
    await expect(page.getByTestId('assessment-revenue')).toHaveAttribute('data-verdict', /model_better|baseline_better|no_material_difference|insufficient_data/);
  });
});

test.describe('scenarios', () => {
  test('supplier outage and price change run as hypothetical scenarios', async ({ page }) => {
    await login(page, 'analyst');
    await page.goto('/scenarios');
    await page.getByLabel('Scenario type').selectOption('supplier_outage');
    await page.getByLabel('Supplier unavailable for (days)').fill('14');
    await page.getByRole('button', { name: 'Run scenario' }).click();
    const res = page.getByTestId('scenario-result');
    await expect(res).toBeVisible({ timeout: 60_000 });
    await expect(res).toContainText('Supplier Outage');
    await expect(res.getByTestId('hypothetical-label')).toContainText('HYPOTHETICAL');
    await page.getByLabel('Scenario type').selectOption('price_change');
    await page.getByRole('button', { name: 'Run scenario' }).click();
    await expect(page.getByTestId('scenario-result')).toContainText('Price Change', { timeout: 45_000 });
    await expect(page.getByTestId('fingerprint')).toBeVisible();
  });
});

test.describe('assistant continuity', () => {
  test('a conversation is listed, resumed, and an answer saved to memory', async ({ page }) => {
    await login(page, 'analyst');
    await page.goto('/assistant');
    const tag = Date.now().toString(36);
    const q = `Which supplier is least reliable? ref ${tag}`;
    await page.getByLabel('Message').fill(q);
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByTestId('msg-assistant').first()).toBeVisible({ timeout: 60_000 });
    const convs = page.getByTestId('conversations');
    await expect(convs).toContainText(`ref ${tag}`);
    await page.getByTestId('new-conversation').click();
    await expect(page.getByTestId('msg-assistant')).toHaveCount(0);
    await convs.getByRole('button', { name: new RegExp(`ref ${tag}`) }).click();
    await expect(page.getByTestId('msg-user').first()).toContainText(q);
    await page.getByTestId('remember').first().click();
    await expect(page.getByText(/Saved to memory as an inferred note|Already in memory/)).toBeVisible();
  });
});

async function mockSpeech(page: Page, mode: 'transcript' | 'denied') {
  await page.addInitScript((m) => {
    // No real microphone in CI: force the browser-recognition path and script its events.
    Object.defineProperty(navigator, 'mediaDevices', { value: undefined, configurable: true });
    class FakeRec {
      lang = 'en-IN'; interimResults = true; continuous = false;
      onresult: ((e: unknown) => void) | null = null; onerror: ((e: unknown) => void) | null = null; onend: (() => void) | null = null;
      start() {
        setTimeout(() => {
          if (m === 'denied') { this.onerror?.({ error: 'not-allowed' }); this.onend?.(); return; }
          const r = [{ transcript: 'What are our biggest operational risks right now?' }] as unknown as { isFinal: boolean };
          (r as { isFinal: boolean }).isFinal = true;
          this.onresult?.({ resultIndex: 0, results: [r] });
        }, 150);
      }
      stop() { setTimeout(() => this.onend?.(), 50); }
      abort() { /* noop */ }
    }
    (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = FakeRec;
  }, mode);
}

test.describe('voice', () => {
  test('speech is transcribed and answered by the same assistant', async ({ page }) => {
    await mockSpeech(page, 'transcript');
    await login(page, 'analyst');
    await page.goto('/voice');
    const mic = page.getByTestId('mic-button');
    await expect(mic).toBeEnabled();
    await mic.click();
    await expect(mic).toHaveAttribute('data-state', 'listening');
    await expect(page.getByTestId('transcript')).toContainText('biggest operational risks');
    await mic.click(); // finish speaking
    await expect(page.getByTestId('msg-assistant').first()).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId('msg-user').first()).toContainText('biggest operational risks');
  });

  test('a denied microphone shows a clear error and typing still works', async ({ page }) => {
    await mockSpeech(page, 'denied');
    await login(page, 'analyst');
    await page.goto('/voice');
    await page.getByTestId('mic-button').click();
    await expect(page.getByTestId('voice-error')).toContainText('Microphone permission was denied');
    await page.getByLabel('Message').fill('How is revenue trending?');
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByTestId('msg-assistant').first()).toBeVisible({ timeout: 60_000 });
  });
});

test.describe('audit history', () => {
  test('executives can review the audit trail and tool calls', async ({ page }) => {
    await login(page, 'executive');
    await page.goto('/admin');
    await expect(page.getByTestId('audit')).toBeVisible();
    await expect(page.getByTestId('audit')).toContainText('auth.login');
    await expect(page.getByTestId('tool-calls')).toBeVisible();
    await page.getByLabel('Filter (actor, action, target, tool…)').fill('auth.login');
    await expect(page.getByTestId('audit')).toContainText('auth.login');
  });
});

test.describe('responsive layout', () => {
  for (const [name, width, height] of [['phone', 390, 844], ['tablet', 820, 1180]] as const) {
    test(`key pages have no horizontal overflow on a ${name} viewport`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await login(page, 'executive');
      for (const path of ['/', '/alerts', '/decisions', '/memory', '/predictions', '/scenarios', '/assistant', '/operations', '/admin']) {
        await page.goto(path);
        await page.waitForLoadState('networkidle');
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `${path} overflows by ${overflow}px at ${width}px`).toBeLessThanOrEqual(1);
      }
    });
  }
});

test.describe('general decisions', () => {
  test('a hiring decision cites records, labels their basis and lists what is missing', async ({ page }) => {
    await login(page, 'manager');
    await page.goto('/decisions');
    await page.getByLabel('Proposal').fill('Should we hire two more people in Customer Experience?');
    await page.getByRole('button', { name: 'Review proposal' }).click();
    await expect(page.getByTestId('decision-category')).toContainText('Hiring', { timeout: 45_000 });
    await expect(page.locator('[data-basis="record"]').first()).toBeVisible();
    await expect(page.getByText('Missing information')).toBeVisible();
  });
});
