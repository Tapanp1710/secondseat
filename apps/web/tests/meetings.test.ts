import { describe, expect, it } from 'vitest';
import { ApiError } from '../lib/api';
import {
  captureKindLabel, captureStatusLabel, clientsFor, confidencePct, expectedIdentity, identityLabel, insightBasisLabel, insightKindLabel,
  isPrivateMode, meetingActionError, meetingErrorKind, MEETING_MODES, modeBadge, modeDescription, parseMeetExport, startBlocker,
} from '../lib/meetings';

describe('meeting modes', () => {
  it('offers exactly the four types in order, each with a description', () => {
    expect(MEETING_MODES.map((m) => m.label)).toEqual([
      'Internal team meeting', 'Client or external meeting', 'Confidential or restricted meeting', 'Do not activate SecondSeat',
    ]);
    for (const m of MEETING_MODES) expect(m.description.length).toBeGreaterThan(10);
  });
  it('describes what SecondSeat does in each mode', () => {
    expect(modeDescription('internal')).toMatch(/answer direct questions and correct verified factual errors aloud/);
    expect(modeDescription('client')).toMatch(/only to you/);
    expect(modeDescription('client')).toMatch(/never/);
    expect(modeDescription('confidential')).toMatch(/nothing is captured/);
    expect(modeDescription('off')).toMatch(/nothing is recorded/);
    expect(modeDescription('weird')).toBe('');
  });
  it('maps badges and private modes', () => {
    expect(modeBadge('client').label).toBe('Client');
    expect(modeBadge('nope')).toEqual({ label: 'Unknown mode', tone: 'slate' });
    expect(isPrivateMode('client')).toBe(true);
    expect(isPrivateMode('confidential')).toBe(true);
    expect(isPrivateMode('internal')).toBe(false);
    expect(isPrivateMode('off')).toBe(false);
  });
});

describe('insight and identity labels', () => {
  it('labels every insight kind', () => {
    expect(insightKindLabel('SUGGESTED_RESPONSE').label).toBe('SUGGESTED RESPONSE');
    expect(insightKindLabel('INJECTION_IGNORED').label).toBe('IGNORED INSTRUCTION');
    expect(insightKindLabel('CORRECTION')).toEqual({ label: 'CORRECTION', tone: 'red' });
    expect(insightKindLabel('WARNING').tone).toBe('amber');
    expect(insightKindLabel('EVIDENCE')).toEqual({ label: 'EVIDENCE', tone: 'slate' });
    for (const k of ['ANSWER', 'INSIGHT', 'CLARIFY']) expect(insightKindLabel(k).label).toBe(k);
    expect(insightKindLabel('NEW_THING').label).toBe('NEW THING');
  });
  it('never upgrades an unknown basis or identity to Verified', () => {
    expect(insightBasisLabel('verified')).toEqual({ label: 'Verified', tone: 'emerald' });
    expect(insightBasisLabel('inferred').label).toBe('Inferred, not confirmed');
    expect(insightBasisLabel('???').label).toBe('Inferred, not confirmed');
    expect(identityLabel('verified').label).toBe('Verified');
    expect(identityLabel('claimed').label).toBe('Claimed');
    expect(identityLabel(null).label).toBe('Unverified');
    expect(identityLabel('admin').label).toBe('Unverified');
  });
  it('labels captures', () => {
    expect(captureKindLabel('client_request')).toBe('Client request');
    expect(captureKindLabel('commitment')).toBe('Commitment');
    expect(captureStatusLabel('proposed').tone).toBe('amber');
    expect(captureStatusLabel('confirmed').label).toBe('Confirmed');
  });
  it('formats confidence', () => {
    expect(confidencePct(0.95)).toBe('95%');
    expect(confidencePct('0.4')).toBe('40%');
    expect(confidencePct(1.4)).toBe('100%');
    expect(confidencePct(null)).toBe('—');
  });
  it('previews participant identity like the server', () => {
    expect(expectedIdentity({ employee_id: 3, external: false })).toBe('verified');
    expect(expectedIdentity({ display_name: 'Ravi', external: false })).toBe('claimed');
    expect(expectedIdentity({ display_name: 'Buyer', external: true })).toBe('claimed');
    expect(expectedIdentity({ external: true })).toBe('unverified');
  });
});

