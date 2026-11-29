import { expect, test, type Page } from '@playwright/test';
import { ORB_STATUS_TEXT } from '../lib/orbState';

// Round 10 orb + microphone lifecycle in a real browser against the real API and database. The microphone and the
// browser speech service are MOCKED here (headless browsers have neither): these tests prove the UI lifecycle and resource
// release, NOT that a physical microphone or a speech service works. Every test title says "(mocked mic)" where mocks matter.

const PASSWORD = process.env.E2E_PASSWORD || '';
const RAVI = 'ravi.kirana@demo.sunday.app';

const MOCKS = () => {
  const w = window as any;
  w.__mockMedia = { calls: 0, stopped: 0, live: 0, contextsClosed: 0, amplitude: 0.2 };
  w.__mockSpeech = { instances: [] as any[] };
  class MockTrack { readyState = 'live'; onended: any = null; private l = new Set<any>();
    constructor() { w.__mockMedia.live++; }
    stop() { if (this.readyState !== 'ended') { this.readyState = 'ended'; w.__mockMedia.stopped++; w.__mockMedia.live--; } }
    addEventListener(_: string, f: any) { this.l.add(f); } removeEventListener(_: string, f: any) { this.l.delete(f); } }
  class MockStream { tracks = [new MockTrack()]; getTracks() { return this.tracks; } getAudioTracks() { return this.tracks; } }
  if (!navigator.mediaDevices) (navigator as any).mediaDevices = {};
  (navigator.mediaDevices as any).getUserMedia = async () => { w.__mockMedia.calls++; return new MockStream(); };
  class MockAnalyser { fftSize = 512; connect() {} disconnect() {}
    getFloatTimeDomainData(a: Float32Array) { for (let i = 0; i < a.length; i++) a[i] = Math.sin(i / 3) * w.__mockMedia.amplitude; } }
  class MockAudioContext { state = 'running'; createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
    createAnalyser() { return new MockAnalyser(); } async close() { this.state = 'closed'; w.__mockMedia.contextsClosed++; } async resume() {} }
  w.AudioContext = MockAudioContext; w.webkitAudioContext = MockAudioContext;
  class MockSpeechRecognition { lang = ''; continuous = false; interimResults = false; maxAlternatives = 1;
    onresult: any = null; onerror: any = null; onend: any = null; onaudiostart: any = null; onstart: any = null; started = false;
    constructor() { w.__mockSpeech.instances.push(this); }
    start() { this.started = true; } // the test decides when audio "starts" (permission granted) or an error fires
    stop() { this.started = false; setTimeout(() => this.onend?.(), 10); }
    abort() { this.started = false; setTimeout(() => this.onend?.(), 10); }
    audiostart() { this.onaudiostart?.(); }
    say(text: string, final: boolean) {
      const r: any = [{ transcript: text }]; r.isFinal = final;
      this.onresult?.({ resultIndex: 0, results: [r] });
    }
    fail(code: string) { this.onerror?.({ error: code }); this.started = false; setTimeout(() => this.onend?.(), 10); } }
  w.SpeechRecognition = MockSpeechRecognition; w.webkitSpeechRecognition = MockSpeechRecognition;
};
const rec = (page: Page) => page.evaluate(() => (window as any).__mockSpeech.instances.length);
const media = (page: Page) => page.evaluate(() => ({ ...(window as any).__mockMedia }));
const speech = (page: Page, js: string) => page.evaluate(js);
const orb = (page: Page) => page.locator('canvas[data-orb-state]').first();
const status = (page: Page) => page.getByTestId('orb-status').first();

async function login(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(RAVI);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}
async function openCounter(page: Page) {
  await page.goto('/b/kirana/counter');
  const endOld = page.getByRole('button', { name: 'End conversation' });
  const consent = page.getByRole('checkbox').first();
  await expect(consent.or(endOld)).toBeVisible({ timeout: 30_000 });
  if (await endOld.isVisible()) { await endOld.click(); await expect(consent).toBeVisible({ timeout: 30_000 }); }
}
async function startConversation(page: Page) {
  await page.getByRole('checkbox').first().check();
  await page.getByRole('button', { name: 'Start counter conversation' }).click();
  await expect(page.getByTestId('voice-line')).toBeVisible();
}

