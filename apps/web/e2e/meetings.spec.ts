import { expect, test, type Page } from '@playwright/test';

// Meeting companion (/meetings). priya.nambiar is linked to an employee and works on the Coastal Retail wholesale project.
// This test creates meeting rows in the dev database (it never confirms captures). E2E_PASSWORD is the shared demo password.

async function loginAs(page: Page, email: string) {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the demo password');
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByTestId('user-name')).toBeVisible();
}

async function selectByText(page: Page, selector: string, text: string) {
  const opt = page.locator(`${selector} option`, { hasText: text }).first();
  await expect(opt).toBeAttached();
  await page.locator(selector).selectOption((await opt.getAttribute('value')) ?? '');
}

test.describe('meeting companion', () => {
  test('a client meeting keeps every insight private to the employee', async ({ page }) => {
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    await page.goto('/meetings');
    await expect(page.getByRole('link', { name: 'Meetings' }).first()).toBeAttached();
    await page.getByTestId('start-meeting-open').click();

    const form = page.getByTestId('start-meeting');
    await expect(form.getByText('What type of meeting is this?')).toBeVisible();
    for (const label of ['Internal team meeting', 'Client or external meeting', 'Confidential or restricted meeting', 'Do not activate SecondSeat']) {
      await expect(form.getByRole('radio', { name: new RegExp(label) })).toBeVisible();
    }
    await expect(form.getByRole('radio')).toHaveCount(4);

    await form.getByRole('radio', { name: /Client or external meeting/ }).check();
    await page.getByLabel('Meeting title').fill(`Coastal buyer call ${Date.now()}`);
    await selectByText(page, '#meeting-project', 'Wholesale programme: Coastal Retail Co');
    await selectByText(page, '#meeting-client', 'Coastal Retail Co');
    await page.getByLabel('External guest name').fill('Coastal buyer');
    await page.getByRole('button', { name: 'Add guest' }).click();
    await expect(page.getByTestId('draft-participants')).toContainText('Coastal buyer');

    const start = page.getByTestId('start-submit');
    await expect(start).toBeDisabled();
    await page.getByTestId('consent').check();
    await expect(start).toBeEnabled();
    await start.click();

    await expect(page).toHaveURL(/\/meetings\/[0-9a-f-]{36}$/);
    await expect(page.getByTestId('mode-badge').first()).toContainText('Client');
    await expect(page.getByTestId('private-banner')).toContainText('Private to you');
    await expect(page.getByTestId('meeting-participants')).toContainText('Coastal buyer');
    await expect(page.getByTestId('mic-note')).toContainText('Only your microphone is heard; other participants are not captured.');

    // The guest asks for something outside the approved scope.
    await selectByText(page, '#turn-speaker', 'Coastal buyer');
    await page.getByLabel('What was said').fill('Could you also add custom private-label tags to every unit?');
    await page.getByTestId('turn-send').click();
    await expect(page.getByTestId('turn-msg')).toContainText('Recorded');

    const priv = page.getByTestId('private-card');
    await expect(priv.locator('[data-testid="insight"][data-kind="WARNING"]').first()).toBeVisible();
    await expect(priv.getByTestId('evidence-chip').first()).toBeVisible();
    await expect(priv.getByTestId('policy-rule').first()).toBeVisible();
    await expect(priv.getByTestId('room-explanation').first()).toContainText('client meeting');
    const shared = page.getByTestId('shared-card');
    await expect(shared.getByTestId('empty')).toBeVisible();
    await expect(shared.getByTestId('insight')).toHaveCount(0);

    // Priya states the wrong delivery date: corrected privately, never to the client.
    await selectByText(page, '#turn-speaker', 'Priya');
    await page.getByLabel('What was said').fill('The delivery is on 25 Nov as planned.');
    await page.getByTestId('turn-send').click();
    const correction = priv.locator('[data-testid="insight"][data-kind="CORRECTION"]').first();
    await expect(correction).toBeVisible();
    await expect(correction).toContainText('28 Nov');
    await expect(shared.getByTestId('insight')).toHaveCount(0);

    await expect(page.getByTestId('meeting-transcript').getByTestId('transcript-turn')).toHaveCount(2);
    await expect(page.getByTestId('meeting-captures').getByTestId('capture').first()).toBeVisible();
  });

  test('the meetings page has no page-level horizontal scroll at 375px', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 800 });
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    // make sure at least one meeting is listed, so the detail-page check below always runs (PR review: no silent skip)
    const made = await page.request.post('/api/meetings', {
      data: { title: `Overflow check ${Date.now()}`, mode: 'internal', consent_confirmed: true, project_id: 3 },
    });
    expect(made.ok()).toBeTruthy();
    await page.goto('/meetings');
    await page.getByTestId('start-meeting-open').click();
    await page.getByTestId('start-meeting').getByRole('radio', { name: /Client or external meeting/ }).check();
    await expect(page.getByLabel('Client (required)')).toBeVisible();
    let overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    const first = page.getByTestId('meeting-row').first().getByRole('link');
    await expect(first).toBeVisible();
    await first.click();
    await expect(page.getByTestId('meeting-header')).toBeVisible();
    overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test('an account not linked to an employee sees the unlinked state', async ({ page }) => {
    await loginAs(page, 'neha.kapoor@demo.secondseat.app');
    await page.goto('/meetings');
    await expect(page.getByTestId('me-unlinked')).toContainText("isn't linked to an employee record");
    await expect(page.getByTestId('start-meeting-open')).toHaveCount(0);
  });

  test('meeting prep and follow-through are on the meetings page', async ({ page }) => {
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    await page.goto('/meetings');
    await expect(page.getByTestId('follow-through-card')).toBeVisible();
    const prep = page.getByTestId('meeting-prep-card');
    await expect(prep).toBeVisible();
    await selectByText(page, '[data-testid="prep-project"]', 'Wholesale programme: Coastal Retail Co');
    await page.getByTestId('prep-mode').selectOption('client');
    await expect(prep.getByTestId('talking-points')).toContainText('Client meeting');
    await expect(prep.getByRole('heading', { name: 'Approved scope', exact: true })).toBeVisible();
    await expect(prep.getByTestId('evidence-chip').first()).toBeVisible();
  });

  test('the browser microphone fills a turn attributed to the signed-in organiser only (scripted speech)', async ({ page }) => {
    // No microphone in CI: SpeechRecognition is replaced by a scripted fake. This proves the wiring, not recognition quality.
    await page.addInitScript(() => {
      class FakeRec {
        lang = 'en-IN'; interimResults = true; continuous = false;
        onresult: ((e: unknown) => void) | null = null; onerror: ((e: unknown) => void) | null = null; onend: (() => void) | null = null;
        start() {
          setTimeout(() => {
            const r = [{ transcript: 'I will send Coastal the revised pick list by Friday.' }] as unknown as { isFinal: boolean };
            (r as { isFinal: boolean }).isFinal = true;
            this.onresult?.({ resultIndex: 0, results: [r] });
            this.onend?.();
          }, 100);
        }
        stop() { setTimeout(() => this.onend?.(), 20); }
        abort() { /* noop */ }
      }
      (window as unknown as { SpeechRecognition: unknown }).SpeechRecognition = FakeRec;
    });
    await loginAs(page, 'priya.nambiar@demo.secondseat.app');
    const res = await page.request.post('/api/meetings', {
      data: { title: `Mic check ${Date.now()}`, mode: 'internal', consent_confirmed: true, project_id: 3, participants: [{ display_name: 'Visitor' }] },
    });
    expect(res.ok()).toBeTruthy();
    const s = await res.json();
    const me = s.participants.find((x: { employee_id: number | null }) => x.employee_id === 5);
    await page.goto(`/meetings/${s.id}`);
    await selectByText(page, '#turn-speaker', 'Visitor');
    await page.getByTestId('use-mic').click();
    await expect(page.getByLabel('What was said')).toHaveValue('I will send Coastal the revised pick list by Friday.');
    await expect(page.locator('#turn-speaker')).toHaveValue(String(me.id)); // the mic is always the organiser's own voice
    await page.getByTestId('turn-send').click();
    await expect(page.getByTestId('turn-msg')).toContainText('Recorded');
    await expect(page.getByTestId('meeting-transcript').getByTestId('transcript-turn').first()).toContainText('Priya');
  });
});
