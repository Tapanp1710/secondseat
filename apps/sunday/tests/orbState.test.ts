import { describe, expect, it } from 'vitest';
import { ORB_STATES, counterOrbState, requestOrbState, type CounterOrbInput } from '../lib/orbState';

// The orb must only ever show what is really happening. These tests enumerate every combination of the genuine inputs.
const bools = [false, true];
function* allInputs(): Generator<CounterOrbInput> {
  for (const error of bools) for (const capturing of bools) for (const processing of bools)
    for (const pendingDecisions of [0, 1, 3]) for (const serverPendingJobs of [0, 2])
      yield { error, capturing, processing, pendingDecisions, serverPendingJobs };
}

describe('counterOrbState is derived only from real application state', () => {
  it('listening only when the microphone is actually capturing', () => {
    for (const i of allInputs()) if (counterOrbState(i) === 'listening') expect(i.capturing).toBe(true);
  });
  it('processing only when a request or server job is really in flight', () => {
    for (const i of allInputs()) if (counterOrbState(i) === 'processing') expect(i.processing || (i.serverPendingJobs ?? 0) > 0).toBe(true);
  });
  it('confirmation (attention) only when real decisions are waiting', () => {
    for (const i of allInputs()) if (counterOrbState(i) === 'confirmation') expect(i.pendingDecisions).toBeGreaterThan(0);
  });
  it('never speaking: Sunday has no speaking state at all (it never talks at the counter)', () => {
    for (const i of allInputs()) expect(ORB_STATES).toContain(counterOrbState(i));
    expect(ORB_STATES as readonly string[]).not.toContain('speaking');
  });
  it('error exactly when there is a real error, and an error is never hidden', () => {
    for (const i of allInputs()) expect(counterOrbState(i) === 'error').toBe(i.error);
  });
  it('idle exactly when nothing is happening', () => {
    for (const i of allInputs()) {
      const quiet = !i.error && !i.processing && !(i.serverPendingJobs ?? 0) && !i.capturing && i.pendingDecisions === 0;
      expect(counterOrbState(i) === 'idle').toBe(quiet);
    }
  });
  it('server STT backlog keeps the orb working after the mic stops', () => {
    expect(counterOrbState({ error: false, capturing: false, processing: false, pendingDecisions: 0, serverPendingJobs: 1 })).toBe('processing');
  });
  it('missing optional inputs are treated as not happening', () => {
    expect(counterOrbState({ error: false, capturing: false, processing: false, pendingDecisions: 0 })).toBe('idle');
  });
  it('zero or negative pending counts never ask for attention', () => {
    expect(counterOrbState({ error: false, capturing: false, processing: false, pendingDecisions: -1 })).toBe('idle');
  });
});

describe('requestOrbState (Ask, sign-in)', () => {
  it('working only while a request is in flight', () => {
    expect(requestOrbState({ inFlight: true, error: false })).toBe('processing');
    expect(requestOrbState({ inFlight: false, error: false })).toBe('idle');
  });
  it('a retry in flight shows work, not the old error', () => expect(requestOrbState({ inFlight: true, error: true })).toBe('processing'));
  it('error after a failed request', () => expect(requestOrbState({ inFlight: false, error: true })).toBe('error'));
  it('never claims to listen or need confirmation', () => {
    for (const inFlight of bools) for (const error of bools) expect(['idle', 'processing', 'error']).toContain(requestOrbState({ inFlight, error }));
  });
});

describe('counterOrbState: microphone lifecycle and outcome inputs', () => {
  const base: CounterOrbInput = { error: false, capturing: false, processing: false, pendingDecisions: 0 };
  function* full(): Generator<CounterOrbInput> {
    for (const error of bools) for (const permissionDenied of bools) for (const processing of bools)
      for (const requestingPermission of bools) for (const capturing of bools) for (const paused of bools)
        for (const understanding of bools) for (const outcome of [null, 'approved', 'applied'] as const)
          for (const pendingDecisions of [0, 2])
            yield { error, permissionDenied, processing, requestingPermission, capturing, paused, understanding, outcome, pendingDecisions };
  }
  it('priority: error > permission_denied > processing > requesting > listening > paused > understanding > approved > confirmation > applied > idle', () => {
    const order: [Partial<CounterOrbInput>, string][] = [
      [{ error: true }, 'error'], [{ permissionDenied: true }, 'permission_denied'], [{ processing: true }, 'processing'],
      [{ requestingPermission: true }, 'requesting_permission'], [{ capturing: true }, 'listening'], [{ paused: true }, 'paused'],
      [{ understanding: true }, 'understanding'], [{ outcome: 'approved' }, 'approved'], [{ pendingDecisions: 1 }, 'confirmation'],
      [{ outcome: 'applied' }, 'applied'],
    ];
    for (let i = 0; i < order.length; i++) {
      const all = Object.assign({}, base, ...order.slice(i).map(([o]) => o).reverse()); // the higher-priority value of a shared key wins
      expect(counterOrbState(all)).toBe(order[i][1]);
    }
    expect(counterOrbState(base)).toBe('idle');
  });
  it('approved and applied only via outcome', () => {
    for (const i of full()) {
      const s = counterOrbState(i);
      if (s === 'approved') expect(i.outcome).toBe('approved');
      if (s === 'applied') expect(i.outcome).toBe('applied');
    }
  });
  it('listening only when capturing; paused never shows as listening', () => {
    for (const i of full()) {
      const s = counterOrbState(i);
      if (s === 'listening') expect(i.capturing).toBe(true);
      if (i.paused && !i.capturing) expect(s).not.toBe('listening');
    }
  });
  it('permission_denied only when denied, and never hides a real error', () => {
    for (const i of full()) {
      const s = counterOrbState(i);
      if (s === 'permission_denied') { expect(i.permissionDenied).toBe(true); expect(i.error).toBe(false); }
      if (i.error) expect(s).toBe('error');
    }
  });
  it('requesting_permission only while the browser has not answered', () => {
    for (const i of full()) if (counterOrbState(i) === 'requesting_permission') expect(i.requestingPermission).toBe(true);
  });
  it('waiting decisions never mask live listening', () => {
    expect(counterOrbState({ ...base, capturing: true, pendingDecisions: 3 })).toBe('listening');
  });
});

describe('requestOrbState with the Ask microphone', () => {
  it('listening only while the Ask microphone is on; a request in flight wins', () => {
    expect(requestOrbState({ inFlight: false, error: false, listening: true })).toBe('listening');
    expect(requestOrbState({ inFlight: true, error: false, listening: true })).toBe('processing');
    expect(requestOrbState({ inFlight: false, error: false, listening: false })).toBe('idle');
  });
});
