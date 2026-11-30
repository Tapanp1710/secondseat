// Final video footage: screen-record the REAL running app (dedicated demo stack, fresh synthetic shop) at 1920×1080,
// pacing each scene to its narration slot, and write timeline.json (scene start times in ms from the start of the video).
// Usage: node e2e/record-final.mjs <baseUrl> <outDir> <main|walkthrough>
// Honesty rules: counter lines are TYPED into the same box the Speak button fills (headless browsers have no microphone and no
// speech service); the video titles say so. Every sale, stock change and answer below is a real backend operation.
import { chromium } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const [BASE = 'http://localhost:3330', OUT = 'video-out', MODE = 'main'] = process.argv.slice(2);
const PASSWORD = process.env.E2E_PASSWORD || 'KairaDemo-2026';
mkdirSync(OUT, { recursive: true });
const W = 1920, H = 1080;
const LINES = ['ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?', 'కిలో 40 రూపాయలు.', '3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.', 'సరే, 38.'];

const browser = await chromium.launch({ slowMo: 40 });
const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, recordVideo: { dir: OUT, size: { width: W, height: H } } });
const p = await ctx.newPage();
p.setDefaultTimeout(60000);
const t0 = Date.now();
const timeline = [];
const wait = (ms) => p.waitForTimeout(ms);
async function scene(id, title, seconds, body) {
  const s = Date.now();
  timeline.push({ id, title, start_ms: s - t0, target_s: seconds });
  try { await body(); } catch (e) { timeline[timeline.length - 1].error = String(e).slice(0, 300); console.error(`scene ${id} failed:`, e); }
  const left = seconds * 1000 - (Date.now() - s);
  if (left > 0) await wait(left);
  timeline[timeline.length - 1].end_ms = Date.now() - t0;
}
const nav = (label) => p.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: label, exact: true }).click();
const box = () => p.locator('#voice-line-text');
async function addLine(text) {
  await box().click();
  await box().pressSequentially(text, { delay: 45 });
  await wait(450);
  await p.getByRole('button', { name: /^Add as / }).click();
  await wait(800);
}
async function smoothScroll(px, steps = 8) { for (let i = 0; i < steps; i++) { await p.mouse.wheel(0, px / steps); await wait(90); } }
async function ask(q) {
  const input = p.getByRole('textbox').first();
  await input.fill('');
  await input.pressSequentially(q, { delay: 35 });
  await p.getByRole('button', { name: 'Ask', exact: true }).click();
  await p.getByText(/Computed from your records|Intent:|cannot|can't|only reads/i).first().waitFor({ timeout: 30000 }).catch(() => {});
  await wait(1800);
}
async function signIn() {
  await p.getByRole('link', { name: /Sign in to the demo shop/ }).click();
  const fill = p.getByTestId('fill-demo');
  if (await fill.count()) await fill.click();
  else { await p.getByLabel(/email/i).fill('ravi.kirana@demo.sunday.app'); await p.getByLabel(/password/i).fill(PASSWORD); }
  await wait(400);
  await p.getByRole('button', { name: 'Continue' }).click();
  await p.waitForURL(/\/select$/);
  await wait(900);
  await p.getByText('Sharma Kirana Store').first().click();
  await p.waitForURL(/\/b\/kirana\/kaira/); // the business home is Kaira's own page: the large orb
}
/** Leave the orb page through the navigation, so the large orb visibly shrinks into its dock. */
async function shrinkTo(label, re) { await nav(label); await p.waitForURL(re); }
/** Open the orb page from the dock, so the small orb visibly grows back. */
async function growOrb() { await p.getByTestId('orb-dock').click(); await p.waitForURL(/\/kaira$/); }
async function counterHaggle({ lines = LINES, pause = 0 } = {}) {
  await p.getByRole('checkbox').first().check(); await wait(500);
  await p.getByRole('button', { name: 'Start counter conversation' }).click();
  await p.getByTestId('voice-line').waitFor();
  await p.getByLabel('Speech language').first().selectOption('te-IN');
  await p.getByTestId('voice-line').scrollIntoViewIfNeeded(); await wait(600 + pause);
  for (const l of lines) await addLine(l);
}
async function confirmPotatoes() {
  const sale = p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first();
  await sale.scrollIntoViewIfNeeded(); await wait(1500);
  await sale.getByRole('button', { name: 'Confirm' }).click(); await wait(1800);
  await sale.getByRole('button', { name: /Yes, record/ }).click();
  await p.getByTestId('impact').waitFor(); await p.getByTestId('impact').scrollIntoViewIfNeeded();
}

await p.goto(BASE + '/'); await wait(600);

if (MODE === 'main') {
  await scene('S1', 'The problem', 18, async () => {
    await wait(4500);
    await signIn(); await wait(2600);
    await shrinkTo('Dashboard', /dashboard/); await wait(1600); await smoothScroll(500); await wait(800); await smoothScroll(-500);
  });
  await scene('S2', 'Voice-first counter', 18, async () => {
    await nav('Counter'); await p.waitForURL(/counter/); await wait(1500);
    await counterHaggle({ lines: LINES.slice(0, 2), pause: 1200 });
  });
  await scene('S3', 'Negotiation intelligence', 22, async () => {
    for (const l of LINES.slice(2)) await addLine(l);
    await p.getByText('Negotiations: what Kaira understood').scrollIntoViewIfNeeded(); await wait(3500);
    await p.getByRole('button', { name: 'End conversation' }).click(); await wait(2500);
    await p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first().scrollIntoViewIfNeeded();
  });
  await scene('S4', 'Sale and inventory', 22, async () => {
    await confirmPotatoes(); await wait(3500);
    await nav('Inventory'); await p.waitForURL(/inventory/); await wait(1500);
    const row = p.getByText('Potatoes', { exact: true }).first();
    await row.scrollIntoViewIfNeeded(); await row.click().catch(() => {}); await wait(2500);
  });
  await scene('S5', 'Traceable records', 18, async () => {
    await nav('Orders'); await p.waitForURL(/orders/); await wait(1500);
    const first = p.getByRole('listitem').filter({ hasText: '₹152' }).first();
    await first.getByRole('button').first().click().catch(() => {}); await wait(2500);
    await nav('Decisions'); await p.waitForURL(/decisions/); await wait(2500);
  });
  await scene('S6', 'Operations and alerts', 14, async () => {
    await nav('Operations'); await p.waitForURL(/operations/); await wait(2000); await smoothScroll(500); await wait(1500);
  });
  await scene('S7', 'Ask Kaira', 25, async () => {
    await nav('Ask'); await p.waitForURL(/ask/); await wait(1000);
    await ask('How much did I sell today?');
    await ask('aloo ka stock kitna hai?');
    await ask('ఏ సరుకులు తక్కువగా ఉన్నాయి?');
  });
  await scene('S8', 'Trust and control', 18, async () => {
    await ask('set the aloo price to 30');
    await nav('Decisions'); await p.waitForURL(/decisions/); await wait(1500); await smoothScroll(400);
  });
  await scene('S9', 'Closing', 14, async () => {
    await nav('Dashboard'); await p.waitForURL(/dashboard/); await wait(2500);
    await growOrb(); await wait(4500);
    await p.goto(BASE + '/'); await wait(3000);
  });
} else {
  const ch = (id, title, s, body) => scene(id, title, s, body);
  await ch('W01', 'Landing and sign-in', 22, async () => { await wait(5000); await signIn(); await wait(4000); });
  await ch('W02', 'Dashboard', 26, async () => { await shrinkTo('Dashboard', /dashboard/); await wait(2500); await smoothScroll(700); await wait(2500); await smoothScroll(700); await wait(2000); await smoothScroll(-1400); });
  await ch('W03', 'Counter: consent and voice controls', 30, async () => { await nav('Counter'); await p.waitForURL(/counter/); await wait(2500); await counterHaggle({ lines: LINES.slice(0, 2), pause: 2500 }); });
  await ch('W04', 'Correction, counteroffer, agreement', 30, async () => { for (const l of LINES.slice(2)) await addLine(l); await p.getByText('Negotiations: what Kaira understood').scrollIntoViewIfNeeded(); await wait(5000); });
  await ch('W05', 'Proposed sale with evidence', 26, async () => { await p.getByRole('button', { name: 'End conversation' }).click(); await wait(2500); await p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first().scrollIntoViewIfNeeded(); await wait(4000); });
  await ch('W06', 'Owner approval, stock and revenue', 26, async () => { await confirmPotatoes(); await wait(4000); });
  await ch('W07', 'Sample replay (a written sample, not live)', 30, async () => {
    await p.getByRole('button', { name: 'Start counter conversation' }).scrollIntoViewIfNeeded().catch(() => {});
    await p.getByRole('checkbox').first().check().catch(() => {});
    await p.getByRole('button', { name: 'Start counter conversation' }).click().catch(() => {});
    await p.getByRole('button', { name: 'Send lines' }).scrollIntoViewIfNeeded(); await wait(800);
    await p.getByRole('button', { name: 'Send lines' }).click();
    await p.getByText(/Sent \d+ typed line/).waitFor({ timeout: 40000 }).catch(() => {});
    await p.getByText('Negotiations: what Kaira understood').scrollIntoViewIfNeeded(); await wait(3000);
    await p.getByRole('button', { name: 'End conversation' }).click(); await wait(2500);
  });
  await ch('W08', 'Decisions: clarify, defer, reject, history', 30, async () => {
    await nav('Decisions'); await p.waitForURL(/decisions/); await wait(2500);
    const art = p.getByRole('article').first();
    await art.scrollIntoViewIfNeeded(); await wait(2500);
    const clar = art.getByRole('button', { name: 'Ask for clarification' });
    if (await clar.count()) { await clar.click(); await wait(800); const t = art.getByRole('textbox').first(); await t.fill('Did the customer agree on 2 kg of onions?'); await wait(600); await art.getByRole('button', { name: 'Send' }).click(); await wait(2000); }
    await smoothScroll(600); await wait(2500);
  });
  await ch('W09', 'Inventory, stock history, restock', 30, async () => {
    await nav('Inventory'); await p.waitForURL(/inventory/); await wait(2500);
    const row = p.getByText('Potatoes', { exact: true }).first(); await row.scrollIntoViewIfNeeded(); await row.click().catch(() => {}); await wait(3000);
    await smoothScroll(700); await wait(2500); await smoothScroll(-700);
  });
  await ch('W10', 'Orders and traceability', 24, async () => {
    await nav('Orders'); await p.waitForURL(/orders/); await wait(2000);
    await p.getByRole('listitem').filter({ hasText: '₹152' }).first().getByRole('button').first().click().catch(() => {}); await wait(4000);
  });
  await ch('W11', 'Operations: reorder and owner-approved actions', 28, async () => {
    await nav('Operations'); await p.waitForURL(/operations/); await wait(2500); await smoothScroll(600); await wait(3000); await smoothScroll(600); await wait(2500);
  });
  await ch('W12', 'Ask Kaira: grounded answers', 45, async () => {
    await nav('Ask'); await p.waitForURL(/ask/); await wait(1500);
    for (const q of ['How much did I sell today?', 'aloo ka stock kitna hai?', 'ఏ సరుకులు తక్కువగా ఉన్నాయి?', 'What should I reorder?', 'How did sales change this week?']) await ask(q);
  });
  await ch('W13', 'Ask Kaira only reads: change refused; briefing', 26, async () => {
    await ask('set the aloo price to 30');
    const b = p.getByRole('button', { name: /briefing/i }).first(); if (await b.count()) { await b.click(); await wait(4000); }
  });
  await ch('W14', 'Memory', 22, async () => { await nav('Memory'); await p.waitForURL(/memory/); await wait(3000); await smoothScroll(600); await wait(2500); });
  await ch('W15', 'Store (storefront orders)', 20, async () => { await nav('Store'); await p.waitForURL(/store/); await wait(3000); await smoothScroll(600); await wait(2000); });
  await ch('W16', 'Notifications', 14, async () => {
    const bell = p.getByRole('button', { name: /notification/i }).first(); if (await bell.count()) { await bell.click(); await wait(3500); await p.keyboard.press('Escape'); }
  });
  await ch('W17', 'WovenWhale: meetings', 30, async () => {
    // the kirana owner is not a member of WovenWhale: sign in as the demo founder (owner of both synthetic businesses)
    await p.getByRole('button', { name: /Sign out/ }).first().click().catch(() => {}); await wait(1200);
    await p.goto(BASE + '/login'); await wait(800);
    await p.getByLabel('Email').fill('founder@demo.sunday.app'); await p.getByLabel('Password').fill(PASSWORD);
    await p.getByRole('button', { name: 'Continue' }).click(); await p.waitForURL(/\/select$/, { timeout: 15000 }); await wait(1200);
    await p.getByText('WovenWhale').first().click(); await p.waitForURL(/\/b\/wovenwhale/, { timeout: 15000 });
    await p.goto(BASE + '/b/wovenwhale/meetings'); await wait(3000); await smoothScroll(600); await wait(3000);
  });
  await ch('W18', 'Closing', 14, async () => { await p.goto(BASE + '/b/kirana/dashboard'); await wait(2500); await growOrb(); await wait(4500); await p.goto(BASE + '/'); await wait(3000); });
}

const video = p.video();
await ctx.close();
await browser.close();
const path = video ? await video.path() : null;
writeFileSync(join(OUT, 'timeline.json'), JSON.stringify({ mode: MODE, video: path, total_ms: Date.now() - t0, scenes: timeline }, null, 2));
console.log(JSON.stringify({ video: path, scenes: timeline.map((s) => [s.id, s.start_ms, s.error ? 'ERROR' : 'ok']) }));
