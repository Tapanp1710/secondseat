import { expect, type Page } from '@playwright/test';

// E2E_PASSWORD is required (the shared demo password). E2E_EMAIL optionally overrides the
// account; by default the first account with the requested role from /api/auth/demo-accounts is used.
export async function login(page: Page, role: 'executive' | 'manager' | 'analyst' = 'executive') {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
  let email = process.env.E2E_EMAIL;
  if (!email) {
    const res = await page.request.get('/api/auth/demo-accounts');
    const accounts: { email: string; role: string }[] = await res.json();
    email = (accounts.find((a) => a.role === role) ?? accounts[0]).email;
  }
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('kpi-revenue')).toBeVisible();
}