describe('starting a meeting', () => {
  const base = { title: 'Weekly sync', mode: 'internal' as const, consent: true, projectId: '', clientId: '' };
  it('requires a mode, a title and consent (except off)', () => {
    expect(startBlocker({ ...base, mode: '' })).toMatch(/type of meeting/);
    expect(startBlocker({ ...base, title: '  ' })).toMatch(/title/);
    expect(startBlocker({ ...base, consent: false })).toMatch(/agreed/);
    expect(startBlocker({ ...base, mode: 'off', consent: false })).toBe('');
    expect(startBlocker(base)).toBe('');
  });
  it('requires the client for a client meeting', () => {
    expect(startBlocker({ ...base, mode: 'client' })).toMatch(/client/);
    expect(startBlocker({ ...base, mode: 'client', clientId: '4' })).toBe('');
  });
  it('derives distinct clients, optionally for one project', () => {
    const reqs = [
      { client: 'B Co', client_id: 2, project_id: 10 }, { client: 'A Co', client_id: 1, project_id: 11 },
      { client: 'B Co', client_id: 2, project_id: 11 }, { client: 'X', project_id: 10 },
    ];
    expect(clientsFor(reqs)).toEqual([{ id: 1, name: 'A Co' }, { id: 2, name: 'B Co' }]);
    expect(clientsFor(reqs, '10')).toEqual([{ id: 2, name: 'B Co' }]);
    expect(clientsFor(reqs, 99)).toEqual([]);
  });
});

describe('errors and imports', () => {
  it('classifies errors', () => {
    expect(meetingErrorKind(new ApiError(403, 'unmapped_account', 'x'))).toBe('unmapped');
    expect(meetingErrorKind(new ApiError(403, 'forbidden', 'x'))).toBe('forbidden');
    expect(meetingErrorKind(new ApiError(404, 'not_found', 'x'))).toBe('not_found');
    expect(meetingErrorKind(new Error('boom'))).toBe('other');
  });
  it('shows the server message for 409/422', () => {
    expect(meetingActionError(new ApiError(422, 'unverified_owner', 'A commitment needs a verified internal owner'))).toMatch(/verified internal owner/);
    expect(meetingActionError(new ApiError(409, 'conflict', 'Already confirmed.'))).toBe('Already confirmed.');
    expect(meetingActionError(null, 'fallback')).toBe('fallback');
  });
  it('validates a Meet export', () => {
    expect(parseMeetExport('{"participants":[],"entries":[]}')).toEqual({ participants: [], entries: [] });
    expect(() => parseMeetExport('not json')).toThrow(/valid JSON/);
    expect(() => parseMeetExport('{"foo":1}')).toThrow(/entries/);
    expect(() => parseMeetExport('[]')).toThrow(/entries/);
  });
});

import { eventTimeLabel } from '../lib/meetings';

describe('eventTimeLabel (event vs recorded time)', () => {
  it('shows the event time on the organisation clock and notes a different recording day', () => {
    const s = eventTimeLabel({ occurred_at: '2026-11-10T18:29:59Z', recorded_at: '2026-11-15T03:00:00Z', time_basis: 'event' }, 'Asia/Kolkata');
    expect(s).toContain('10 Nov 2026');
    expect(s).toContain('recorded 15 Nov 2026');
  });
  it('does not add a hint when recorded on the same day', () => {
    const s = eventTimeLabel({ occurred_at: '2026-11-10T05:00:00Z', recorded_at: '2026-11-10T05:00:02Z', time_basis: 'event' }, 'Asia/Kolkata');
    expect(s).not.toContain('recorded');
  });
  it('never presents a recorded time as an event time', () => {
    const s = eventTimeLabel({ occurred_at: '2026-11-15T03:00:00Z', recorded_at: '2026-11-15T03:00:00Z', time_basis: 'recorded' }, 'Asia/Kolkata');
    expect(s).toContain('recorded time; no event time');
  });
  it('uses the organisation timezone, not the browser one', () => {
    expect(eventTimeLabel({ occurred_at: '2026-11-10T20:00:00Z', recorded_at: null, time_basis: 'event' }, 'Asia/Kolkata')).toContain('11 Nov 2026');
    expect(eventTimeLabel({ occurred_at: '2026-11-10T20:00:00Z', recorded_at: null, time_basis: 'event' }, 'UTC')).toContain('10 Nov 2026');
  });
});
