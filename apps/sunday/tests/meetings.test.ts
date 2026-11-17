import { describe, expect, it } from 'vitest';
import { conditionLabel, displaySpeaker, meetingStatusInfo, transcriptWindow } from '../lib/sunday';

describe('meeting decision lifecycle labels', () => {
  it('only accepted is current', () => {
    expect(meetingStatusInfo('accepted')).toMatchObject({ label: 'Current', verified: true });
    expect(meetingStatusInfo(undefined).label).toBe('Current'); // older insights without a status are accepted decisions
    for (const s of ['proposed', 'rejected', 'withdrawn', 'superseded', 'needs_clarification']) expect(meetingStatusInfo(s).verified).toBe(false);
  });
  it('a proposal never reads as a decision; a replaced one says so', () => {
    expect(meetingStatusInfo('proposed').label).toMatch(/not agreed/);
    expect(meetingStatusInfo('superseded').label).toBe('Replaced');
  });
  it('an unknown status is not treated as current', () => expect(meetingStatusInfo('weird')).toMatchObject({ label: 'weird', verified: false }));
});

describe('speakers are never guessed', () => {
  it('blank, "Unknown" and generic labels show Unknown speaker', () => {
    for (const l of [null, '', '  ', 'unknown', 'Unknown', 'unidentified']) expect(displaySpeaker(l)).toBe('Unknown speaker');
    expect(displaySpeaker('Priya')).toBe('Priya');
  });
});

describe('long transcripts are capped', () => {
  it('shows only the latest lines until expanded', () => {
    expect(transcriptWindow(1000, 200, false)).toEqual({ start: 800, hidden: 800 });
    expect(transcriptWindow(1000, 200, true)).toEqual({ start: 0, hidden: 0 });
    expect(transcriptWindow(50, 200, false)).toEqual({ start: 0, hidden: 0 });
  });
});

describe('conditional decisions (migration 0038)', () => {
  it('a conditional decision, a failed condition and a blocked task are never current', () => {
    for (const s of ['conditional', 'condition_failed', 'blocked']) expect(meetingStatusInfo(s).verified).toBe(false);
    expect(meetingStatusInfo('conditional').label).toBe('Conditional');
    expect(meetingStatusInfo('condition_failed').label).toBe('Condition not met');
  });
  it('the card shows the verbatim condition', () => {
    expect(conditionLabel('If the samples look good')).toBe('Conditional: If the samples look good');
    expect(conditionLabel('  ')).toBe('Conditional');
    expect(conditionLabel(null)).toBe('Conditional');
  });
});
