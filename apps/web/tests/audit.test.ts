// Regression tests for the web audit (IST formatting, unknown speakers, transcript cap, sign-out, duplicate submissions,
// client-side limits matching the API).
import { afterAll, describe, expect, it } from 'vitest';
import { ApiError, serverSignOut } from '../lib/api';
import { formatDate, formatDateTime, formatInr, shortDate } from '../lib/format';
import { eventTimeLabel, speakerName, transcriptWindow, UNKNOWN_SPEAKER } from '../lib/meetings';
import { singleFlight } from '../lib/inflight';
import { LIMITS, lengthProblem } from '../lib/validation';

// A viewer far from India: every date must still be on the organisation's clock (Asia/Kolkata).
const savedTz = process.env.TZ;
process.env.TZ = 'America/Los_Angeles';
afterAll(() => { if (savedTz === undefined) delete process.env.TZ; else process.env.TZ = savedTz; });

describe('dates are shown in IST whatever the browser timezone', () => {
  it('formats timestamps in Asia/Kolkata', () => {
    // 20:00 UTC on 1 Mar is 01:30 IST on 2 Mar (and still 1 Mar in Los Angeles).
    expect(formatDateTime('2026-03-01T20:00:00Z')).toContain('02 Mar 2026');
    expect(formatDateTime('2026-03-01T20:00:00Z')).toContain('01:30');
    expect(formatDate('2026-03-01T20:00:00Z')).toBe('02 Mar 2026');
    expect(shortDate('2026-03-01T20:00:00Z')).toBe('02 Mar');
  });
  it('keeps a bare calendar date on its own day', () => {
    expect(formatDate('2026-03-01')).toBe('01 Mar 2026');
    expect(shortDate('2026-03-01')).toBe('01 Mar');
    expect(formatDate(null)).toBe('—');
    expect(formatDate('not a date')).toBe('not a date');
  });
  it('event times default to IST when no timezone is given', () => {
    expect(eventTimeLabel({ occurred_at: '2026-11-10T20:00:00Z', recorded_at: null, time_basis: 'event' })).toContain('11 Nov 2026');
  });
  it('formats rupees with Indian grouping', () => {
    expect(formatInr(1234567)).toBe('₹12,34,567');
  });
});

describe('speakers', () => {
  it('shows Unknown speaker instead of a blank or bare "Unknown" label', () => {
    expect(speakerName(null)).toBe(UNKNOWN_SPEAKER);
    expect(speakerName(undefined)).toBe('Unknown speaker');
    expect(speakerName('')).toBe('Unknown speaker');
    expect(speakerName('   ')).toBe('Unknown speaker');
    expect(speakerName('Unknown')).toBe('Unknown speaker');
    expect(speakerName('unknown speaker')).toBe('Unknown speaker');
  });
  it('keeps a real label as given (never guessed or changed)', () => {
    expect(speakerName('Priya Nambiar')).toBe('Priya Nambiar');
    expect(speakerName('Organiser (declared)')).toBe('Organiser (declared)');
  });
});

describe('long transcripts are capped', () => {
  it('shows only the latest turns and counts the hidden ones', () => {
    const items = Array.from({ length: 250 }, (_, i) => i);
    const w = transcriptWindow(items, 100);
    expect(w.visible).toHaveLength(100);
    expect(w.visible[0]).toBe(150);
    expect(w.visible[99]).toBe(249);
    expect(w.hidden).toBe(150);
  });
  it('shows everything when short', () => {
    expect(transcriptWindow([1, 2, 3], 100)).toEqual({ visible: [1, 2, 3], hidden: 0 });
    expect(transcriptWindow([1, 2, 3]).hidden).toBe(0);
  });
});

describe('sign-out', () => {
  it('is confirmed only when the server revokes the session', async () => {
    expect(await serverSignOut(async () => ({ ok: true }))).toEqual({ ok: true });
  });
  it('treats an already-ended session (401) as signed out', async () => {
    expect(await serverSignOut(async () => { throw new ApiError(401, 'unauthenticated', 'Not signed in'); })).toEqual({ ok: true });
  });
  it('does not claim success when the server cannot be reached', async () => {
    const r = await serverSignOut(async () => { throw new ApiError(0, 'network', 'Cannot reach the SecondSeat API.'); });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.message).toMatch(/could not be reached.*may still be active/);
  });
  it('does not claim success when the server refuses the sign-out', async () => {
    const r = await serverSignOut(async () => { throw new ApiError(403, 'cross_site_request', 'Cross-site requests are not accepted.'); });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.message).toContain('(403)');
  });
});

describe('duplicate submissions', () => {
  it('sends one request per key while it is in flight, and allows it again afterwards', async () => {
    const f = singleFlight();
    let calls = 0;
    let release!: () => void;
    const slow = () => new Promise<string>((res) => { calls++; release = () => res('done'); });
    const first = f.run('complete-7', slow);
    const second = f.run('complete-7', slow);
    expect(f.isPending('complete-7')).toBe(true);
    expect(calls).toBe(1);
    release();
    expect(await first).toBe('done');
    expect(await second).toBeUndefined();
    expect(f.isPending('complete-7')).toBe(false);
    await f.run('complete-7', async () => { calls++; });
    expect(calls).toBe(2);
  });
  it('keeps keys independent and frees a key after a failure', async () => {
    const f = singleFlight();
    await expect(f.run('a', async () => { throw new Error('boom'); })).rejects.toThrow('boom');
    expect(f.isPending('a')).toBe(false);
    expect(await f.run('b', async () => 1)).toBe(1);
  });
});

describe('client limits match the API', () => {
  it('mirrors ReviewIn / OutcomeIn / FinalIn', () => {
    expect(LIMITS.proposal).toEqual({ min: 5, max: 2000 });
    expect(LIMITS.outcome).toEqual({ min: 2, max: 2000 });
    expect(LIMITS.finalNote.max).toBe(2000);
  });
  it('rejects a proposal the API would refuse with 422', () => {
    expect(lengthProblem('  hi  ', LIMITS.proposal, 'The proposal')).toMatch(/at least 5/);
    expect(lengthProblem('x'.repeat(2001), LIMITS.proposal, 'The proposal')).toMatch(/at most 2000/);
    expect(lengthProblem('Buy 200 units', LIMITS.proposal, 'The proposal')).toBe('');
    expect(lengthProblem('a', LIMITS.outcome, 'The outcome')).toMatch(/at least 2/);
  });
});
