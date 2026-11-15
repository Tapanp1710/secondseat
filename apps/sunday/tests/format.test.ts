import { describe, expect, it } from 'vitest';
import { describeSale, formatPaise, formatPaiseShort, formatQty, lineTotalPaise, parseScript, qtyStepMilli } from '../lib/format';
import { counterOrbState } from '../lib/orbState';

describe('money and quantity', () => {
  it('formats paise', () => {
    expect(formatPaise(5500)).toBe('₹55.00');
    expect(formatPaise(5)).toBe('₹0.05');
    expect(formatPaise(123456789)).toBe('₹12,34,567.89');
    expect(formatPaiseShort(5500)).toBe('₹55');
    expect(formatPaise(null)).toBe('—');
  });
  it('formats quantity', () => {
    expect(formatQty(1500, 'kg')).toBe('1.5 kg');
    expect(formatQty(1000, 'kg')).toBe('1 kg');
    expect(formatQty(2000, 'piece')).toBe('2 pcs');
    expect(formatQty(500, 'l')).toBe('0.5 l');
  });
  it('steps and totals', () => {
    expect(qtyStepMilli('kg')).toBe(500);
    expect(qtyStepMilli('piece')).toBe(1000);
    expect(lineTotalPaise(1500, 6000)).toBe(9000);
  });
  it('describes the exact sale', () => {
    expect(describeSale({ product_name: 'Potatoes', qty_milli: 1000, unit: 'kg', unit_price_paise: 5500, total_paise: 5500 }))
      .toBe('Record sale: 1 kg Potatoes at ₹55/kg = ₹55');
  });
  it('parses scripted lines', () => {
    const r = parseScript('customer: I need one kg of potatoes for 50 rupees\nshopkeeper: It is 60\nnoise\n');
    expect(r).toEqual([
      { role: 'customer', text: 'I need one kg of potatoes for 50 rupees' },
      { role: 'shopkeeper', text: 'It is 60' },
    ]);
  });
});

describe('counterOrbState', () => {
  const base = { error: false, capturing: false, processing: false, pendingDecisions: 0 };
  it('idle when nothing is happening', () => expect(counterOrbState(base)).toBe('idle'));
  it('listening only while capturing', () => expect(counterOrbState({ ...base, capturing: true })).toBe('listening'));
  it('processing beats listening', () => expect(counterOrbState({ ...base, capturing: true, processing: true })).toBe('processing'));
  it('pending decisions give confirmation when nothing else is happening', () => expect(counterOrbState({ ...base, pendingDecisions: 2 })).toBe('confirmation'));
  it('waiting decisions never mask live listening', () => expect(counterOrbState({ ...base, capturing: true, pendingDecisions: 2 })).toBe('listening'));
  it('speaking only while Sunday actually speaks, and it beats listening', () => expect(counterOrbState({ ...base, capturing: true, speaking: true })).toBe('speaking'));
  it('error wins', () => expect(counterOrbState({ ...base, error: true, pendingDecisions: 1, processing: true })).toBe('error'));
});
