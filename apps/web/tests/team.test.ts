import { describe, expect, it } from 'vitest';
import { ApiError } from '../lib/api';
import {
  blockingText, daysToDueText, decisionErrorMessage, healthLabel, sortProjects, sortRisks, teamAccess, teamBasisLabel,
} from '../lib/team';

describe('team labels', () => {
  it('maps summary basis and never upgrades unknown values to Verified', () => {
    expect(teamBasisLabel('verified')).toEqual({ label: 'Verified', tone: 'emerald' });
    expect(teamBasisLabel('inference (stated rule)')).toEqual({ label: 'Inference (stated rule)', tone: 'amber' });
    expect(teamBasisLabel('whatever').label).toBe('Unverified');
    expect(teamBasisLabel(null).label).toBe('Unverified');
  });
  it('maps health and never shows unknown as green', () => {
    expect(healthLabel('red').tone).toBe('red');
    expect(healthLabel('amber').tone).toBe('amber');
    expect(healthLabel('green')).toEqual({ label: 'Green', tone: 'emerald' });
    expect(healthLabel('purple')).toEqual({ label: 'Unknown', tone: 'slate' });
  });
  it('formats days to due', () => {
    expect(daysToDueText(null)).toBe('no due date');
    expect(daysToDueText(0)).toBe('due today');
    expect(daysToDueText(1)).toBe('due in 1 day');
    expect(daysToDueText(12)).toBe('due in 12 days');
    expect(daysToDueText(-3)).toBe('3 days past due');
  });
  it('describes who a bottleneck is blocking', () => {
    expect(blockingText([])).toBe('');
    expect(blockingText(null)).toBe('');
    expect(blockingText([{ task_id: 12, title: 'API' }, { task_id: 13, title: 'UI' }])).toBe('blocking #12 API, #13 UI');
  });
});

describe('team ordering', () => {
  it('sorts projects worst health first, then soonest due', () => {
    const p = (health: string, d: number | null) => ({ health, project: { days_to_due: d } });
    const out = sortProjects([p('green', 1), p('amber', null), p('red', 30), p('amber', 5), p('red', 2)]);
    expect(out.map((x) => `${x.health}:${x.project.days_to_due}`)).toEqual(['red:2', 'red:30', 'amber:5', 'amber:null', 'green:1']);
  });
  it('sorts risks by severity without mutating the input', () => {
    const input = [{ severity: 'low' }, { severity: 'high' }, { severity: 'medium' }];
    expect(sortRisks(input).map((r) => r.severity)).toEqual(['high', 'medium', 'low']);
    expect(input[0].severity).toBe('low');
  });
});

describe('team errors', () => {
  it('classifies overview access', () => {
    expect(teamAccess(null)).toBe('ok');
    expect(teamAccess(new ApiError(403, 'forbidden', 'nobody reports to you'))).toBe('no_team');
    expect(teamAccess(new ApiError(403, 'unmapped_account', 'x'))).toBe('unlinked');
    expect(teamAccess(new ApiError(500, 'error', 'x'))).toBe('error');
  });
  it('shows the server message for 403 and 409', () => {
    expect(decisionErrorMessage(new ApiError(403, 'forbidden', 'only the project owner'))).toContain('only the project owner');
    expect(decisionErrorMessage(new ApiError(409, 'conflict', 'This client request has already been approved.')))
      .toBe('This client request has already been approved.');
    expect(decisionErrorMessage(new ApiError(403, 'unmapped_account', 'x'))).toMatch(/isn't linked/);
    expect(decisionErrorMessage('boom')).toBe('Could not record the decision.');
  });
});