test.beforeEach(async ({ page }) => { await page.addInitScript(MOCKS); await login(page); });

test('no microphone on page load; the orb shows only real state and its status agrees (mocked mic)', async ({ page }) => {
  await openCounter(page);
  // idle, unless real decisions are waiting on the server (other specs may leave some): then "awaiting approval"
  const pendingNow = (await (await page.request.get('/api/sunday/b/kirana/decisions?status=pending')).json()).items.length;
  const want = pendingNow > 0 ? 'confirmation' : 'idle';
  await expect(orb(page)).toHaveAttribute('data-orb-state', want);
  await expect(status(page)).toHaveText(ORB_STATUS_TEXT[want]);
  await startConversation(page);
  await page.waitForTimeout(800);
  expect((await media(page)).calls).toBe(0);
  expect(await rec(page)).toBe(0);
  await expect(page.getByTestId('mic-indicator')).toHaveCount(0);
});

test('Speak → permission → listening with one meter stream; pause releases; resume; stop releases (mocked mic)', async ({ page }) => {
  await openCounter(page); await startConversation(page);
  await page.getByRole('button', { name: 'Speak this line' }).click();
  await expect(orb(page)).toHaveAttribute('data-orb-state', 'requesting_permission');
  await expect(status(page)).toHaveText(ORB_STATUS_TEXT.requesting_permission);
  expect((await media(page)).calls).toBe(0); // meter waits for the recogniser's audio start
  await speech(page, 'window.__mockSpeech.instances.at(-1).audiostart()');
  await expect(orb(page)).toHaveAttribute('data-orb-state', 'listening');
  await expect(status(page)).toHaveText(ORB_STATUS_TEXT.listening);
  await expect(page.getByTestId('mic-indicator')).toContainText(/Microphone on\s+\d\d:\d\d/);
  await expect.poll(async () => (await media(page)).calls).toBe(1);
  await speech(page, 'window.__mockSpeech.instances.at(-1).say("aloo teen kilo", true)');
  await expect(page.locator('#voice-line-text')).toHaveValue(/aloo teen kilo/);
  await page.getByRole('button', { name: 'Pause the microphone' }).click();
  await expect(orb(page)).toHaveAttribute('data-orb-state', 'paused');
  await expect(page.getByTestId('mic-indicator')).toHaveCount(0);
  await expect.poll(async () => (await media(page)).live).toBe(0);
  await expect.poll(async () => (await media(page)).contextsClosed).toBeGreaterThanOrEqual(1);
  await page.getByRole('button', { name: 'Resume the microphone' }).click();
  await speech(page, 'window.__mockSpeech.instances.at(-1).audiostart()');
  await expect(orb(page)).toHaveAttribute('data-orb-state', 'listening');
  await speech(page, 'window.__mockSpeech.instances.at(-1).say("nahi chaar kilo", true)');
  await expect(page.locator('#voice-line-text')).toHaveValue(/aloo teen kilo.*nahi chaar kilo/);
  await page.getByRole('button', { name: 'Stop the microphone' }).click();
  await expect(orb(page)).not.toHaveAttribute('data-orb-state', 'listening');
  await expect.poll(async () => (await media(page)).live).toBe(0);
});

