import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';

// REAL speech recognition through the browser microphone path: Chromium's fake microphone plays a recording of two
// synthesized voices (SAPI David = customer, SAPI Zira = shopkeeper) into the counter page → AudioWorklet → client VAD gate
// → uploader → API (LIVE_STT_PROVIDER=faster_whisper) → voice match against the enrolled shopkeeper → negotiation.
// Runs only with SUNDAY_REAL_STT=1, NEGOTIATION_WAV=<two-voice recording> and ENROL_WAV=<shopkeeper enrolment recording>.
// Synthesized speech, not a person. Skipped (and reported as skipped) otherwise.
const REAL = process.env.SUNDAY_REAL_STT === '1';
const WAV = process.env.NEGOTIATION_WAV || '';
const ENROL = process.env.ENROL_WAV || '';

test.use({
  permissions: ['microphone'],
  launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${WAV}`] },
});

test('a spoken negotiation is transcribed live and resolves to the agreed price', async ({ page }) => {
  test.skip(!REAL || !WAV || !ENROL, 'needs SUNDAY_REAL_STT=1, NEGOTIATION_WAV and ENROL_WAV with an API running faster_whisper');
  test.setTimeout(180_000);
  await page.goto('/login');
  await page.getByLabel('Email').fill('founder@demo.sunday.app');
  await page.getByLabel('Password').fill(process.env.E2E_PASSWORD || '');
  await page.getByRole('button', { name: 'Continue' }).click();
  await page.waitForURL(/select/);
  // enrol the shopkeeper's voice (16 kHz mono PCM16 after the 44-byte WAV header)
  const pcm = readFileSync(ENROL).subarray(44);
  const e = await page.request.post('/api/sunday/b/kirana/speaker/enrol', { data: pcm, headers: { 'content-type': 'application/octet-stream' } });
  expect(e.ok()).toBeTruthy();
  // close any active counter conversation so the page starts a fresh one
  const convs = (await (await page.request.get('/api/sunday/b/kirana/conversations?kind=counter')).json()).items as { id: string; status: string }[];
  for (const c of convs.filter((x) => x.status === 'active')) await page.request.post(`/api/sunday/b/kirana/conversations/${c.id}/end`);

  await page.goto('/b/kirana/counter');
  await page.getByRole('checkbox').first().check();
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await page.getByRole('button', { name: /Start listening/ }).click();
  await expect(page.getByRole('button', { name: /Stop listening/ })).toBeVisible({ timeout: 20_000 });
  const log = page.getByRole('log', { name: 'Live transcript' });
  await expect(log).toContainText(/potatoes/i, { timeout: 90_000 });
  await expect(log).toContainText(/okay,? 55/i, { timeout: 90_000 });
  await page.getByRole('button', { name: /Stop listening/ }).click();

  const conv = (await (await page.request.get('/api/sunday/b/kirana/conversations?kind=counter')).json()).items[0] as { id: string };
  // The log also shows the in-progress (partial) text, so "Okay, 55" can appear before that line is stored and analysed;
  // wait for the stored conversation to reflect it (seen under load in the final regression), then assert as before.
  const fetchFull = async () => (await (await page.request.get(`/api/sunday/b/kirana/conversations/${conv.id}`)).json());
  await expect.poll(async () => ((await fetchFull()).transactions as { product_name: string; state: string }[])
    .find((t) => /potato/i.test(t.product_name))?.state, { timeout: 30_000 }).toBe('AGREED');
  const full = await fetchFull();
  const origins = new Set((full.utterances as { transcript_origin: string }[]).map((u) => u.transcript_origin));
  expect([...origins]).toEqual(['live_stt']); // real recognition, not the development adapter
  const potato = (full.transactions as { product_name: string; agreed_price_paise: number; state: string }[]).find((t) => /potato/i.test(t.product_name));
  expect(potato?.state).toBe('AGREED');
  expect(potato?.agreed_price_paise).toBe(5500);
  const d = (full.decisions as { status: string; proposal: { unit_price_paise: number } }[]).find((x) => x.proposal.unit_price_paise === 5500);
  expect(d?.status).toBe('pending'); // nothing executes without an explicit confirmation
  console.log('LIVE TRANSCRIPT:\n' + (full.utterances as { speaker_role: string; speaker_confidence: number; text: string }[])
    .map((u) => `[${u.speaker_role} ${u.speaker_confidence}] ${u.text}`).join('\n'));
});
