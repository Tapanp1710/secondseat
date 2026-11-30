// Kaira video footage: the REAL running app on a dedicated, freshly seeded synthetic stack, captured smoothly by
// e2e/video-kit.mjs (slow-motion capture -> 30 fps, gliding cursor, eased scrolling). Writes frames/, frames.ffconcat and
// timeline.json (scene starts in output seconds) for docs/hackathon/video/compose_final.py.
// Usage: node e2e/record-final.mjs <baseUrl> <outDir> <main|walkthrough>
// Honesty: counter lines are TYPED into the box the Speak button fills (a headless browser has no microphone or speech
// service); the video labels say so. Every sale, stock change, report and answer is a real backend operation.
import { startCapture } from './video-kit.mjs';

const [BASE = 'http://localhost:3330', OUT = 'video-out', MODE = 'main'] = process.argv.slice(2);
const PASSWORD = process.env.E2E_PASSWORD || 'KairaDemo-2026';
const LINES = ['ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?', 'కిలో 40 రూపాయలు.', '3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.', 'సరే, 38.'];

const k = await startCapture({ out: OUT, base: BASE });
const { p, wait, click, type, point, reveal, scroll, scene } = k;
const navLink = (label) => p.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name: label, exact: true });
async function go(label, re) { await click(navLink(label)); await p.waitForURL(re); await wait(900); }
const soft = (f) => f.catch((e) => console.error('soft step:', String(e).slice(0, 160)));
/** click only if the element is on screen now (optional steps must never stall the footage) */
async function clickIf(loc) { if (await loc.count() && await loc.first().isVisible()) await soft(click(loc.first())); }

