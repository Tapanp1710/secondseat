// Client-side checks that mirror the API's Pydantic limits, so a request the server would refuse with 422 is caught first.

/** The API's length limits for free-text fields the web app sends (apps/api/secondseat/routers/api.py). */
export const LIMITS = {
  proposal: { min: 5, max: 2000 },   // ReviewIn.proposal
  outcome: { min: 2, max: 2000 },    // OutcomeIn.outcome
  finalNote: { min: 0, max: 2000 },  // FinalIn.note
} as const;

/** '' when the trimmed text fits [min, max]; otherwise a message saying what to change. */
export function lengthProblem(value: string, limit: { min: number; max: number }, what: string): string {
  const n = value.trim().length;
  if (n < limit.min) return `${what} must be at least ${limit.min} characters.`;
  if (n > limit.max) return `${what} must be at most ${limit.max} characters (currently ${n}).`;
  return '';
}
