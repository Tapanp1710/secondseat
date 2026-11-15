import { writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

// Counter failure modes in the browser: microphone permission denied, speech recognition unavailable on the server,
// and the network dropping chunk uploads mid-capture. The fake microphone plays a deterministic speech-like signal.

function speechLikeWav(): string {
  const rate = 16000; const out: number[] = [];
  const add = (ms: number, on: boolean) => {
    const n = (rate * ms) / 1000;
    for (let i = 0; i < n; i++) {
      const t = i / rate; let v = 0;
      if (on) for (let k = 1; k <= 8; k++) v += Math.sin(2 * Math.PI * 150 * k * t) / k;
      out.push(on ? v * (0.55 + 0.45 * Math.sin(2 * Math.PI * 4 * t)) * 0.25 : 0);
    }
  };
  add(600, false); for (let u = 0; u < 10; u++) { add(1500, true); add(900, false); }
  const data = Buffer.alloc(out.length * 2);
  out.forEach((v, i) => data.writeInt16LE(Math.round(Math.max(-1, Math.min(1, v)) * 32767), i * 2));
  const h = Buffer.alloc(44);
  h.write('RIFF', 0); h.writeUInt32LE(36 + data.length, 4); h.write('WAVE', 8); h.write('fmt ', 12); h.writeUInt32LE(16, 16);
  h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(rate, 24); h.writeUInt32LE(rate * 2, 28); h.writeUInt16LE(2, 32);
  h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(data.length, 40);
  const f = join(tmpdir(), 'sunday-failure-modes.wav');
  writeFileSync(f, Buffer.concat([h, data]));
  return f;
}
const WAV = speechLikeWav();

async function login(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Email').fill('founder@demo.sunday.app');
  await page.getByLabel('Password').fill(process.env.E2E_PASSWORD || '');
  await page.getByRole('button', { name: 'Continue' }).click();
  await page.waitForURL(/select/);
  const convs = (await (await page.request.get('/api/sunday/b/kirana/conversations?kind=counter')).json()).items as { id: string; status: string }[];
  for (const c of convs.filter((x) => x.status === 'active')) await page.request.post(`/api/sunday/b/kirana/conversations/${c.id}/end`);
  await page.goto('/b/kirana/counter');
  await page.getByRole('checkbox').first().check();
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await expect(page.getByRole('button', { name: /Start listening/ })).toBeVisible();
}

test.use({ permissions: ['microphone'], launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${WAV}`] } });

test('speech recognition unavailable on the server: refused clearly, nothing captured', async ({ page }) => {
  await login(page);
  await page.route('**/api/sunday/b/kirana/conversations/*/live', (r) => r.fulfill({
    status: 503, json: { error: { code: 'stt_unavailable', message: 'Speech recognition is not available on this server. Use the scripted input instead.' } },
  }));
  await page.getByRole('button', { name: /Start listening/ }).click();
  await expect(page.getByText(/Speech recognition is not available on this server/)).toBeVisible();
  await expect(page.getByRole('button', { name: /Stop listening/ })).toHaveCount(0);
});

test('network loss during capture: the page says it is retrying, then recovers', async ({ page }) => {
  await login(page);
  await page.getByRole('button', { name: /Start listening/ }).click();
  await expect(page.getByRole('button', { name: /Stop listening/ })).toBeVisible({ timeout: 20_000 });
  await page.route('**/live/*/chunks*', (r) => r.abort('internetdisconnected'));
  await expect(page.getByText(/Connection lost, retrying/)).toBeVisible({ timeout: 20_000 });
  await page.unroute('**/live/*/chunks*');
  await expect(page.getByText(/Connection lost, retrying/)).toHaveCount(0, { timeout: 30_000 });
  await expect(page.getByRole('button', { name: /Stop listening/ })).toBeVisible(); // still capturing
  await page.getByRole('button', { name: /Stop listening/ }).click();
});
