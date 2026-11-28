// Narrated walkthrough, step 1: screen-record the REAL running app (Docker stack, fresh synthetic demo shop), pacing each
// part to the length of its narration segment, and log when each segment starts (ms from the start of the video).
// Usage: node e2e/record-narrated.mjs <baseUrl> <outDir> <durations.json>
// Counter lines are TYPED into the same box the Speak button fills (the narration says so): headless browsers have no mic.
import { chromium } from '@playwright/test';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const [BASE = 'http://localhost:3300', OUT = 'narrated-out', DUR = 'durations.json'] = process.argv.slice(2);
const durations = JSON.parse(readFileSync(DUR, 'utf-8')).map((s) => s * 1000);
mkdirSync(OUT, { recursive: true });
const LINES = ['ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?', 'కిలో 40 రూపాయలు.', '3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.', 'సరే, 38.'];
const GAP = 700; // silence between narration segments

const browser = await chromium.launch({ slowMo: 60 });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: OUT, size: { width: 1280, height: 720 } } });
const p = await ctx.newPage();
p.setDefaultTimeout(60000);
const t0 = Date.now();
const starts = [];
let segStart = 0;
const wait = (ms) => p.waitForTimeout(ms);
async function segment(i, body) {
  segStart = Date.now();
  starts.push(segStart - t0);
  await body();
  const left = durations[i] + GAP - (Date.now() - segStart);
  if (left > 0) await wait(left);
}
const box = () => p.locator('#voice-line-text');
async function addLine(text) {
  await box().click();
  await box().pressSequentially(text, { delay: 55 });
  await wait(500);
  await p.getByRole('button', { name: /^Add as / }).click();
  await wait(900);
}

await p.goto(BASE + '/'); await wait(800);
// 1. the problem: landing page, then the shop's dashboard
await segment(0, async () => {
  await wait(7000);
  await p.getByRole('link', { name: /Sign in to the demo shop/ }).click();
  await p.getByTestId('fill-demo').click(); await wait(400);
  await p.getByRole('button', { name: 'Continue' }).click();
  await p.waitForURL(/\/select$/);
  await p.getByText('Sharma Kirana Store').first().click();
  await p.waitForURL(/\/b\/kirana/);
  await p.goto(BASE + '/b/kirana/dashboard'); await wait(1500);
});
// 2. voice input: consent, start, first two lines into the speech box
await segment(1, async () => {
  await p.getByTestId('counter-cta').click(); await p.waitForURL(/counter/); await wait(1200);
  await p.getByRole('checkbox').check(); await wait(600);
  await p.getByRole('button', { name: 'Start counter conversation' }).click();
  await p.getByTestId('voice-line').waitFor();
  await p.getByLabel('Speech language').first().selectOption('te-IN');
  await p.getByTestId('voice-line').scrollIntoViewIfNeeded(); await wait(800);
  await addLine(LINES[0]);
  await addLine(LINES[1]);
});
// 3. the correction and acceptance, then what Kaira understood
await segment(2, async () => {
  await addLine(LINES[2]);
  await addLine(LINES[3]);
  await p.getByText('Negotiations: what Kaira understood').scrollIntoViewIfNeeded(); await wait(500);
});
// 4. end the conversation: the proposed sale with its evidence
await segment(3, async () => {
  await p.getByRole('button', { name: 'End conversation' }).click(); await wait(1500);
  await p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first().scrollIntoViewIfNeeded();
});
// 5. approve the exact terms; the database-read update
await segment(4, async () => {
  const sale = p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first();
  await sale.getByRole('button', { name: 'Confirm' }).click(); await wait(2500);
  await sale.getByRole('button', { name: /Yes, record/ }).click();
  await p.getByTestId('impact').waitFor(); await p.getByTestId('impact').scrollIntoViewIfNeeded();
});
// 6. ask in Telugu; a change request is refused
await segment(5, async () => {
  await p.goto(BASE + '/b/kirana/ask?q=' + encodeURIComponent('ఆలుగడ్డ స్టాక్ ఎంత ఉంది?'));
  await p.getByText(/kg in stock/).first().waitFor(); await wait(5500);
  await p.getByLabel('Your question').fill('Set the aloo price to 30');
  await p.getByRole('button', { name: 'Ask', exact: true }).click();
  await p.getByText(/Nothing was changed/).first().waitFor();
});
// 7. close on the promise
await segment(6, async () => { await p.goto(BASE + '/'); });
await wait(1500);

await ctx.close();
const video = await p.video().path();
writeFileSync(join(OUT, 'timeline.json'), JSON.stringify({ video, starts, durations }, null, 1));
await browser.close();
console.log(JSON.stringify({ video, starts }));
