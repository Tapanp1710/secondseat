// Orb resource measurement (not a test): main-thread busy time on the counter page over 10 s windows, via the Chrome
// DevTools Protocol (Performance.getMetrics TaskDuration / ScriptDuration), with a MOCKED microphone and speech service.
// Usage: E2E_BASE_URL=http://127.0.0.1:3310 E2E_PASSWORD=... node e2e/orb-perf.mjs
import { chromium } from '@playwright/test';

const BASE = process.env.E2E_BASE_URL || 'http://127.0.0.1:3310';
const PW = process.env.E2E_PASSWORD || '';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
await page.addInitScript(() => {
  const w = window;
  w.__m = { live: 0, closed: 0, raf: 0 };
  const raf = w.requestAnimationFrame.bind(w);
  w.requestAnimationFrame = (cb) => { w.__m.raf++; return raf(cb); };
  class T { constructor() { w.__m.live++; } stop() { if (!this.s) { this.s = 1; w.__m.live--; } } addEventListener() {} removeEventListener() {} }
  navigator.mediaDevices.getUserMedia = async () => { const t = new T(); return { getTracks: () => [t], getAudioTracks: () => [t] }; };
  class A { fftSize = 512; connect() {} disconnect() {} getFloatTimeDomainData(a) { const t = performance.now() / 200; for (let i = 0; i < a.length; i++) a[i] = Math.sin(i / 3) * (0.15 + 0.1 * Math.sin(t)); } }
  class C { createMediaStreamSource() { return { connect() {}, disconnect() {} }; } createAnalyser() { return new A(); } async close() { w.__m.closed++; } async resume() {} }
  w.AudioContext = C;
  class R { onaudiostart = null; onstart = null; onresult = null; onerror = null; onend = null; start() { setTimeout(() => this.onaudiostart?.(), 50); } stop() { setTimeout(() => this.onend?.(), 10); } abort() { this.stop(); } }
  w.SpeechRecognition = R; w.webkitSpeechRecognition = R;
});
const cdp = await page.context().newCDPSession(page);
await cdp.send('Performance.enable');
const metrics = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map((m) => [m.name, m.value]));
async function window10(label) {
  const a = await metrics(); const r0 = await page.evaluate(() => window.__m.raf);
  await page.waitForTimeout(10000);
  const b = await metrics(); const r1 = await page.evaluate(() => window.__m.raf);
  return { label, busy_pct: +((b.TaskDuration - a.TaskDuration) / 10 * 100).toFixed(2), script_ms: +((b.ScriptDuration - a.ScriptDuration) * 1000).toFixed(0),
    raf_per_s: +((r1 - r0) / 10).toFixed(1), heap_mb: +(b.JSHeapUsedSize / 1048576).toFixed(1) };
}
await page.goto(BASE + '/login');
await page.getByLabel('Email').fill('ravi.kirana@demo.sunday.app'); await page.getByLabel('Password').fill(PW);
await page.getByRole('button', { name: 'Continue' }).click(); await page.waitForURL(/select/);
await page.goto(BASE + '/b/kirana/counter');
const endOld = page.getByRole('button', { name: 'End conversation' });
await page.getByRole('checkbox').first().or(endOld).first().waitFor();
if (await endOld.isVisible()) await endOld.click();
await page.getByRole('checkbox').first().check();
await page.getByRole('button', { name: 'Start counter conversation' }).click();
await page.getByTestId('voice-line').waitFor();
await page.waitForTimeout(2000);
const out = [];
out.push(await window10('orb idle (or awaiting approval), mic off'));
await page.getByRole('button', { name: 'Speak this line' }).click();
await page.waitForTimeout(500);
out.push(await window10('listening, mocked mic + analyser'));
out.push({ label: 'while listening', ...(await page.evaluate(() => ({ live_tracks: window.__m.live }))) });
await page.getByRole('button', { name: 'Stop the microphone' }).click();
await page.waitForTimeout(1000);
out.push({ label: 'after stop', ...(await page.evaluate(() => ({ live_tracks: window.__m.live, contexts_closed: window.__m.closed }))) });
out.push(await window10('after stop, mic off'));
await page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: 'Inventory', exact: true }).click();
await page.waitForTimeout(1500);
const r0 = await page.evaluate(() => window.__m.raf); await page.waitForTimeout(3000); const r1 = await page.evaluate(() => window.__m.raf);
out.push({ label: 'inventory page (no orb): rAF per s', raf_per_s: +((r1 - r0) / 3).toFixed(1) });
console.log(JSON.stringify(out, null, 1));
await browser.close();
