// Pure helpers for the employee workspace (/me). No React here so they can be unit-tested.
import { ApiError } from './api';
import type { WeeklyBasis, WorkPrivacy, WeeklySectionKey } from './api';
import type { Epistemic } from './api';

export type Tone = 'slate' | 'red' | 'amber' | 'emerald' | 'indigo';

const BASIS: Record<WeeklyBasis, { label: string; tone: Tone }> = {
  verified: { label: 'Verified', tone: 'emerald' },
  'recorded statement': { label: 'Recorded statement', tone: 'indigo' },
  inference: { label: 'Inference', tone: 'amber' },
  unverified: { label: 'Unverified', tone: 'red' },
};
/** Label and colour for a weekly-summary item's basis. Unknown values are shown as Unverified, never as Verified. */
export function basisLabel(basis: string | null | undefined): { label: string; tone: Tone } {
  return BASIS[(basis ?? '') as WeeklyBasis] ?? BASIS.unverified;
}

const EPISTEMIC: Record<Epistemic, { label: string; tone: Tone }> = {
  observed: { label: 'Observed', tone: 'emerald' },
  stated: { label: 'Stated', tone: 'indigo' },
  inferred: { label: 'Inferred', tone: 'amber' },
  unverified: { label: 'Unverified', tone: 'red' },
};
export function epistemicLabel(e: string | null | undefined): { label: string; tone: Tone } {
  return EPISTEMIC[(e ?? '') as Epistemic] ?? EPISTEMIC.unverified;
}

const PRIVACY: Record<WorkPrivacy, string> = {
  private: 'Private', team: 'Team', project: 'Project', organisation: 'Organisation',
};
export function privacyLabel(p: string | null | undefined): string {
  return PRIVACY[(p ?? '') as WorkPrivacy] ?? 'Private';
}
export const PRIVACY_OPTIONS: { value: WorkPrivacy; label: string }[] = [
  { value: 'private', label: 'Private — only you' },
  { value: 'team', label: 'Team' },
  { value: 'project', label: 'Project members' },
  { value: 'organisation', label: 'Organisation' },
];

export const WEEKLY_SECTIONS: WeeklySectionKey[] = [
  'completed', 'in_progress', 'outstanding', 'commitments', 'blockers', 'decisions', 'upcoming_deadlines', 'notes',
];
const SECTION_LABELS: Record<WeeklySectionKey, string> = {
  completed: 'Completed', in_progress: 'In progress', outstanding: 'Outstanding', commitments: 'Commitments',
  blockers: 'Blockers', decisions: 'Decisions', upcoming_deadlines: 'Upcoming deadlines', notes: 'Notes',
};
export function sectionLabel(key: string): string {
  return SECTION_LABELS[key as WeeklySectionKey] ?? key.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}

/** "table #id" text for an evidence reference. */
export function evidenceRef(e: { table: string; id?: string | number | null }): string {
  return e.id === undefined || e.id === null || e.id === '' ? e.table : `${e.table} #${e.id}`;
}

/** Normalise an evidence value that may be null, a single object or a list. */
export function evidenceList<T extends { table: string }>(ev: T[] | T | null | undefined): T[] {
  if (!ev) return [];
  return Array.isArray(ev) ? ev.filter((x) => x && typeof x.table === 'string') : typeof ev.table === 'string' ? [ev] : [];
}

export type WorkspaceErrorKind = 'unmapped' | 'forbidden' | 'other';
export function workspaceErrorKind(err: unknown): WorkspaceErrorKind {
  if (err instanceof ApiError || (err && typeof err === 'object' && 'status' in err)) {
    const e = err as { status: number; code?: string };
    if (e.status === 403 && e.code === 'unmapped_account') return 'unmapped';
    if (e.status === 403) return 'forbidden';
  }
  return 'other';
}

/** Idempotency key for POST /api/me/journal: [A-Za-z0-9_-]{4,64}. */
export function newClientKey(): string {
  const c = (globalThis as { crypto?: { randomUUID?: () => string } }).crypto;
  if (c?.randomUUID) return c.randomUUID().replace(/-/g, '');
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`.replace(/[^A-Za-z0-9_-]/g, '');
}

export const ASSISTANT_SUGGESTIONS = [
  'Give me my weekly work update',
  'What is blocking my work?',
  'Help me resume a project — handover',
];
