import { expect, test, type Page } from '@playwright/test';

// Round 6 product rename (docs/sunday/KAIRA_RENAME.md): both business experiences, Kirana and WovenWhale, show Kaira in the
// browser title, the navigation, the assistant and the orb, and no page a person can open shows "Sunday" as the product
// name. Business names stay as they are. "Sunday" the weekday may appear in data (e.g. a meeting note), so visible text is
// checked for the product phrases the UI used before the rename, and the chrome (title, nav, labels) for any "Sunday".

const PASSWORD = process.env.E2E_PASSWORD || '';
const RAVI = 'ravi.kirana@demo.sunday.app';
const ANANYA = 'ananya.wovenwhale@demo.sunday.app';
const BRAND_LINE = 'Kaira — Your AI Business Companion';
const PRODUCT_PHRASE = /\bAsk Sunday\b|\bSUNDAY\b|\bSunday (is|has|needs|did|does|will|keeps|could|can|never|listens|proposes|hears|worked|missed|cannot|may|captured|knows|proposed|API)\b|\bby Sunday\b|\btold Sunday\b|\bFacts Sunday\b|\bwhat Sunday\b|\bSunday's\b/i;

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page).toHaveURL(/\/select$/);
}

/** Everything a person or a screen reader gets from the page: visible text plus title / aria-label / placeholder / alt. */
async function visibleWords(page: Page): Promise<{ text: string; chrome: string }> {
  return page.evaluate(() => {
    const attrs = Array.from(document.querySelectorAll('[aria-label],[title],[placeholder],[alt]')).flatMap((el) =>
      ['aria-label', 'title', 'placeholder', 'alt'].map((a) => el.getAttribute(a) ?? ''));
    const nav = Array.from(document.querySelectorAll('aside, nav, h1, h2')).map((el) => (el as HTMLElement).innerText);
    const meta = Array.from(document.querySelectorAll('meta[name="description"], meta[name="application-name"]'))
      .map((m) => m.getAttribute('content') ?? '');
    return { text: document.body.innerText, chrome: [document.title, ...meta, ...nav, ...attrs].join('\n') };
  }).then(({ text, chrome }) => ({ text: withoutDemoLogins(text), chrome: withoutDemoLogins(chrome) }));
}
/** The demo sign-in addresses (…@demo.sunday.app) are stored account identifiers, kept unchanged by the rename. */
const withoutDemoLogins = (s: string) => s.replace(/[\w.+-]+@demo\.sunday\.app/g, '<demo login>');

test('public pages: browser title, metadata and home say Kaira', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(BRAND_LINE);
  await expect(page.getByRole('heading', { name: 'Kaira' })).toBeVisible();
  await expect(page.locator('meta[name="description"]')).toHaveAttribute('content', /^Kaira — Your AI Business Companion/);
  await expect(page.locator('meta[name="application-name"]')).toHaveAttribute('content', 'Kaira');
  await expect(page.getByRole('img', { name: 'Kaira is idle' })).toBeVisible();
  for (const path of ['/', '/login']) {
    await page.goto(path);
    const w = await visibleWords(page);
    expect(w.chrome).not.toMatch(/Sunday/i);
    expect(w.text).not.toMatch(PRODUCT_PHRASE);
  }
});

for (const [who, biz, name, pages] of [
  [RAVI, 'kirana', /Kirana/, ['kaira', 'dashboard', 'ask', 'store', 'inventory', 'orders', 'counter', 'decisions', 'operations', 'memory']],
  [ANANYA, 'wovenwhale', /WovenWhale/, ['kaira', 'dashboard', 'ask', 'meetings', 'decisions', 'operations', 'memory', 'inventory', 'orders']],
] as const) {
  test(`${biz}: every page shows Kaira in title, navigation and assistant, and never "Sunday" as the product`, async ({ page }) => {
    test.setTimeout(120_000);
    await login(page, who);
    await expect(page).toHaveTitle(BRAND_LINE);
    await page.getByRole('link', { name }).first().click();
    await expect(page).toHaveURL(new RegExp(`/b/${biz}/kaira$`)); // the business home is Kaira's own page (the orb)
    await page.goto(`/b/${biz}/dashboard`); // the Ask box checked below lives on the dashboard
    const aside = page.locator('aside');
    await expect(aside.getByRole('link', { name: 'KAIRA', exact: true })).toBeVisible();
    await expect(aside.getByText(name).first()).toBeVisible();  // the business keeps its own name
    await expect(page.getByLabel('Ask Kaira a question')).toBeVisible();
    await expect(page.getByPlaceholder('Ask Kaira about your business…')).toBeVisible();
    for (const slug of pages) {
      await page.goto(`/b/${biz}/${slug}`);
      await page.waitForLoadState('networkidle');
      await expect(page.locator('aside').getByRole('link', { name: 'KAIRA', exact: true })).toBeVisible();
      await expect(page).toHaveTitle(BRAND_LINE);
      const w = await visibleWords(page);
      expect(w.chrome, `${biz}/${slug} title, navigation and labels`).not.toMatch(/Sunday/i);
      expect(w.text, `${biz}/${slug} visible text`).not.toMatch(PRODUCT_PHRASE);
      if (slug === 'ask') await expect(page.getByRole('heading', { name: 'Ask Kaira' })).toBeVisible();
    }
  });
}