test('permission denied: clear state, typing and Add still work, one line added once (mocked mic)', async ({ page }) => {
  await openCounter(page); await startConversation(page);
  await page.getByRole('button', { name: 'Speak this line' }).click();
  await speech(page, 'window.__mockSpeech.instances.at(-1).fail("not-allowed")');
  await expect(orb(page)).toHaveAttribute('data-orb-state', 'permission_denied');
  await expect(status(page)).toHaveText(ORB_STATUS_TEXT.permission_denied);
  expect((await media(page)).calls).toBe(0);
  await page.locator('#voice-line-text').fill('Aloo 40 rupaye kilo');
  const add = page.getByRole('button', { name: /^Add as / });
  await add.dblclick();
  await expect(page.getByText('Aloo 40 rupaye kilo').first()).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(1500);
  await expect(page.getByText('Aloo 40 rupaye kilo', { exact: false })).toHaveCount(1);
});

test('double-click Speak opens one recogniser; leaving the page releases the microphone (mocked mic)', async ({ page }) => {
  await openCounter(page); await startConversation(page);
  await page.getByRole('button', { name: 'Speak this line' }).dblclick();
  expect(await rec(page)).toBe(1);
  await speech(page, 'window.__mockSpeech.instances.at(-1).audiostart()');
  await expect.poll(async () => (await media(page)).live).toBe(1);
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Inventory', exact: true }).click();
  await expect(page).toHaveURL(/inventory/);
  await expect.poll(async () => (await media(page)).live).toBe(0);
});

test('typed haggle → awaiting approval → approved only after the server confirms → applied after the read-back', async ({ page }) => {
  test.setTimeout(120_000);
  await openCounter(page); await startConversation(page);
  for (const [role, line] of [['Customer', 'ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?'], ['Me (shopkeeper)', 'కిలో 40 రూపాయలు.'], ['Customer', '3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.'], ['Me (shopkeeper)', 'సరే, 38.']]) {
    await page.locator('#voice-line-text').fill(line);
    await page.getByRole('button', { name: `Add as ${role}` }).click();
    await expect(page.locator('#voice-line-text')).toHaveValue('', { timeout: 15_000 });
  }
  await page.getByRole('button', { name: 'End conversation' }).click();
  const sale = page.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first();
  await expect(sale).toBeVisible({ timeout: 30_000 });
  await expect(orb(page)).toHaveAttribute('data-orb-state', /understanding|confirmation/);
  await expect(orb(page)).toHaveAttribute('data-orb-state', 'confirmation', { timeout: 10_000 });
  await expect(status(page)).toHaveText(ORB_STATUS_TEXT.confirmation);
  await sale.getByRole('button', { name: 'Confirm' }).click();
  await expect(orb(page)).not.toHaveAttribute('data-orb-state', /approved|applied/); // nothing before the server answers
  await sale.getByRole('button', { name: /Yes, record/ }).click();
  await expect(page.getByTestId('impact')).toBeVisible({ timeout: 30_000 });
  // exactly 4 kg left the stock (the shop may have sold potatoes in other tests before, so compare before/after)
  const m = (await page.getByTestId('impact').innerText()).match(/([\d.]+) kg\s*→\s*([\d.]+) kg/);
  expect(m, 'impact card shows stock before → after').not.toBeNull();
  expect(Math.round((Number(m![1]) - Number(m![2])) * 1000)).toBe(4000);
  await expect(orb(page)).toHaveAttribute('data-orb-state', /approved|applied|confirmation/);
  await expect(orb(page)).toHaveAttribute('data-orb-state', /applied|confirmation/, { timeout: 10_000 });
});

test('reduced motion is honoured (mocked mic)', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await openCounter(page);
  await expect(orb(page)).toHaveAttribute('data-orb-reduced', 'true');
});

test('mobile 390×844: no horizontal overflow, large Speak target, orb fits (mocked mic)', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openCounter(page); await startConversation(page);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  const speak = await page.getByRole('button', { name: 'Speak this line' }).boundingBox();
  expect(speak!.width).toBeGreaterThanOrEqual(44); expect(speak!.height).toBeGreaterThanOrEqual(44);
  const o = await orb(page).boundingBox();
  expect(o!.x).toBeGreaterThanOrEqual(0); expect(o!.x + o!.width).toBeLessThanOrEqual(390);
});
