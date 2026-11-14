// Pure helpers for the manager console (/team). No React here so they can be unit-tested.
import { ApiError } from './api';
import type { Health, Id, Severity, TeamBasis } from './api';
import type { Tone } from './workspace';

const TEAM_BASIS: Record<TeamBasis, { label: string; tone: Tone }> = {
  verified: { label: 'Verified', tone: 'emerald' },
  'inference (stated rule)': { label: 'Inference (stated rule)', tone: 'amber' },
};
/** Label for a team-summary line's basis. Unknown values are never shown as Verified. */
export function teamBasisLabel(basis: string | null | undefined): { label: string; tone: Tone } {
  return TEAM_BASIS[(basis ?? '') as TeamBasis] ?? { label: 'Unverified', tone: 'red' };
}

const HEALTH: Record<Health, { label: string; tone: Tone }> = {
  red: { label: 'Red', tone: 'red' },
  amber: { label: 'Amber', tone: 'amber' },
  green: { label: 'Green', tone: 'emerald' },
};
/** Health badge. Unknown values are shown neutrally, never as green. */
export function healthLabel(h: string | null | undefined): { label: string; tone: Tone } {
  return HEALTH[(h ?? '') as Health] ?? { label: 'Unknown', tone: 'slate' };
}

const HEALTH_ORDER: Record<string, number> = { red: 0, amber: 1, green: 2 };
/** Projects worst-first (red, amber, green, unknown), then by days to due (soonest first, undated last). */
export function sortProjects<T extends { health: string; project: { days_to_due: number | null } }>(items: T[]): T[] {
  return [...items].sort((a, b) => {
    const h = (HEALTH_ORDER[a.health] ?? 3) - (HEALTH_ORDER[b.health] ?? 3);
    if (h) return h;
    const da = a.project.days_to_due ?? Number.POSITIVE_INFINITY;
    const db = b.project.days_to_due ?? Number.POSITIVE_INFINITY;
    return da === db ? 0 : da < db ? -1 : 1;
  });
}

const SEV_ORDER: Record<Severity, number> = { high: 0, medium: 1, low: 2 };
export function sortRisks<T extends { severity: string }>(items: T[]): T[] {
  return [...items].sort((a, b) => (SEV_ORDER[a.severity as Severity] ?? 3) - (SEV_ORDER[b.severity as Severity] ?? 3));
}

/** "due in 5 days" / "due today" / "3 days overdue" / "no due date". */
export function daysToDueText(days: number | null | undefined): string {
  if (days === null || days === undefined || Number.isNaN(days)) return 'no due date';
  if (days === 0) return 'due today';
  if (days > 0) return `due in ${days} day${days === 1 ? '' : 's'}`;
  const n = -days;
  return `${n} day${n === 1 ? '' : 's'} past due`;
}

/** "blocking #12 Title, #13 Other" for a bottleneck badge; empty when not blocking anyone. */
export function blockingText(items: { task_id: Id; title: string }[] | null | undefined): string {
  if (!items || !items.length) return '';
  return `blocking ${items.map((b) => `#${b.task_id} ${b.title}`).join(', ')}`;
}

export type TeamAccess = 'ok' | 'no_team' | 'unlinked' | 'error';
/** How the page should treat the overview result: a 403 means "no team" (or an unlinked account), never a crash. */
export function teamAccess(err: unknown): TeamAccess {
  if (!err) return 'ok';
  if (err instanceof ApiError || (typeof err === 'object' && err !== null && 'status' in err)) {
    const e = err as { status: number; code?: string };
    if (e.status === 403 && e.code === 'unmapped_account') return 'unlinked';
    if (e.status === 403) return 'no_team';
  }
  return 'error';
}

/** Message shown after a failed approve/reject. The server's message is shown for 403/409. */
export function decisionErrorMessage(err: unknown): string {
  if (err instanceof ApiError || (typeof err === 'object' && err !== null && 'status' in err)) {
    const e = err as { status: number; code?: string; message?: string };
    if (e.status === 403 && e.code === 'unmapped_account') return "Your account isn't linked to an employee record.";
    if (e.status === 403) return `Not allowed: ${e.message || 'you do not have authority to decide this request.'}`;
    if (e.status === 409) return e.message || 'This client request has already been decided.';
    if (e.message) return e.message;
  }
  return 'Could not record the decision.';
}

export const APPROVE_CONFIRM = 'Approving adds an approved scope item. It does not disclose anything to the client.';
export const REJECT_CONFIRM = 'Rejecting marks the request as rejected. It does not notify the client.';
