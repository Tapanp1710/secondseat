import { describe, expect, it } from 'vitest';
import type { ProductReorder, ReorderCalc } from '../lib/api';
import { validateAlertSettings } from '../lib/alertSettings';
import { reorderBreakdown, reorderFormFrom, validateProductReorder } from '../lib/reorder';
import { formatFigure, languageLabel } from '../lib/sunday';

const calc = (o: Partial<ReorderCalc> = {}): ReorderCalc => ({
  daily_rate_milli: 2500, window_days: 14, history_days: 14, first_record: null, sold_milli: 35000, basis: 'sales_full_window',
  cover_days: 14, demand_milli: 35000, low_stock_milli: 5000, level_multiplier: 2, level_target_milli: 10000, target_milli: 35000,
  stock_milli: 4000, reserved_milli: 0, usable_stock_milli: 4000, incoming_milli: 0, draft_po_milli: 0, draft_po_count: 0,
  need_milli: 31000, pack_size_milli: 5000, rounding: 'pack', unit: 'kg', suggested_qty_milli: 35000, notes: [], explanation: '', rule: 'r', ...o,
});
const rows = (c: ReorderCalc) => Object.fromEntries(reorderBreakdown(c));

describe('reorder explanation shows every input of the shared calculation', () => {
  it('rate, history, target, stock, incoming, pack and order', () => {
    const r = rows(calc());
    expect(r['Daily rate']).toBe('2.5 kg/day = 35 kg sold ÷ 14 days');
    expect(r['Sales history']).toBe('14 of 14 days');
    expect(r['Target']).toMatch(/^35 kg/);
    expect(r['Low-stock level']).toBe('2 × 5 kg = 10 kg');
    expect(r['Usable stock']).toBe('4 kg');
    expect(r['Confirmed incoming']).toBe('0 kg');
    expect(r['Pack size']).toBe('5 kg');
    expect(r['Order']).toBe('35 kg');
  });
  it('no sales history never invents a rate', () => {
    expect(rows(calc({ basis: 'no_sales_history', daily_rate_milli: 0, sold_milli: 0, history_days: 0 }))['Daily rate']).toMatch(/^0 \(no completed sales/);
  });
  it('drafts are listed but marked as not subtracted; no pack for pieces means whole units', () => {
    const r = rows(calc({ unit: 'piece', pack_size_milli: null, draft_po_milli: 3000, draft_po_count: 1 }));
    expect(r['Draft purchase orders']).toMatch(/not subtracted/);
    expect(r['Pack size']).toBe('none (whole pieces)');
  });
});

const current: ProductReorder = { reorder_cover_days: null, reorder_level_multiplier: null, pack_size_milli: null,
  reorder_rule_in_effect: { cover_days: 14, level_multiplier: 2, pack_size_milli: null, source: 'business' } };

describe('product reorder settings match the API validation', () => {
  it('valid values are sent in API units, only when changed', () => {
    expect(validateProductReorder({ cover: '21', mult: '2.5', pack: '5' }, current, 'kg'))
      .toEqual({ body: { reorder_cover_days: 21, reorder_level_multiplier: 2.5, pack_size_milli: 5000 }, errors: [] });
    expect(validateProductReorder({ cover: '', mult: '', pack: '' }, current, 'kg')).toEqual({ body: {}, errors: [] });
  });
  it('an emptied box clears the override with null', () => {
    const set = { ...current, reorder_cover_days: 21, reorder_level_multiplier: 2.5, pack_size_milli: 5000 };
    expect(reorderFormFrom(set)).toEqual({ cover: '21', mult: '2.5', pack: '5' });
    expect(validateProductReorder({ cover: '', mult: '', pack: '' }, set, 'kg').body)
      .toEqual({ reorder_cover_days: null, reorder_level_multiplier: null, pack_size_milli: null });
  });
  it('out-of-range or malformed values are refused with a reason and nothing is sent', () => {
    for (const f of [{ cover: '0', mult: '', pack: '' }, { cover: '91', mult: '', pack: '' }, { cover: '1.5', mult: '', pack: '' },
      { cover: '', mult: '0.9', pack: '' }, { cover: '', mult: '10.5', pack: '' }, { cover: '', mult: '2.25', pack: '' },
      { cover: '', mult: '', pack: '0' }, { cover: '', mult: '', pack: '-1' }, { cover: '', mult: '', pack: 'abc' }]) {
      const v = validateProductReorder(f, current, 'kg');
      expect(v.errors.length, JSON.stringify(f)).toBe(1);
      expect(v.body).toEqual({});
    }
  });
  it('a pack of pieces must be whole pieces (the API refuses 1.5 pieces)', () => {
    expect(validateProductReorder({ cover: '', mult: '', pack: '1.5' }, current, 'piece').errors[0]).toMatch(/whole number of pieces/);
    expect(validateProductReorder({ cover: '', mult: '', pack: '12' }, current, 'piece').body).toEqual({ pack_size_milli: 12000 });
  });
});

describe('alert settings include the business reorder rule', () => {
  it('cover days are whole numbers 1..90', () => {
    expect(validateAlertSettings({ reorder_cover_days: 90 }).body).toEqual({ reorder_cover_days: 90 });
    expect(validateAlertSettings({ reorder_cover_days: 91 }).errors[0]).toMatch(/between 1 and 90/);
    expect(validateAlertSettings({ reorder_cover_days: 2.5 }).errors[0]).toMatch(/whole number/);
  });
  it('the level multiplier takes one decimal, 1.0..10.0', () => {
    expect(validateAlertSettings({ reorder_level_multiplier: 2.5 }).body).toEqual({ reorder_level_multiplier: 2.5 });
    expect(validateAlertSettings({ reorder_level_multiplier: 2.55 }).errors[0]).toMatch(/one decimal/);
    expect(validateAlertSettings({ reorder_level_multiplier: 0.5 }).errors[0]).toMatch(/between 1 and 10/);
  });
});

describe('Ask figures and language', () => {
  it('milli-unit figures are shown in units', () => {
    expect(formatFigure({ value: 2500, unit: 'milli-kg/day' })).toEqual({ value: '2.5', unit: 'kg/day' });
    expect(formatFigure({ value: 35000, unit: 'milli-kg' })).toEqual({ value: '35', unit: 'kg' });
    expect(formatFigure({ value: 3.5, unit: 'days' })).toEqual({ value: '3.5', unit: 'days' });
    expect(formatFigure({ value: 'n/a', unit: null })).toEqual({ value: 'n/a', unit: '' });
  });
  it('a non-English question says how it was read; English says nothing', () => {
    expect(languageLabel({ language: 'hi', script: 'latin', confidence: 0.83 })).toBe('Hindi (romanised)');
    expect(languageLabel({ language: 'te', script: 'telugu', confidence: 0.95 })).toBe('Telugu');
    expect(languageLabel({ language: 'hi', script: 'latin', confidence: 0.4 })).toBe('Hindi (romanised), not sure');
    expect(languageLabel({ language: 'en', script: 'latin', confidence: 1 })).toBeNull();
    expect(languageLabel(null)).toBeNull();
  });
});
