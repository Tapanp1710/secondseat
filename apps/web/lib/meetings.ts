// Pure helpers for the meeting companion (/meetings). No React here so they can be unit-tested.
import { ApiError } from './api';
import type {
  CaptureKind, CaptureStatus, ClientRequest, Id, IdentityStatus, InsightBasis, InsightKind, MeetingMode, MeetingParticipantIn,
} from './api';
import type { Tone } from './workspace';
import { ORG_TIME_ZONE } from './format';

export const MODE_QUESTION = 'What type of meeting is this?';

export const MEETING_MODES: { value: MeetingMode; label: string; description: string }[] = [
  {
    value: 'internal', label: 'Internal team meeting',
    description: 'SecondSeat may answer direct questions and correct verified factual errors aloud; everything else comes to you privately.',
  },
  {
    value: 'client', label: 'Client or external meeting',
    description: 'Insights go only to you and are never shown or said to the client.',
  },
  {
    value: 'confidential', label: 'Confidential or restricted meeting',
    description: 'Restricted: everything stays private to you and nothing is captured as a commitment, decision or request.',
  },
  {
    value: 'off', label: 'Do not activate SecondSeat',
    description: 'SecondSeat stays off: nothing is recorded, analysed or captured.',
  },
];

const MODE_BADGE: Record<MeetingMode, { label: string; tone: Tone }> = {
  internal: { label: 'Internal', tone: 'indigo' },
  client: { label: 'Client', tone: 'amber' },
  confidential: { label: 'Confidential', tone: 'red' },
  off: { label: 'SecondSeat off', tone: 'slate' },
};
/** Short badge for a meeting mode. Unknown modes are shown neutrally. */
export function modeBadge(mode: string | null | undefined): { label: string; tone: Tone } {
  return MODE_BADGE[(mode ?? '') as MeetingMode] ?? { label: 'Unknown mode', tone: 'slate' };
}
/** The one-line explanation of what SecondSeat does in a mode. */
export function modeDescription(mode: string | null | undefined): string {
  return MEETING_MODES.find((m) => m.value === mode)?.description ?? '';
}
/** Client and confidential meetings: everything SecondSeat produces is private to the organiser. */
export function isPrivateMode(mode: string | null | undefined): boolean {
  return mode === 'client' || mode === 'confidential';
}

export const CONSENT_TEXT = 'Everyone in this meeting has been told SecondSeat is listening and has agreed';
export const MIC_NOTE = 'Only your microphone is heard; other participants are not captured.';
export const MEET_IMPORT_NOTE = 'Live Google Meet capture is not available. Export the transcript from Google Meet (REST API v2 JSON) after the meeting and import it here.';

const KIND: Record<InsightKind, { label: string; tone: Tone }> = {
  CORRECTION: { label: 'CORRECTION', tone: 'red' },
  WARNING: { label: 'WARNING', tone: 'amber' },
  INSIGHT: { label: 'INSIGHT', tone: 'indigo' },
  EVIDENCE: { label: 'EVIDENCE', tone: 'slate' },
  SUGGESTED_RESPONSE: { label: 'SUGGESTED RESPONSE', tone: 'emerald' },
  ANSWER: { label: 'ANSWER', tone: 'indigo' },
  CLARIFY: { label: 'CLARIFY', tone: 'amber' },
  INJECTION_IGNORED: { label: 'IGNORED INSTRUCTION', tone: 'slate' },
};
export function insightKindLabel(kind: string | null | undefined): { label: string; tone: Tone } {
  return KIND[(kind ?? '') as InsightKind] ?? { label: (kind ?? 'NOTE').replace(/_/g, ' '), tone: 'slate' };
}

const BASIS: Record<InsightBasis, { label: string; tone: Tone }> = {
  verified: { label: 'Verified', tone: 'emerald' },
  inferred: { label: 'Inferred, not confirmed', tone: 'amber' },
};
/** Basis of an insight. Unknown values are shown as Inferred, never as Verified. */
export function insightBasisLabel(basis: string | null | undefined): { label: string; tone: Tone } {
  return BASIS[(basis ?? '') as InsightBasis] ?? BASIS.inferred;
}

const IDENTITY: Record<IdentityStatus, { label: string; tone: Tone }> = {
  verified: { label: 'Verified', tone: 'emerald' },
  claimed: { label: 'Claimed', tone: 'amber' },
  unverified: { label: 'Unverified', tone: 'red' },
};
/** Identity badge for a participant. Unknown or missing values are Unverified. */
export function identityLabel(s: string | null | undefined): { label: string; tone: Tone } {
  return IDENTITY[(s ?? '') as IdentityStatus] ?? IDENTITY.unverified;
}

const CAPTURE_KIND: Record<CaptureKind, string> = {
  commitment: 'Commitment', decision: 'Decision', client_request: 'Client request', blocker: 'Blocker', follow_up: 'Follow-up',
  commitment_change: 'Change to a commitment',
};
export function captureKindLabel(k: string | null | undefined): string {
  return CAPTURE_KIND[(k ?? '') as CaptureKind] ?? (k ?? '').replace(/_/g, ' ');
}
const CAPTURE_STATUS: Record<CaptureStatus, { label: string; tone: Tone }> = {
  proposed: { label: 'Proposed', tone: 'amber' },
  confirmed: { label: 'Confirmed', tone: 'emerald' },
  discarded: { label: 'Discarded', tone: 'slate' },
};
export function captureStatusLabel(s: string | null | undefined): { label: string; tone: Tone } {
  return CAPTURE_STATUS[(s ?? '') as CaptureStatus] ?? { label: s || 'Unknown', tone: 'slate' };
}

