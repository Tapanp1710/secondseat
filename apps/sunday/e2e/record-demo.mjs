// Screen recording + screenshots of the real running app for the hackathon submission (no narration, no mock data).
// Usage (Docker stack up): node e2e/record-demo.mjs http://localhost:3300 <outDir>
// The counter lines are TYPED into the same box the Speak button fills (shown with the "Typed / dictated" badge):
// headless browsers have no microphone. Nothing here bypasses the API: it clicks the same buttons a person would.
import { chromium } from '@playwright/test';
import { mkdirSync, renameSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

const BASE = process.argv[2] || 'http://localhost:3300';
const OUT = process.argv[3] || 'demo-out';
const SHOTS = join(OUT, 'screenshots');
mkdirSync(SHOTS, { recursive: true });
const LINES = [
  ['customer', 'ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?'],
  ['shopkeeper', 'కిలో 40 రూపాయలు.'],
  ['customer', '3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.'],
  ['shopkeeper', 'సరే, 38.'],
];
const pause = (p, ms) => p.waitForTimeout(ms);

const browser = await chromium.launch({ slowMo: 120 });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, recordVideo: { dir: join(OUT, 'media'), size: { width: 1280, height: 800 } } });
const p = await ctx.newPage();
const shot = (name) => p.screenshot({ path: join(SHOTS, `${name}.png`) });

await p.goto(BASE + '/'); await pause(p, 2500); await shot('01-landing');
await p.getByRole('link', { name: 'Sign in to the demo shop' }).click();
await p.getByTestId('fill-demo').click(); await pause(p, 600);
await p.getByRole('button', { name: 'Continue' }).click();
await p.waitForURL(/\/select$/); await pause(p, 1200);
await p.getByText('Sharma Kirana Store').first().click();
await p.waitForURL(/\/b\/kirana/); await pause(p, 2500);
await p.goto(BASE + '/b/kirana/dashboard'); await pause(p, 3000); await shot('02-dashboard');

await p.getByTestId('counter-cta').click(); await p.waitForURL(/counter/); await pause(p, 2000);
await p.getByRole('checkbox').check(); await pause(p, 500);
await p.getByRole('button', { name: 'Start counter conversation' }).click();
await p.getByTestId('voice-line').waitFor(); await pause(p, 800);
await p.getByLabel('Speech language').first().selectOption('te-IN');
const box = p.locator('#voice-line-text');
for (const [, text] of LINES) {
  await box.click(); await box.pressSequentially(text, { delay: 35 }); await pause(p, 500);
  if (text === LINES[2][1]) await p.getByTestId('voice-line').scrollIntoViewIfNeeded();
  await p.getByRole('button', { name: /^Add as / }).click(); await pause(p, 1500);
}
await p.getByText('What Kaira understood').scrollIntoViewIfNeeded(); await pause(p, 1500); await shot('03-counter-understood');
await p.getByRole('button', { name: /End conversation/ }).click(); await pause(p, 2500);
const sale = p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first();
await sale.scrollIntoViewIfNeeded(); await pause(p, 2000); await shot('04-proposed-sale-evidence');
await sale.getByRole('button', { name: 'Confirm' }).click(); await pause(p, 1500); await shot('05-confirm-exact-terms');
await sale.getByRole('button', { name: /Yes, record/ }).click();
await p.getByTestId('impact').waitFor(); await p.getByTestId('impact').scrollIntoViewIfNeeded(); await pause(p, 1000);
await p.getByTestId('flow-steps').scrollIntoViewIfNeeded(); await pause(p, 1500);
await p.getByTestId('impact').scrollIntoViewIfNeeded(); await pause(p, 2500); await shot('06-business-updated');

await p.goto(BASE + '/b/kirana/ask?q=' + encodeURIComponent('ఆలుగడ్డ స్టాక్ ఎంత ఉంది?'));
await p.getByText(/kg in stock/).first().waitFor({ timeout: 30000 }); await pause(p, 3000); await shot('07-ask-telugu');
await p.getByLabel('Your question').fill('Set the aloo price to 30'); await pause(p, 600);
await p.getByRole('button', { name: 'Ask', exact: true }).click();
await p.getByText(/Nothing was changed/).first().waitFor({ timeout: 30000 }); await pause(p, 3000); await shot('08-ask-refuses-change');
await p.getByTestId('briefing').click();
await p.getByLabel("Today's briefing").waitFor({ timeout: 60000 }); await pause(p, 3500); await shot('09-todays-briefing');

// the labelled sample replay: a second product that is never agreed
await p.goto(BASE + '/b/kirana/counter'); await pause(p, 2000);
await p.getByRole('checkbox').check();
await p.getByRole('button', { name: 'Start counter conversation' }).click(); await pause(p, 800);
await p.getByRole('button', { name: 'Send lines' }).scrollIntoViewIfNeeded();
await p.getByRole('button', { name: 'Send lines' }).click();
await p.getByText(/Sent 7 typed lines/).waitFor({ timeout: 60000 });
await p.getByRole('button', { name: /End conversation/ }).click(); await pause(p, 2500);
await p.getByTestId('counter-decision').filter({ hasText: 'Onions' }).first().scrollIntoViewIfNeeded(); await pause(p, 3000); await shot('10-replay-onions-not-agreed');

await ctx.close();
const MEDIA = join(OUT, 'media');
const vid = readdirSync(MEDIA).find((f) => f.endsWith('.webm') && f !== 'kaira-demo-walkthrough.webm');
if (vid) renameSync(join(MEDIA, vid), join(MEDIA, 'kaira-demo-walkthrough.webm'));

// mobile screenshots
const m = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
const mp = await m.newPage();
await mp.goto(BASE + '/login'); await mp.getByTestId('fill-demo').click(); await mp.getByRole('button', { name: 'Continue' }).click();
await mp.waitForURL(/\/select$/);
for (const [name, path] of [['m1-dashboard', 'dashboard'], ['m2-counter', 'counter'], ['m3-ask', 'ask']]) {
  await mp.goto(`${BASE}/b/kirana/${path}`); await mp.waitForTimeout(3000);
  await mp.screenshot({ path: join(SHOTS, `${name}.png`) });
  const ow = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  console.log('mobile', path, 'horizontal overflow px', ow);
}
await browser.close();
console.log('done');
