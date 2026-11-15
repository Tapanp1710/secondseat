import { writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

// Live meeting capture through the real browser audio path: Chromium's fake media device plays a WAV file into
// getUserMedia → AudioWorklet → 16 kHz resampler → ordered chunk uploader → API → segmenter → STT provider → pipeline.
//
// Which STT provider runs is decided by the API server under test (LIVE_STT_PROVIDER):
//   dev_fixture     the default for these tests. Words come from a fixed script (NOT speech recognition); the UI must say so.
//   faster_whisper  set LIVE_E2E_REAL_STT=1 and LIVE_AUDIO_WAV=<a speech recording>; the real-STT test then checks that
//                   recognised words from the recording appear. It is skipped otherwise and must be reported as skipped.
// No physical microphone is involved in any of these tests.

function speechLikeWav(): string {
  // Deterministic speech-like bursts (voiced harmonics with ~4 Hz syllable modulation) separated by silence, 16 kHz mono.
  const rate = 16000;
  const parts: number[] = [];
  const silence = (ms: number) => { for (let i = 0; i < (rate * ms) / 1000; i++) parts.push(0); };
  const burst = (ms: number, f0: number) => {
    const n = (rate * ms) / 1000;
    for (let i = 0; i < n; i++) {
      const t = i / rate;
      let v = 0;
      for (let k = 1; k <= 8; k++) v += Math.sin(2 * Math.PI * f0 * k * t) / k;
      const env = Math.min(1, i / 400, (n - i) / 400) * (0.55 + 0.45 * Math.sin(2 * Math.PI * 4 * t));
      parts.push(v * env * 0.25);
    }
  };
  silence(1000);
  for (let u = 0; u < 6; u++) { burst(1800, 140 + 20 * u); silence(1400); }
  const data = Buffer.alloc(parts.length * 2);
  parts.forEach((v, i) => data.writeInt16LE(Math.max(-32768, Math.min(32767, Math.round(v * 32767))), i * 2));
  const h = Buffer.alloc(44);
  h.write('RIFF', 0); h.writeUInt32LE(36 + data.length, 4); h.write('WAVE', 8); h.write('fmt ', 12); h.writeUInt32LE(16, 16);
  h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(rate, 24); h.writeUInt32LE(rate * 2, 28); h.writeUInt16LE(2, 32);
  h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(data.length, 40);
  const file = join(tmpdir(), 'secondseat-live-e2e.wav');
  writeFileSync(file, Buffer.concat([h, data]));
  return file;
}

const WAV = process.env.LIVE_AUDIO_WAV || speechLikeWav();
const REAL = process.env.LIVE_E2E_REAL_STT === '1';

test.use({
  permissions: ['microphone'],
  launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${WAV}`] },
});

async function loginAs(page: Page, email: string) {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('user-name')).toBeVisible();
}

async function newMeeting(page: Page, body: Record<string, unknown>) {
  const res = await page.request.post('/api/meetings', {
    data: { title: `Live ${Date.now()}`, consent_confirmed: true, project_id: 3, participants: [{ employee_id: 5 }], mode: 'internal', ...body },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()) as { id: string };
}

test.describe('live meeting capture', () => {
  test('development adapter: consent gate, capture indicator, live transcript, pause/resume/stop, mapping and confirmation', async ({ page }) => {
    test.skip(REAL, 'this run uses real STT; the scripted assertions do not apply');
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    const m = await newMeeting(page, {});
    await page.goto(`/meetings/${m.id}`);
    const live = page.getByTestId('live-capture');
    await expect(live).toBeVisible();
    await expect(live.getByTestId('dev-provider-banner')).toContainText('NOT recognised from your audio');

    // consent is explicit: Start stays disabled until it is ticked
    await expect(live.getByTestId('live-start')).toBeDisabled();
    await expect(live.getByTestId('live-blocker')).toContainText('agreed');
    await live.getByText(/Shared room microphone/).click();
    await live.getByTestId('live-consent').check();
    await expect(live.getByTestId('live-start')).toBeEnabled();
    await live.getByTestId('live-start').click();

    const status = live.getByTestId('live-status');
    await expect(status).toHaveAttribute('data-state', 'live');
    await expect(status).toContainText('Capturing audio · microphone');
    await expect(live.getByTestId('live-level')).toBeVisible();

    // finals arrive from the server through the full pipeline; each development line is labelled as such
    const finals = live.getByTestId('live-final');
    await expect(finals.first()).toContainText("Let's go through the Coastal order status", { timeout: 30_000 });
    await expect(finals.first()).toContainText('Unknown speaker');
    await expect(finals.first()).toContainText('Development transcript');
    await expect(finals.nth(1)).toContainText("I'll send Coastal the revised pick list by Friday.", { timeout: 30_000 });

    // pause: nothing is captured, then resume. The pause reaches the server at once but its answer is held for 1.5 s,
    // so any audio the page still sends in that window arrives at an already paused stream (review finding 2).
    await page.route('**/live/streams/*/pause', async (r) => { const resp = await r.fetch(); await new Promise((x) => setTimeout(x, 1500)); await r.fulfill({ response: resp }); });
    await live.getByTestId('live-pause').click();
    await expect(status).toHaveAttribute('data-state', 'paused');
    await expect(status).toContainText('Paused: nothing is captured');
    await live.getByTestId('live-resume').click();
    await expect(status).toHaveAttribute('data-state', 'live');
    await expect(live.getByTestId('live-level')).toBeVisible();  // the microphone was not torn down by a racing chunk
    // after resuming, new speech is still captured and transcribed (the test audio keeps playing)
    const before = await finals.count();
    await expect.poll(() => finals.count(), { timeout: 30_000 }).toBeGreaterThan(before);
    await expect(status).toHaveAttribute('data-state', 'live');

    await live.getByTestId('live-stop').click();
    await expect(status).toHaveAttribute('data-state', 'stopped', { timeout: 30_000 });
    await expect(live.getByTestId('live-level')).toHaveCount(0);

    // the meeting transcript shows provenance; the organiser says who spoke
    await page.getByRole('button', { name: 'Refresh' }).click();
    const turns = page.getByTestId('transcript-turn');
    const commit = turns.filter({ hasText: 'revised pick list' }).first();
    await expect(commit.getByTestId('turn-origin')).toContainText('Development transcript');
    await expect(commit.getByTestId('attribution-source')).toContainText('Unknown speaker');
    const caps = page.getByTestId('capture');
    const cap = caps.filter({ hasText: 'revised pick list' }).first();
    await expect(cap).toContainText('Proposed');
    await expect(cap).toContainText('no verified owner');
    const opt = commit.locator('[data-testid="map-speaker"] option', { hasText: 'Priya Nambiar' });
    await commit.getByTestId('map-speaker').selectOption((await opt.getAttribute('value')) ?? '');
    await expect(commit).toContainText('Priya Nambiar');
    await expect(commit.getByTestId('attribution-source')).toContainText('confirmed by the organiser');
    await expect(cap).toContainText('Owner: Priya Nambiar');
    // nothing becomes a record until the organiser confirms
    await cap.getByRole('button', { name: 'Confirm' }).click();
    await expect(cap).toContainText('Confirmed');
    await expect(cap).toContainText('Recorded as commitments');
  });

  test('without server transcription, live capture fails closed', async ({ page }) => {
    await page.route('**/api/meetings/live/capabilities', (r) => r.fulfill({
      json: { server_transcription: { provider: 'none', kind: null, ready: false, detail: 'Live transcription is not configured on this server.' },
        audio_format: { encoding: 'pcm_s16le', sample_rate: 16000, channels: 1 }, chunk_ms: 500, max_chunk_bytes: 64000, retention: '', max_streams: 2,
        sources: [] },
    }));
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    const m = await newMeeting(page, {});
    await page.goto(`/meetings/${m.id}`);
    const live = page.getByTestId('live-capture');
    await expect(live.getByTestId('live-unavailable')).toContainText('Nothing is captured');
    await live.getByTestId('live-consent').check({ force: true }).catch(() => {});
    await expect(live.getByTestId('live-start')).toBeDisabled();
    // the composer (typing) remains available
    await expect(page.getByTestId('meeting-composer')).toBeVisible();
  });

  test('tab audio needs the user to share a tab with audio; nothing starts otherwise', async ({ page }) => {
    test.skip(REAL, 'not relevant to the real-STT run');
    await page.addInitScript(() => {
      // what Chrome returns when the user shares a tab but leaves "Share tab audio" unticked: video only
      navigator.mediaDevices.getDisplayMedia = async () => {
        const c = document.createElement('canvas');
        return (c as HTMLCanvasElement & { captureStream: () => MediaStream }).captureStream();
      };
    });
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    const m = await newMeeting(page, { mode: 'client', client_id: 1, participants: [{ display_name: 'Coastal buyer', external: true }] });
    await page.goto(`/meetings/${m.id}`);
    const live = page.getByTestId('live-capture');
    await live.getByText(/A browser tab’s audio/).click();
    await expect(live.getByTestId('tab-audio-note')).toContainText('Share tab audio');
    await live.getByTestId('live-consent').check();
    await live.getByTestId('live-start').click();
    await expect(live.getByTestId('live-status')).toHaveAttribute('data-state', 'error');
    await expect(live.getByTestId('live-detail')).toContainText('No tab audio was shared');
    const streams = await page.request.get(`/api/meetings/${m.id}/live/streams`);
    expect((await streams.json()).items).toEqual([]);  // the server never started a stream
    // client meeting: nothing is ever said to the meeting
    await expect(page.getByTestId('meeting-shared')).toContainText('Nothing is said to the meeting');
  });

  test('closing the tab mid-capture stops the stream on the server', async ({ page }) => {
    test.skip(REAL, 'not relevant to the real-STT run');
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    const m = await newMeeting(page, {});
    await page.goto('/meetings/' + m.id);
    const live = page.getByTestId('live-capture');
    await live.getByTestId('live-consent').check();
    await live.getByTestId('live-start').click();
    await expect(live.getByTestId('live-status')).toHaveAttribute('data-state', 'live');
    const ctx = page.context();
    await page.close({ runBeforeUnload: true });
    const other = await ctx.newPage();
    await expect.poll(async () => {
      const items = (await (await other.request.get('/api/meetings/' + m.id + '/live/streams')).json()).items as { state: string; stop_reason: string }[];
      return items.map((x) => x.state + ':' + x.stop_reason).join(',');
    }, { timeout: 10_000 }).toBe('stopped:organiser');
  });

  test('a server restart mid-capture is reported and capture stops (no silent loss)', async ({ page }) => {
    test.skip(REAL, 'not relevant to the real-STT run');
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    const m = await newMeeting(page, {});
    await page.goto(`/meetings/${m.id}`);
    const live = page.getByTestId('live-capture');
    await live.getByTestId('live-consent').check();
    await live.getByTestId('live-start').click();
    const status = live.getByTestId('live-status');
    await expect(status).toHaveAttribute('data-state', 'live');
    await expect(live.getByTestId('live-final').first()).toBeVisible({ timeout: 30_000 });
    // from now on the server behaves as after a process restart: the stream is unknown to it
    const lost = { status: 409, json: { error: { code: 'stream_lost', message: 'This capture stream is no longer running (the server restarted). Start a new capture.' } } };
    await page.route('**/live/streams/*/chunks*', (r) => r.fulfill(lost));
    await page.route('**/live/streams/*/events*', (r) => r.fulfill(lost));
    await expect(status).toHaveAttribute('data-state', /error|stopped/, { timeout: 15_000 });
    await expect(live.getByTestId('live-detail')).toContainText('The server restarted. Start a new capture.');
    await expect(live.getByTestId('live-level')).toHaveCount(0);  // the microphone is released
  });

  test('real local speech-to-text transcribes a recording through the browser path', async ({ page }) => {
    test.skip(!REAL, 'set LIVE_E2E_REAL_STT=1 with an API running LIVE_STT_PROVIDER=faster_whisper and LIVE_AUDIO_WAV=<speech wav>');
    test.setTimeout(180_000);
    await loginAs(page, 'rohan.mehta@demo.secondseat.app');
    const m = await newMeeting(page, {});
    await page.goto(`/meetings/${m.id}`);
    const live = page.getByTestId('live-capture');
    await expect(live.getByTestId('dev-provider-banner')).toHaveCount(0);
    await live.getByText(/Only I can be heard/).click();
    await live.getByTestId('live-consent').check();
    await live.getByTestId('live-start').click();
    await expect(live.getByTestId('live-status')).toHaveAttribute('data-state', 'live');
    const finals = live.getByTestId('live-final');
    await expect(finals.filter({ hasText: /warehouse stock confirmation/i }).first()).toBeVisible({ timeout: 90_000 });
    await expect(finals.filter({ hasText: /revised pick list/i }).first()).toBeVisible({ timeout: 90_000 });
    await live.getByTestId('live-stop').click();
    await expect(live.getByTestId('live-status')).toHaveAttribute('data-state', 'stopped', { timeout: 60_000 });
    await page.getByRole('button', { name: 'Refresh' }).click();
    const turn = page.getByTestId('transcript-turn').filter({ hasText: /warehouse stock confirmation/i }).first();
    await expect(turn.getByTestId('turn-origin')).toContainText('Live transcription');
    // the analyser ran on recognised speech: the task record contradicts "done"
    await expect(page.getByTestId('insight').filter({ hasText: /recorded as .*not done/i }).first()).toBeVisible();
  });
});
