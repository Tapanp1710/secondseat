import { afterEach, describe, expect, it, vi } from 'vitest';
import { validateAlertSettings } from '../lib/alertSettings';
import { api, withValidationDetails } from '../lib/api';
import { editError, positivePaise } from '../lib/decisionForm';
import { formatMs, parseQtyInput, parseRupeesInput } from '../lib/format';

describe('formatMs', () => {
  it('formats minutes and seconds', () => { expect(formatMs(65_000)).toBe('1:05'); expect(formatMs(0)).toBe('0:00'); });
  it('never renders NaN for missing timestamps (decision evidence has none)', () => {
    expect(formatMs(undefined)).toBe('');
    expect(formatMs(null)).toBe('');
    expect(formatMs(Number.NaN)).toBe('');
  });
});

describe('decision edit validation', () => {
  const check = (q: string, p: string) => editError(q, p, parseQtyInput(q), positivePaise(parseRupeesInput(p)));
  it('accepts valid values', () => expect(check('1.5', '55')).toBe(''));
  it('rejects empty, negative, zero, non-numeric and too large values with a reason', () => {
    expect(check('', '55')).toMatch(/Enter a quantity/);
    expect(check('-1', '55')).toMatch(/greater than 0/);
    expect(check('abc', '55')).toMatch(/greater than 0/);
    expect(check('1001', '55')).toMatch(/too large/);
    expect(check('1', '')).toMatch(/Enter a price/);
    expect(check('1', '0')).toMatch(/greater than 0/);
    expect(check('1', '-5')).toMatch(/greater than 0/);
    expect(check('1', '100001')).toMatch(/too large/);
  });
});

describe('alert settings validation', () => {
  it('passes valid values through and ignores read-only fields', () => {
    expect(validateAlertSettings({ low_stock_days_cover: 3, cooldown_hours: 12, updated_at: 'x' }))
      .toEqual({ body: { low_stock_days_cover: 3, cooldown_hours: 12 }, errors: [] });
  });
  it('reports (never silently drops) empty, out-of-range and fractional values', () => {
    const r = validateAlertSettings({ low_stock_days_cover: 0, sales_change_pct: 2, decision_age_hours: null, price_deviation_pct: 1.5 });
    expect(r.body).toEqual({});
    expect(r.errors).toHaveLength(4);
    expect(r.errors.join(' ')).toMatch(/Low stock days cover: must be between 1 and 60/);
  });
});

describe('API errors', () => {
  it('adds field messages to a validation error', () => {
    expect(withValidationDetails('Request validation failed.', [{ loc: 'body.unit_price_paise', msg: 'Input should be greater than 0' }]))
      .toBe('Request validation failed. unit price paise: Input should be greater than 0');
    expect(withValidationDetails('Nope.', undefined)).toBe('Nope.');
  });
});

describe('confirm binds the shown terms', () => {
  afterEach(() => vi.unstubAllGlobals());
  it('sends expected product, quantity, price and total with the version', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ decision: {}, order: {} }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    const proposal = { product_id: 7, product_name: 'Potatoes', qty_milli: 1000, unit: 'kg' as const, unit_price_paise: 5500, total_paise: 5500 };
    await api.confirm('kirana', 12, 'k1', 3, proposal);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/api/sunday/b/kirana/decisions/12/confirm');
    expect(JSON.parse(String(init.body))).toEqual({
      idempotency_key: 'k1', expected_version: 3, expected_product_id: 7, expected_qty_milli: 1000, expected_unit_price_paise: 5500, expected_total_paise: 5500,
    });
  });
});