/** "87%" for a 0–1 confidence; "—" when missing. */
export function confidencePct(c: number | string | null | undefined): string {
  const n = typeof c === 'string' ? Number(c) : c;
  if (n === null || n === undefined || Number.isNaN(n)) return '—';
  return `${Math.round(Math.max(0, Math.min(1, n)) * 100)}%`;
}

export type StartForm = {
  title: string; mode: MeetingMode | ''; consent: boolean; projectId: string; clientId: string;
};
/** Why Start is disabled (empty string when the meeting can be started). */
export function startBlocker(f: StartForm): string {
  if (!f.mode) return 'Choose the type of meeting.';
  if (!f.title.trim()) return 'Give the meeting a title.';
  if (f.mode !== 'off' && !f.consent) return 'Confirm that everyone has been told and has agreed.';
  if (f.mode === 'client' && !f.clientId) return 'Choose the client for a client meeting.';
  return '';
}

/** Clients known from the client requests on my projects, optionally limited to one project. */
export function clientsFor(requests: Pick<ClientRequest, 'client' | 'client_id' | 'project_id'>[], projectId?: Id | null): { id: Id; name: string }[] {
  const seen = new Map<string, { id: Id; name: string }>();
  for (const r of requests) {
    if (r.client_id === undefined || r.client_id === null) continue;
    if (projectId !== undefined && projectId !== null && projectId !== '' && String(r.project_id) !== String(projectId)) continue;
    if (!seen.has(String(r.client_id))) seen.set(String(r.client_id), { id: r.client_id, name: r.client });
  }
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
}

/** Identity a new participant will get, mirroring the server's rule (preview only; the server decides). */
export function expectedIdentity(p: MeetingParticipantIn): IdentityStatus {
  if (p.external) return p.display_name?.trim() ? 'claimed' : 'unverified';
  return p.employee_id !== undefined && p.employee_id !== null ? 'verified' : 'claimed';
}

export type MeetingErrorKind = 'unmapped' | 'forbidden' | 'not_found' | 'other';
export function meetingErrorKind(err: unknown): MeetingErrorKind {
  if (err instanceof ApiError || (err && typeof err === 'object' && 'status' in err)) {
    const e = err as { status: number; code?: string };
    if (e.status === 403 && e.code === 'unmapped_account') return 'unmapped';
    if (e.status === 403) return 'forbidden';
    if (e.status === 404) return 'not_found';
  }
  return 'other';
}

/** Message for a failed meeting action: the server's message is shown for 403/409/422. */
export function meetingActionError(err: unknown, fallback = 'Something went wrong.'): string {
  if (err instanceof ApiError || (err && typeof err === 'object' && 'status' in err)) {
    const e = err as { status: number; code?: string; message?: string };
    if (e.status === 403 && e.code === 'unmapped_account') return "Your account isn't linked to an employee record.";
    if (e.message) return e.message;
  }
  return fallback;
}

/** Parse a Google Meet REST v2 transcript export. Throws a readable Error when it isn't one. */
export function parseMeetExport(textContent: string): Record<string, unknown> {
  let v: unknown;
  try { v = JSON.parse(textContent); } catch { throw new Error('That file is not valid JSON.'); }
  if (!v || typeof v !== 'object' || Array.isArray(v) || !Array.isArray((v as { entries?: unknown }).entries)) {
    throw new Error('Expected a Google Meet transcript export with "participants" and "entries".');
  }
  return v as Record<string, unknown>;
}

/** Event time vs recorded time (ADR-008). Event times are shown on the organisation's clock and timezone; when the record
 * was written on a different day (late ingestion, or the real clock running ahead of the organisation's date) that is
 * said, and a row without an event time is never presented as one. */
export type Timed = { occurred_at: string | null; recorded_at: string | null; time_basis: 'event' | 'recorded' | string };
export function eventTimeLabel(t: Timed, timeZone: string = ORG_TIME_ZONE): string {
  const fmt = (s: string, withTime: boolean) => {
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return s;
    return d.toLocaleString('en-IN', {
      day: '2-digit', month: 'short', year: 'numeric', ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}), timeZone: timeZone || ORG_TIME_ZONE,
    });
  };
  if (t.time_basis !== 'event') return t.recorded_at ? `${fmt(t.recorded_at, true)} (recorded time; no event time)` : '—';
  if (!t.occurred_at) return '—';
  const ev = fmt(t.occurred_at, true);
  const evDay = fmt(t.occurred_at, false);
  const recDay = t.recorded_at ? fmt(t.recorded_at, false) : null;
  return recDay && recDay !== evDay ? `${ev} · recorded ${recDay}` : ev;
}

export const UNKNOWN_SPEAKER = 'Unknown speaker';
/** Name shown for who said a turn. A missing, blank or "unknown" label is shown as Unknown speaker: never blank, never guessed. */
export function speakerName(label: string | null | undefined): string {
  const v = (label ?? '').trim();
  return !v || /^unknown( speaker)?$/i.test(v) ? UNKNOWN_SPEAKER : v;
}

/** Long transcripts are capped: the latest `limit` turns are shown and the rest are behind "show earlier". */
export const TRANSCRIPT_PAGE = 100;
export function transcriptWindow<T>(items: T[], limit: number = TRANSCRIPT_PAGE): { visible: T[]; hidden: number } {
  const n = Math.max(0, Math.floor(limit));
  if (items.length <= n) return { visible: items, hidden: 0 };
  return { visible: items.slice(items.length - n), hidden: items.length - n };
}