// ---------------------------------------------------------------- building blocks
async function signIn(email = 'ravi.kirana@demo.sunday.app', shop = 'Sharma Kirana Store') {
  await click(p.getByRole('link', { name: /Sign in to the demo shop/ }));
  await p.waitForURL(/login/); await wait(500);
  const fill = p.getByTestId('fill-demo');
  if (email === 'ravi.kirana@demo.sunday.app' && await fill.count()) await click(fill);
  else { await type(p.getByLabel('Email'), email, { delay: 22 }); await type(p.getByLabel('Password'), PASSWORD, { delay: 22 }); }
  await wait(350);
  await click(p.getByRole('button', { name: 'Continue' }));
  await p.waitForURL(/\/select$/); await wait(900);
  await click(p.getByText(shop).first());
  await p.waitForURL(/\/kaira$/); // the business home is Kaira's own page: the large orb
}
async function growOrb() { await click(p.getByTestId('orb-dock')); await p.waitForURL(/\/kaira$/); }
async function addLine(text) {
  const box = p.locator('#voice-line-text');
  await type(box, text, { delay: 42 });
  await wait(350);
  await click(p.getByRole('button', { name: /^Add as / }));
  await wait(700);
}
async function startCounter() {
  await click(p.getByRole('checkbox').first()); await wait(300);
  await click(p.getByRole('button', { name: 'Start counter conversation' }));
  await p.getByTestId('voice-line').waitFor();
  await p.getByLabel('Speech language').first().selectOption('te-IN');
  await reveal(p.getByTestId('voice-line')); await wait(600);
}
async function endAndShowProposal() {
  await click(p.getByRole('button', { name: 'End conversation' })); await wait(1800);
  await point(p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first()); await wait(1600);
}
async function confirmPotatoes() {
  const sale = p.getByTestId('counter-decision').filter({ hasText: 'Potatoes' }).first();
  await click(sale.getByRole('button', { name: 'Confirm' })); await wait(1400);
  await click(sale.getByRole('button', { name: /Yes, record/ }));
  await p.getByTestId('impact').waitFor({ timeout: 60000 });
  await point(p.getByTestId('impact')); await wait(2600);
}
async function ask(q) {
  await type(p.getByLabel('Your question'), q, { delay: 34 });
  await click(p.getByRole('button', { name: 'Ask', exact: true }));
  await p.getByText(/Computed from your records|Intent:|cannot|can't|only reads/i).first().waitFor({ timeout: 40000 }).catch(() => {});
  await wait(2200);
  await p.getByLabel('Your question').fill('');
}
async function analyticsTab(name) {
  await click(p.getByRole('tab', { name })); await wait(1600);
}
async function prepareDailyReport() {
  await click(p.getByRole('button', { name: 'Daily report' }));
  await p.getByText('Daily report proposed.').waitFor(); await wait(900);
  const card = p.getByRole('listitem').filter({ hasText: /Daily report/ }).first();
  await point(card); await wait(1000);
  await click(card.getByRole('button', { name: 'Approve these terms' })); await wait(2200);
}

// ---------------------------------------------------------------- the videos
if (MODE === 'main') {
  await scene('M1', 'Kaira, your AI business companion', 17, async () => {
    await wait(2600);
    await signIn(); await wait(2400);
  });
  await scene('M2', 'Your shop at a glance', 19, async () => {
    await go('Dashboard', /dashboard/); await wait(1400);
    await reveal(p.getByRole('tablist', { name: 'Analytics sections' })); await wait(1200);
    await soft(analyticsTab('Negotiations & prices'));
    await soft(analyticsTab('Overview'));
    await scroll(-2000); await wait(600);
  });
  await scene('M3', 'Speak the deal at the counter', 20, async () => {
    await go('Counter', /counter/);
    await startCounter();
    for (const l of LINES.slice(0, 2)) await addLine(l);
  });
  await scene('M4', 'Kaira follows the negotiation', 24, async () => {
    for (const l of LINES.slice(2)) await addLine(l);
    await point(p.getByText('Negotiations: what Kaira understood')); await wait(2200);
    await endAndShowProposal();
  });
  await scene('M5', 'You approve. The books update.', 18, async () => { await confirmPotatoes(); });
  await scene('M6', 'Stock and orders, traced', 20, async () => {
    await go('Inventory', /inventory/);
    await point(p.getByText('Potatoes', { exact: true }).first()); await wait(1500);
    await soft(point(p.getByText(/Counter sale/).first())); await wait(1500);
    await go('Orders', /orders/);
    await soft(click(p.getByRole('listitem').filter({ hasText: '₹152' }).first().getByRole('button').first())); await wait(2000);
  });
  await scene('M7', 'Every decision keeps its evidence', 15, async () => {
    await go('Decisions', /decisions/);
    await clickIf(p.getByRole('region', { name: 'History' }).getByRole('button', { expanded: false })); await wait(2600);
  });
  await scene('M8', 'Operations: prepared, approved, verified', 18, async () => {
    await go('Operations', /operations/);
    await soft(prepareDailyReport());
  });
  await scene('M9', 'Ask Kaira, answered from your records', 30, async () => {
    await go('Ask', /\/ask$/);
    await ask('How much did I sell today?');
    await ask('ఏ సరుకులు తక్కువగా ఉన్నాయి?');
    await ask('set the aloo price to 30');
  });
  await scene('M10', 'Kaira remembers, with sources', 12, async () => {
    await go('Memory', /memory/); await wait(800); await scroll(420); await wait(1200); await scroll(-420);
  });
  await scene('M11', 'Kaira', 13, async () => {
    await growOrb(); await wait(3200);
    await p.goto(BASE + '/'); await wait(2600);
  });
} else {
  const ch = (id, title, s, body) => scene(id, title, s, body);
  await ch('W01', 'Sign in and Kaira’s own page', 18, async () => { await wait(2600); await signIn(); await wait(2600); });
  await ch('W02', 'Dashboard', 22, async () => {
    await go('Dashboard', /dashboard/); await wait(1200);
    await soft(point(p.getByText('Insights').first())); await wait(1200);
    await reveal(p.getByRole('tablist', { name: 'Analytics sections' })); await wait(800);
    for (const t of ['Sales', 'Products', 'Negotiations & prices', 'Bottlenecks', 'Overview']) await soft(analyticsTab(t));
    await scroll(-2400);
  });
  await ch('W03', 'Counter: consent, language, speech box', 22, async () => {
    await go('Counter', /counter/); await wait(800);
    await startCounter();
    for (const l of LINES.slice(0, 2)) await addLine(l);
  });
  await ch('W04', 'Correction, counteroffer, agreement', 22, async () => {
    for (const l of LINES.slice(2)) await addLine(l);
    await point(p.getByText('Negotiations: what Kaira understood')); await wait(2600);
  });
  await ch('W05', 'Proposed sale with evidence', 16, async () => { await endAndShowProposal(); });
  await ch('W06', 'Owner approval: stock and revenue change', 18, async () => { await confirmPotatoes(); });
  await ch('W07', 'Sample replay (a written sample, not live)', 26, async () => {
    await soft(click(p.getByRole('checkbox').first()));
    await soft(click(p.getByRole('button', { name: 'Start counter conversation' })));
    await click(p.getByRole('button', { name: 'Send lines' }));
    await p.getByText(/Sent \d+ typed line/).waitFor({ timeout: 30000 }).catch(() => {});
    await point(p.getByText('Negotiations: what Kaira understood')); await wait(2200);
    await click(p.getByRole('button', { name: 'End conversation' })); await wait(1800);
  });
  await ch('W08', 'Decisions: clarify, and the history', 24, async () => {
    await go('Decisions', /decisions/);
    const art = p.getByRole('article').first();
    const clar = art.getByRole('button', { name: 'Ask for clarification' });
    if (await clar.count()) {
      await click(clar); await wait(500);
      await type(art.getByRole('textbox').first(), 'Did the customer agree on 2 kg of onions?', { delay: 26 });
      await click(art.getByRole('button', { name: 'Send' })); await wait(1600);
    }
    await clickIf(p.getByRole('region', { name: 'History' }).getByRole('button', { expanded: false })); await wait(2400);
  });
  await ch('W09', 'Inventory: stock and every movement', 18, async () => {
    await go('Inventory', /inventory/);
    await point(p.getByText('Potatoes', { exact: true }).first()); await wait(1400);
    await soft(point(p.getByText(/Counter sale/).first())); await wait(1800);
  });
  await ch('W10', 'Orders: traced to the decision', 15, async () => {
    await go('Orders', /orders/);
    await soft(click(p.getByRole('listitem').filter({ hasText: '₹152' }).first().getByRole('button').first())); await wait(2400);
  });
  await ch('W11', 'Operations: prepare, approve, verify', 24, async () => {
    await go('Operations', /operations/);
    await soft(prepareDailyReport());
    await clickIf(p.getByRole('button', { name: 'Show details' })); await wait(2200);
  });
  await ch('W12', 'Ask Kaira: grounded answers in three languages', 40, async () => {
    await go('Ask', /\/ask$/);
    for (const q of ['How much did I sell today?', 'aloo ka stock kitna hai?', 'ఏ సరుకులు తక్కువగా ఉన్నాయి?', 'What should I reorder?']) await ask(q);
  });
  await ch('W13', 'Ask only reads: a change is refused', 12, async () => { await ask('set the aloo price to 30'); });
  await ch('W14', 'Memory with sources', 14, async () => { await go('Memory', /memory/); await wait(800); await scroll(500); await wait(1400); await scroll(-500); });
  await ch('W15', 'Store: storefront orders', 12, async () => { await go('Store', /store/); await wait(800); await scroll(500); await wait(1000); await scroll(-500); });
  await ch('W16', 'Notifications', 9, async () => {
    const bell = p.getByRole('button', { name: /notification/i }).first();
    if (await bell.count()) { await click(bell); await wait(2600); await p.keyboard.press('Escape'); }
  });
  await ch('W17', 'WovenWhale: a meeting becomes decisions and actions', 50, async () => {
    // the kirana owner is not a member of WovenWhale: the demo founder owns both synthetic businesses
    await click(p.getByRole('button', { name: /Sign out/ }).first()); await wait(1000);
    await p.goto(BASE + '/'); await wait(600);
    await signIn('founder@demo.sunday.app', 'WovenWhale');
    await wait(1200);
    await go('Meetings', /meetings/);
    await type(p.getByLabel('Title'), 'Festive launch sync', { delay: 30 });
    await click(p.getByRole('checkbox').first());
    await click(p.getByRole('button', { name: 'Create meeting' })); await wait(1200);
    const lines = p.getByLabel(/Type lines/);
    await click(lines);
    await lines.fill(['Ananya: We have decided to move the festive launch to the 3rd of October.',
      'Rohit: I will send the revised lookbook to the printer by Thursday.',
      'Meera: Who is booking the photographer?'].join('\n'));
    await wait(1200);
    await click(p.getByRole('button', { name: 'Add typed lines' })); await wait(1500);
    await click(p.getByRole('button', { name: 'Analyse', exact: true }));
    await p.getByRole('region', { name: 'Decisions' }).getByText(/festive launch/i).first().waitFor({ timeout: 60000 });
    await point(p.getByRole('region', { name: 'Decisions' })); await wait(1800);
    await point(p.getByRole('region', { name: 'Action items' })); await wait(2000);
    await soft(point(p.getByRole('region', { name: 'Open questions' }))); await wait(1600);
  });
  await ch('W18', 'Kaira', 12, async () => { await growOrb(); await wait(3200); await p.goto(BASE + '/'); await wait(2400); });
}

const res = await k.finish({ mode: MODE });
console.log(JSON.stringify({ frames: res.frames, total_s: res.total_s, scenes: res.scenes.map((s) => [s.id, s.start_s, s.error ? 'ERROR ' + s.error : 'ok']) }));
