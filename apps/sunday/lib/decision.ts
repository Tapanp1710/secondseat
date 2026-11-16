// Pure helpers for how a Kirana sale decision is described (owner decisions 1 and 2). No React, no fetch.
import type { Decision, DecisionEvent, PriceChange } from './api';
import { formatPaiseShort } from './format';

export type AgreementInfo = { label: string; tone: 'red' | 'amber'; explain: string };

/** The badge a person reads first. null when the customer agreed to these terms. */
export function agreementInfo(d: Pick<Decision, 'agreement'>): AgreementInfo | null {
  if (d.agreement === 'not_agreed') {
    return { label: 'Not agreed', tone: 'amber', explain: 'The customer did not accept this price. Nothing is recorded unless you approve these exact terms.' };
  }
  if (d.agreement === 'revised_unaccepted') {
    return {
      label: 'Not agreed: price revised', tone: 'red',
      explain: 'The price was changed after an agreement and the customer has not accepted the new price. Any earlier approval no longer applies. '
        + 'It cannot be recorded until the customer accepts; if they did and Sunday missed it, reject this and record the sale by hand.',
    };
  }
  if (d.agreement !== 'agreed') return { label: 'Agreement unknown', tone: 'amber', explain: 'Sunday cannot tell whether the customer agreed. Treat it as not agreed.' };
  return null;
}

/** A revised price nobody accepted yet can never be confirmed (the API answers 409 revision_not_accepted). */
export function confirmBlockedReason(d: Pick<Decision, 'agreement' | 'status'>): string | null {
  if (d.agreement === 'revised_unaccepted') return 'Waiting for the customer to accept the revised price. It cannot be confirmed yet.';
  return null;
}

/** "₹35 → ₹40 total, said by the shopkeeper" / "Customer accepted ₹40". Never invents a price that is missing. */
export function priceChangeText(c: PriceChange, unit: string): string {
  const basis = (b: string | null | undefined) => (b === 'total' ? ' total' : b === 'per_unit' ? `/${unit}` : '');
  const price = (p: number | null | undefined, b: string | null | undefined) => (typeof p === 'number' ? `${formatPaiseShort(p)}${basis(b)}` : 'an unknown price');
  if (c.action === 'revision_accepted') return `Customer accepted the revised price ${price(c.to_price_paise, c.to_basis)}`;
  const who = c.by === 'customer' ? ', said by the customer' : c.by === 'shopkeeper' ? ', said by the shopkeeper' : '';
  return `Price changed after the agreement: ${price(c.from_price_paise, c.from_basis)} → ${price(c.to_price_paise, c.to_basis)}${who}`;
}

const ACTION_LABEL: Record<string, string> = {
  created: 'Proposed by Sunday', updated_by_conversation: 'Updated from the conversation', price_revised: 'Price revised (approval reset)',
  revision_accepted: 'Customer accepted the revised price', edited: 'Edited', confirmed: 'Confirmed and recorded', rejected: 'Rejected',
  deferred: 'Kept for later', clarification_requested: 'Clarification requested', stale: 'Could not be recorded (stale)',
  revised_after_completion: 'Price revised after the sale was recorded (nothing changed)',
};

/** One history line from an sd.decision_events row: what happened, the version change and the note or reason if any. */
export function historyText(e: DecisionEvent): string {
  const det = (e.detail ?? {}) as Record<string, unknown>;
  const parts = [ACTION_LABEL[e.action] ?? e.action.replace(/_/g, ' ')];
  const from = det.from as Record<string, unknown> | undefined;
  const to = det.to as Record<string, unknown> | undefined;
  if (from && to && typeof from.unit_price_paise === 'number' && typeof to.unit_price_paise === 'number' && from.unit_price_paise !== to.unit_price_paise) {
    parts.push(`${formatPaiseShort(from.unit_price_paise)} → ${formatPaiseShort(to.unit_price_paise)}`);
  }
  if (to && typeof to.version === 'number') parts.push(`now version ${to.version}`);
  if (det.withdrawn) parts.push('the customer withdrew');
  for (const k of ['reason', 'note']) if (typeof det[k] === 'string' && det[k]) parts.push(String(det[k]));
  if (typeof det.order_id === 'number') parts.push(`order ${det.order_id}`);
  return parts.join(' · ');
}
