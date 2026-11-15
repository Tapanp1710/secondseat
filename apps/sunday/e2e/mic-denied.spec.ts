import { expect, test, type Page } from '@playwright/test';

// A microphone device exists but permission is not granted: the counter must say so, capture nothing, and the scripted
// input must keep working.
test.use({ launchOptions: { args: ['--use-fake-device-for-media-stream'] } });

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

test('says so clearly, captures nothing, and the scripted input still works', async ({ page, context }) => {
  await context.clearPermissions();
  await login(page);
  await page.getByRole('button', { name: /Start listening/ }).click();
  await expect(page.getByText(/Microphone permission was denied|No microphone was found|could not open the microphone/)).toBeVisible();
  await expect(page.getByRole('button', { name: /Stop listening/ })).toHaveCount(0);
  await page.getByRole('textbox').last().fill('customer: one kg sugar');
  await page.getByRole('button', { name: 'Send lines' }).click();
  await expect(page.getByRole('log', { name: 'Live transcript' })).toContainText('one kg sugar');
});
