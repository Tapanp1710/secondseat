import { describe, expect, it } from 'vitest';
import { ApiError, confirmBody, errorText, type DecisionEvent } from '../lib/api';
import { agreementInfo, confirmBlockedReason, historyText, priceChangeText } from '../lib/decision';
import { decisionErrorMessage } from '../lib/transcript';

// Owner decisions 1 and 2 as the Kirana owner sees them. Shapes are the real API's (sunday/decisions.py _shape).

describe('agreement badge', () => {
  it('an unagreed quote is labelled "Not agreed"', () => {
    const a = agreementInfo({ agreement: 'not_agreed' });
    expect(a?.label).toBe('Not agreed');
    expect(a?.explain).toMatch(/did not accept/);
  });
  it('a revised price nobody accepted is "Not agreed" and says the old approval no longer applies', () => {
    const a = agreementInfo({ agreement: 'revised_unaccepted' });
    expect(a?.label).toMatch(/^Not agreed/);
    expect(a?.explain).toMatch(/earlier approval no longer applies/);
  });
  it('an agreed decision has no badge', () => expect(agreementInfo({ agreement: 'agreed' })).toBeNull());
  it('an unknown agreement value is never shown as agreed', () =>
    expect(agreementInfo({ agreement: 'maybe' as never })?.label).toMatch(/unknown/i));
});

describe('confirm is blocked only for a revised price not yet accepted', () => {
  it('revised_unaccepted cannot be confirmed', () =>
    expect(confirmBlockedReason({ agreement: 'revised_unaccepted', status: 'needs_clarification' })).toMatch(/accept the revised price/));
  it('not_agreed can be confirmed with explicit terms', () => expect(confirmBlockedReason({ agreement: 'not_agreed', status: 'pending' })).toBeNull());
  it('agreed can be confirmed', () => expect(confirmBlockedReason({ agreement: 'agreed', status: 'pending' })).toBeNull());
});

describe('confirm body always carries the shown terms', () => {
  it('every expected_* term is present, so a "Not agreed" decision is never refused with terms_required', () => {
    const terms = { product_id: 19, product_name: 'Sugar', qty_milli: 2000, unit: 'kg' as const, unit_price_paise: 4000, total_paise: 8000 };
    expect(confirmBody('k', 1, terms)).toEqual({
      idempotency_key: 'k', expected_version: 1, expected_product_id: 19, expected_qty_milli: 2000, expected_unit_price_paise: 4000, expected_total_paise: 8000,
    });
  });
});

describe('price history', () => {
  it('a revision shows old → new price with who said it', () => {
    expect(priceChangeText({ action: 'price_revised', at: '', by: 'shopkeeper', from_price_paise: 3500, from_basis: 'total', to_price_paise: 4000, to_basis: 'total' }, 'kg'))
      .toBe('Price changed after the agreement: ₹35 total → ₹40 total, said by the shopkeeper');
  });
  it('per-unit prices carry the unit', () => {
    expect(priceChangeText({ action: 'price_revised', at: '', from_price_paise: 3500, from_basis: 'per_unit', to_price_paise: 4000, to_basis: 'per_unit' }, 'kg'))
      .toBe('Price changed after the agreement: ₹35/kg → ₹40/kg');
  });
  it('the acceptance names the accepted price', () =>
    expect(priceChangeText({ action: 'revision_accepted', at: '', to_price_paise: 4000, to_basis: 'total' }, 'kg')).toBe('Customer accepted the revised price ₹40 total'));
  it('a missing price is never invented', () =>
    expect(priceChangeText({ action: 'price_revised', at: '', to_price_paise: 4000 }, 'kg')).toContain('an unknown price → ₹40'));
});

describe('decision history lines come from action/detail (the API never sends kind/type)', () => {
  const ev = (action: string, detail: Record<string, unknown> | null): DecisionEvent => ({ action, detail, at: '2026-11-16T22:07:42Z', actor: null });
  it('price_revised says the approval was reset, with the old and new price and version', () => {
    expect(historyText(ev('price_revised', { from: { unit_price_paise: 3500, version: 1 }, to: { unit_price_paise: 4000, version: 2 } })))
      .toBe('Price revised (approval reset) · ₹35 → ₹40 · now version 2');
  });
  it('rejected shows its reason; confirmed its order', () => {
    expect(historyText(ev('rejected', { reason: 'customer left' }))).toBe('Rejected · customer left');
    expect(historyText(ev('confirmed', { order_id: 9 }))).toBe('Confirmed and recorded · order 9');
  });
  it('an unknown action is shown readably, not as "event"', () => expect(historyText(ev('something_new', null))).toBe('something new'));
});

describe('decision errors are explained by code', () => {
  it('revision_not_accepted is not mistaken for a list-price change', () => {
    const e = new ApiError(409, 'revision_not_accepted', 'The customer has not accepted the revised price yet.');
    expect(errorText(e)).toMatch(/has not accepted the revised price/);
    expect(errorText(e)).not.toMatch(/price changed since (Kaira|Sunday) proposed/);
    expect(errorText(e)).toMatch(/reject this/);
  });
  it('version_mismatch says the decision changed (it is not "already handled")', () => {
    const e = new ApiError(409, 'version_mismatch', 'This decision changed since you looked at it. Review it again.');
    expect(errorText(e)).toMatch(/changed since you looked at it/);
    expect(errorText(e)).not.toMatch(/already handled/);
  });
  it('terms_required (422) explains that explicit terms are needed', () =>
    expect(errorText(new ApiError(422, 'terms_required', 'x'))).toMatch(/did not agree to this price/));
  it('terms_mismatch', () => expect(decisionErrorMessage('terms_mismatch')).toMatch(/not what this decision says now/));
  it('unknown codes fall back to the server message', () => {
    expect(decisionErrorMessage('whatever')).toBeNull();
    expect(errorText(new ApiError(400, 'whatever', 'Server says no.'))).toBe('Server says no.');
  });
});
