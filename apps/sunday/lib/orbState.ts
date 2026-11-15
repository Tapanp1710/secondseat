export type OrbState = 'idle' | 'listening' | 'processing' | 'speaking' | 'confirmation' | 'error';

export type CounterOrbInput = {
  error: boolean;
  capturing: boolean;       // live capture is really running
  speaking?: boolean;       // Sunday itself is speaking
  processing: boolean;      // server has pending work (upload backlog or a line being processed)
  pendingDecisions: number; // decisions waiting for a human
};

/** Counter page inputs to orb state. Priority: error > confirmation > processing > speaking > listening > idle. */
export function counterOrbState(i: CounterOrbInput): OrbState {
  if (i.error) return 'error';
  if (i.pendingDecisions > 0) return 'confirmation';
  if (i.processing) return 'processing';
  if (i.speaking) return 'speaking';
  if (i.capturing) return 'listening';
  return 'idle';
}
