import { describe, expect, it } from 'vitest';
import { ApiError } from '../lib/api';
import {
  basisLabel, epistemicLabel, evidenceList, evidenceRef, newClientKey, privacyLabel, sectionLabel, workspaceErrorKind,
} from '../lib/workspace';

describe('workspace labels', () => {
  it('maps weekly-summary basis to labels and never upgrades unknown values to Verified', () => {
    expect(basisLabel('verified')).toEqual({ label: 'Verified', tone: 'emerald' });
    expect(basisLabel('recorded statement').label).toBe('Recorded statement');
    expect(basisLabel('inference').label).toBe('Inference');
    expect(basisLabel('unverified').label).toBe('Unverified');
    expect(basisLabel('something new').label).toBe('Unverified');
    expect(basisLabel(null).label).toBe('Unverified');
  });
  it('maps epistemic status and privacy', () => {
    expect(epistemicLabel('stated').label).toBe('Stated');
    expect(epistemicLabel('inferred').tone).toBe('amber');
    expect(epistemicLabel(undefined).label).toBe('Unverified');
    expect(privacyLabel('organisation')).toBe('Organisation');
    expect(privacyLabel('team')).toBe('Team');
    expect(privacyLabel('bogus')).toBe('Private');
  });
  it('labels weekly sections', () => {
    expect(sectionLabel('upcoming_deadlines')).toBe('Upcoming deadlines');
    expect(sectionLabel('in_progress')).toBe('In progress');
    expect(sectionLabel('other_thing')).toBe('Other thing');
  });
});

describe('workspace evidence', () => {
  it('formats table #id', () => {
    expect(evidenceRef({ table: 'tasks', id: 42 })).toBe('tasks #42');
    expect(evidenceRef({ table: 'work_journal' })).toBe('work_journal');
  });
  it('normalises evidence values', () => {
    expect(evidenceList(null)).toEqual([]);
    expect(evidenceList({ table: 'tasks', id: 1, label: 'x' })).toHaveLength(1);
    expect(evidenceList([{ table: 'tasks', id: 1, label: 'x' }, null as never])).toHaveLength(1);
  });
});

describe('workspace errors and keys', () => {
  it('distinguishes unmapped accounts from other 403s', () => {
    expect(workspaceErrorKind(new ApiError(403, 'unmapped_account', 'x'))).toBe('unmapped');
    expect(workspaceErrorKind(new ApiError(403, 'forbidden', 'x'))).toBe('forbidden');
    expect(workspaceErrorKind(new ApiError(500, 'error', 'x'))).toBe('other');
    expect(workspaceErrorKind(new Error('x'))).toBe('other');
  });
  it('generates valid, distinct idempotency keys', () => {
    const a = newClientKey();
    const b = newClientKey();
    expect(a).toMatch(/^[A-Za-z0-9_-]{4,64}$/);
    expect(a).not.toBe(b);
  });
});
