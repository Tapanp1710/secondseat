// UI review screenshots (not a test): every major route of the REAL running app at desktop, tablet and mobile sizes.
// Usage: E2E_PASSWORD=... node e2e/ui-shots.mjs <baseUrl> <outDir>
// Read-only: it signs in and visits pages; it never confirms, rejects or edits anything.
import { chromium } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

const [BASE = 'http://127.0.0.1:3330', OUT = 'ui-shots'] = process.argv.slice(2);
const PW = process.env.E2E_PASSWORD || 'KairaDemo-2026';
mkdirSync(OUT, { recursive: true });
const SIZES = [['desktop', 1440, 900], ['tablet', 834, 1112], ['mobile', 390, 844]];
const PUBLIC = [['landing', '/'], ['login', '/login']];
const KIRANA = ['dashboard', 'counter', 'decisions', 'inventory', 'orders', 'operations', 'ask', 'memory', 'store'];

const browser = await chromium.launch();
const report = [];
for (const [name, w, h] of SIZES) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
  async function shot(id) {
    await p.waitForTimeout(1200);
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    await p.screenshot({ path: join(OUT, `${name}-${id}.png`), fullPage: true });
    report.push({ size: name, page: id, overflow_px: overflow });
  }
  for (const [id, path] of PUBLIC) { await p.goto(BASE + path); await shot(id); }
  await p.goto(BASE + '/login');
  await p.getByLabel('Email').fill('founder@demo.sunday.app'); await p.getByLabel('Password').fill(PW);
  await p.getByRole('button', { name: 'Continue' }).click(); await p.waitForURL(/\/select$/);
  await shot('select');
  for (const id of KIRANA) { await p.goto(`${BASE}/b/kirana/${id}`); await p.waitForLoadState('networkidle').catch(() => {}); await shot(id); }
  await p.goto(`${BASE}/b/wovenwhale/meetings`); await p.waitForLoadState('networkidle').catch(() => {}); await shot('meetings');
  report.push({ size: name, page_errors: errors });
  await ctx.close();
}
await browser.close();
console.log(JSON.stringify(report));
