import { describe, expect, it } from 'vitest';
import { groupBottlenecks, groupPriceAnomalies, groupUnavailable } from '../lib/analyticsGroups';

describe('groupPriceAnomalies', () => {
  it('collapses repeated rows for one product into a single group with a count and ranges', () => {
    const row = (at: string, price = 5500) => ({ product_id: 1, name: 'Potatoes', unit_price_paise: price, list_price_paise: 4000, deviation_pct: (price - 4000) / 40, kind: 'agreed_price', at });
    const g = groupPriceAnomalies([row('2026-11-01 10:00'), row('2026-11-03 09:00'), row('2026-11-02 11:00', 5000),
      { product_id: 2, name: 'Onions', unit_price_paise: 2000, list_price_paise: 3000, deviation_pct: -33.3, kind: 'edited_price', at: '2026-11-02 08:00' }]);
    expect(g.map((x) => [x.name, x.count])).toEqual([['Potatoes', 3], ['Onions', 1]]);
    expect(g[0].price).toEqual({ min: 5000, max: 5500 });
    expect(g[0].list).toBe(4000);
    expect(g[0].deviation).toEqual({ min: 25, max: 37.5 });
    expect(g[0].kinds).toEqual(['agreed_price']);
    expect(g[0].latestAt).toBe('2026-11-03 09:00');
  });
  it('handles no rows', () => expect(groupPriceAnomalies([])).toEqual([]));
});

describe('groupBottlenecks', () => {
  it('groups by product, kind and reason', () => {
    const stale = (id: number) => ({ r: { decision_id: id, name: 'Potatoes', reason: 'not enough stock', at: `2026-11-0${id} 10:00` }, label: 'Marked stale (30 days)' });
    const g = groupBottlenecks([stale(1), stale(2), stale(3), { r: { decision_id: 9, name: 'Potatoes', age_hours: 30, deferrals: 2, total_paise: 100 }, label: 'Ageing' }]);
    expect(g).toHaveLength(2);
    expect(g[0]).toMatchObject({ name: 'Potatoes', label: 'Marked stale (30 days)', reason: 'not enough stock', count: 3, decisionIds: ['1', '2', '3'], latestAt: '2026-11-03 10:00' });
    expect(g[1]).toMatchObject({ label: 'Ageing', count: 1, oldestHours: 30, maxDeferrals: 2, totalPaise: 100 });
  });
});

describe('groupUnavailable', () => {
  it('lists products by requests, then one line for unidentified requests counted from the total', () => {
    const g = groupUnavailable([{ product_id: 3, name: 'Ghee', requests: 2 }], [{ at: '2026-11-01 10:00' }, { at: '2026-11-04 10:00' }], 12);
    expect(g).toEqual([
      { key: '3', name: 'Ghee', identified: true, count: 2, latestAt: '' },
      { key: 'unidentified', name: 'Product not identified', identified: false, count: 10, latestAt: '2026-11-04 10:00' },
    ]);
  });
  it('falls back to the listed rows when no total is given', () => {
    expect(groupUnavailable([], [{ at: 'a' }, { at: 'b' }])[0].count).toBe(2);
  });
});
