// Sunday never speaks: it is an invisible observer at the counter (customers would hear it, and the live microphone could
// pick it up) and everywhere else it answers in text. So there is no "speaking" state; the orb only shows what is real.
export type OrbState = 'idle' | 'listening' | 'processing' | 'confirmation' | 'error';
export const ORB_STATES: readonly OrbState[] = ['idle', 'listening', 'processing', 'confirmation', 'error'];

export type CounterOrbInput = {
  error: boolean;
  capturing: boolean;       // live capture is really running
  processing: boolean;      // server has pending work (upload backlog or a line being processed)
  pendingDecisions: number;  // decisions waiting for a human (status pending on the server)
  serverPendingJobs?: number; // STT jobs the server reports as still running
};

/** Counter page inputs to orb state. The orb shows what Sunday is doing right now:
 * error > processing > listening > confirmation (decisions waiting, nothing else happening) > idle.
 * Waiting decisions never mask live listening: while the microphone is capturing, the orb says so. */
export function counterOrbState(i: CounterOrbInput): OrbState {
  if (i.error) return 'error';
  if (i.processing || (i.serverPendingJobs ?? 0) > 0) return 'processing';
  if (i.capturing) return 'listening';
  if (i.pendingDecisions > 0) return 'confirmation';
  return 'idle';
}

/** Pages where Sunday only answers requests (Ask, sign-in): working only while a request is really in flight,
 * error only after one really failed, otherwise idle. Never listening or asking for confirmation. */
export function requestOrbState(i: { inFlight: boolean; error: boolean }): OrbState {
  if (i.inFlight) return 'processing';
  if (i.error) return 'error';
  return 'idle';
}
