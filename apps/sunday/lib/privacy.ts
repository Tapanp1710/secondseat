// Consent withdrawal (POST /conversations/{cid}/redact, sunday/privacy.py). Pure helpers; no React, no fetch.

export const REDACTION_MARKER = "[removed at the owner's request: consent withdrawn]";
export const DEFAULT_REDACT_REASON = 'consent withdrawn';
const KEY_RE = /^[A-Za-z0-9_.:-]{8,80}$/;

/** The request body exactly as the API validates it: reason 1..300 characters (whitespace collapsed), a key of 8..80
 * characters of [A-Za-z0-9_.:-], and confirm: true (the API answers 422 confirmation_required without it). */
export function redactRequest(reason: string, key: string): { body: { reason: string; idempotency_key: string; confirm: true } | null; error: string } {
  const r = reason.replace(/\s+/g, ' ').trim();
  if (!r) return { body: null, error: 'Give a reason (for example: consent withdrawn).' };
  if (r.length > 300) return { body: null, error: 'The reason is too long (at most 300 characters).' };
  if (!KEY_RE.test(key)) return { body: null, error: 'Internal error: invalid request key. Reload the page and try again.' };
  return { body: { reason: r, idempotency_key: key, confirm: true }, error: '' };
}

export function isRedacted(c: { redacted_at?: string | null } | null | undefined): boolean {
  return !!c?.redacted_at;
}

/** Owners only, and only once: a removed conversation has nothing left to remove. */
export function canRedact(isOwner: boolean, c: { redacted_at?: string | null } | null | undefined): boolean {
  return isOwner && !!c && !isRedacted(c);
}
