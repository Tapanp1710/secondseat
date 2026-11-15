import { expect, test } from '@playwright/test';

// The deterministic fallback demo: synthesized recordings (scripts/make_demo_audio.ps1, gitignored) played through the
// server's real speech recognition via the counter's "Demo recording" panel. Skipped when the recordings were not generated
// or the server has no speech recognition. Synthesized voices, not people.
test('fallback demo: enrol from the recording, play the clear negotiation, get a pending ₹55 decision', async ({ page }) => {
  test.setTimeout(180_000);
  const wav = await page.request.get('/demo/counter_clear.wav');
  test.skip(!wav.ok(), 'demo recordings not generated (scripts/make_demo_audio.ps1)');
  await page.goto('/login');
  await page.getByLabel('Email').fill('founder@demo.sunday.app');
  await page.getByLabel('Password').fill(process.env.E2E_PASSWORD || '');
  await page.getByRole('button', { name: 'Continue' }).click();
  await page.waitForURL(/select/);
  const prov = await (await page.request.get('/api/sunday/live/provider')).json();
  test.skip(!prov.ready, 'no speech recognition on this server');
  const convs = (await (await page.request.get('/api/sunday/b/kirana/conversations?kind=counter')).json()).items as { id: string; status: string }[];
  for (const c of convs.filter((x) => x.status === 'active')) await page.request.post(`/api/sunday/b/kirana/conversations/${c.id}/end`);

  await page.goto('/b/kirana/counter');
  await expect(page.getByText(/Synthesized voices, not a live conversation/)).toBeVisible();
  await page.getByRole('button', { name: 'Enrol shopkeeper from demo recording' }).click();
  await expect(page.getByRole('button', { name: 'Enrol shopkeeper from demo recording' })).toBeEnabled({ timeout: 30_000 });
  await page.getByRole('checkbox').first().check();
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await page.getByRole('button', { name: 'Play clear negotiation' }).click();
  const log = page.getByRole('log', { name: 'Live transcript' });
  await expect(log).toContainText(/potatoes/i, { timeout: 120_000 });
  await expect(log).toContainText(/okay,? 55/i, { timeout: 120_000 });

  const conv = (await (await page.request.get('/api/sunday/b/kirana/conversations?kind=counter')).json()).items[0] as { id: string };
  const full = await (await page.request.get(`/api/sunday/b/kirana/conversations/${conv.id}`)).json();
  const potato = (full.transactions as { product_name: string; state: string; agreed_price_paise: number }[]).find((t) => /potato/i.test(t.product_name));
  expect(potato?.state).toBe('AGREED');
  expect(potato?.agreed_price_paise).toBe(5500);
  const d = (full.decisions as { status: string; proposal: { total_paise: number } }[])[0];
  expect(d.status).toBe('pending');
  expect(d.proposal.total_paise).toBe(5500);
  // the recording is labelled as an uploaded recording, never as live microphone speech
  const origins = new Set((full.utterances as { transcript_origin: string }[]).map((u) => u.transcript_origin));
  expect([...origins]).toEqual(['upload']);
});
