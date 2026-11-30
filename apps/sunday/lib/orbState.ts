// Kaira never speaks: it is an invisible observer at the counter (customers would hear it, and the live microphone could
// pick it up) and everywhere else it answers in text. So there is no "speaking" state; the orb only shows what is real.
//
// SHARED CONTRACT (round 10 orb work): every state below is set only from a genuine application fact. The page computes
// ONE OrbState with counterOrbState / requestOrbState and passes it to <Orb>; the orb never decides state on its own.
//   idle                   nothing happening; microphone off
//   requesting_permission  the user pressed Speak / Start listening; the browser has not yet granted or refused the mic
//   listening              a microphone is really capturing (browser speech recognition or server live capture)
//   paused                 the user paused the line; the microphone is OFF (released) until they resume
//   processing             a request or server job is really in flight
//   understanding          brief: the server just returned new negotiation results (set by the page for ~1.5 s)
//   confirmation           proposed sale(s) waiting for the owner's approval (pending decisions on the server)
//   approved               brief: the server answered a confirm with success (decision confirmed, order written)
//   applied                calm: stock / revenue were read back from the database after the approval
//   permission_denied      the browser refused the microphone; typing and dictation still work
//   error                  a real error; the message and a retry are shown next to the orb
export type OrbState =
  | 'idle' | 'requesting_permission' | 'listening' | 'paused' | 'processing' | 'understanding'
  | 'confirmation' | 'approved' | 'applied' | 'permission_denied' | 'error' | 'speaking';

export const ORB_STATES: readonly OrbState[] = [
  'idle', 'requesting_permission', 'listening', 'paused', 'processing', 'understanding',
  'confirmation', 'approved', 'applied', 'permission_denied', 'error', 'speaking',
];

/** Short status line shown under the orb (role=status). Text and orb always come from the same state. */
export const ORB_STATUS_TEXT: Record<OrbState, string> = {
  idle: 'Ready. Not listening.',
  requesting_permission: 'Waiting for microphone permission…',
  listening: 'Listening to the counter',
  paused: 'Paused. Microphone off.',
  processing: 'Processing what it heard',
  understanding: 'Reviewing the conversation',
  confirmation: 'Awaiting owner approval',
  approved: 'Approved. Sale recorded.',
  applied: 'Sale applied. Stock and revenue updated.',
  permission_denied: 'Microphone blocked. Allow it in the browser, or type the line.',
  error: 'Something went wrong. See the message below.',
  speaking: 'Kaira is speaking',
};

/** Accessible name of the orb graphic (the status line is the primary text channel). */
export const ORB_LABEL: Record<OrbState, string> = {
  idle: 'Kaira is idle',
  requesting_permission: 'Kaira is waiting for microphone permission',
  listening: 'Kaira is listening',
  paused: 'Kaira is paused, microphone off',
  processing: 'Kaira is working',
  understanding: 'Kaira is reviewing the conversation',
  confirmation: 'Kaira needs your approval',
  approved: 'Approved',
  applied: 'Sale applied',
  permission_denied: 'Microphone blocked',
  error: 'Kaira has an error',
  speaking: 'Kaira is speaking',
};

export type CounterOrbInput = {
  error: boolean;
  capturing: boolean;          // a microphone is really capturing (browser speech recognition or server live capture)
  processing: boolean;         // a request or server job is in flight (upload backlog, a line being added, ending, confirming)
  pendingDecisions: number;    // decisions waiting for a human (status pending on the server)
  serverPendingJobs?: number;  // STT jobs the server reports as still running
  requestingPermission?: boolean; // the user asked for the mic and the browser has not answered yet
  permissionDenied?: boolean;  // the browser refused the mic (cleared when the user retries)
  paused?: boolean;            // the user paused the line; the mic is released
  understanding?: boolean;     // brief, set by the page right after the server returned new negotiation results
  outcome?: 'approved' | 'applied' | null; // set only after the confirm response / the database read-back
};

/** Counter page inputs to orb state, highest priority first:
 * error > permission_denied > processing > requesting_permission > listening > paused > understanding > approved
 *   > confirmation (decisions waiting) > applied > idle.
 * Waiting decisions never mask live listening: while the microphone is capturing, the orb says so. A success state is
 * only shown after the server confirmed it (approved) or the database was read back (applied). */
export function counterOrbState(i: CounterOrbInput): OrbState {
  if (i.error) return 'error';
  if (i.permissionDenied) return 'permission_denied';
  if (i.processing || (i.serverPendingJobs ?? 0) > 0) return 'processing';
  if (i.requestingPermission) return 'requesting_permission';
  if (i.capturing) return 'listening';
  if (i.paused) return 'paused';
  if (i.understanding) return 'understanding';
  if (i.outcome === 'approved') return 'approved';
  if (i.pendingDecisions > 0) return 'confirmation';
  if (i.outcome === 'applied') return 'applied';
  return 'idle';
}

/** Pages where Kaira only answers requests (Ask, sign-in): working only while a request is really in flight,
 * listening only while the Ask microphone is really on, error only after a request really failed, otherwise idle.
 * Never asks for confirmation. */
export function requestOrbState(i: { inFlight: boolean; error: boolean; listening?: boolean }): OrbState {
  if (i.inFlight) return 'processing';
  if (i.listening) return 'listening';
  if (i.error) return 'error';
  return 'idle';
}
