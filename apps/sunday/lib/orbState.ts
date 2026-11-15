export type OrbState = 'idle' | 'listening' | 'processing' | 'speaking' | 'confirmation' | 'error';

export type CounterOrbInput = {
  error: boolean;
  capturing: boolean;       // live capture is really running
  speaking?: boolean;       // Sunday itself is speaking (browser speech synthesis is actually playing)
  processing: boolean;      // server has pending work (upload backlog or a line being processed)
  pendingDecisions: number;
  serverPendingJobs?: number; // STT jobs the server reports as still running // decisions waiting for a human
};

/** Counter page inputs to orb state. The orb shows what Sunday is doing right now:
 * error > speaking > processing > listening > confirmation (decisions waiting, nothing else happening) > idle.
 * Waiting decisions never mask live listening: while the microphone is capturing, the orb says so. */
export function counterOrbState(i: CounterOrbInput): OrbState {
  if (i.error) return 'error';
  if (i.speaking) return 'speaking';
  if (i.processing || (i.serverPendingJobs ?? 0) > 0) return 'processing';
  if (i.capturing) return 'listening';
  if (i.pendingDecisions > 0) return 'confirmation';
  return 'idle';
}
