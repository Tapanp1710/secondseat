import { describe, expect, it } from 'vitest';
import { conflictMessage, isAmbiguous, originLabel, providerLabel, speakerExplain } from '../lib/transcript';
import { counterOrbState } from '../lib/orbState';

describe('transcript origin labels', () => {
  it('names every origin distinctly', () => {
    expect(originLabel('sarvam')).toBe('Live: Sarvam');
    expect(originLabel('live_stt')).toBe('Local Whisper');
    expect(originLabel('dev_fixture')).toBe('Simulated (development)');
    expect(originLabel('typed')).toBe('Typed');
    expect(originLabel('demo_script')).toBe('Scripted demo');
    expect(originLabel('upload')).toBe('Uploaded recording');
    expect(originLabel('weird')).toContain('weird');
  });
});

describe('provider label', () => {
  it('describes the provider', () => {
    expect(providerLabel({ provider: 'whisper', kind: 'local', ready: true })).toBe('Local Whisper (English)');
    expect(providerLabel({ provider: 'sarvam', kind: 'remote', ready: true })).toBe('Sarvam (remote, billed)');
    expect(providerLabel({ provider: 'none', kind: '', ready: false })).toBe('Not available');
    expect(providerLabel(null)).toBe('Not available');
  });
});

describe('speaker and conflicts', () => {
  it('explains unknown speakers', () => {
    expect(speakerExplain('unknown', 0.3)).toContain('not confidently matched');
  });
  it('flags ambiguity and explains 409s', () => {
    expect(isAmbiguous({ uncertainty: ['price unclear'], state: 'NEGOTIATING' })).toBe(true);
    expect(isAmbiguous({ uncertainty: [], state: 'NEGOTIATING' })).toBe(false);
    expect(conflictMessage(409, 'insufficient stock')).toContain('stock');
    expect(conflictMessage(409, 'already confirmed')).toContain('already handled');
    expect(conflictMessage(500, 'x')).toBeNull();
  });
  it('orb processing reflects server jobs', () => {
    const base = { error: false, capturing: true, processing: false, pendingDecisions: 0 };
    expect(counterOrbState(base)).toBe('listening');
    expect(counterOrbState({ ...base, serverPendingJobs: 2 })).toBe('processing');
  });
});
