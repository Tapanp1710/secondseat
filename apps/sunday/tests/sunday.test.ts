import { describe, expect, it } from 'vitest';
import {
  barHeights, fmtScalar, canCancelOperation, canDecideOperation, createKeyStore, dataLabelText, displaySpeaker, evidenceHref, isDraftKind, meetingSourceLabel,
  memoryStatusInfo, methodLabel, normalizeAnalytics, operationStatusInfo, resultVerified, safeLink, shouldPoll, unreadBadge, valueKey,
} from '../lib/sunday';

describe('status mapping', () => {
  it('marks inferred and hypothesis as not verified', () => {
    expect(memoryStatusInfo('inferred').verified).toBe(false);
    expect(memoryStatusInfo('inferred').label).toMatch(/not verified/);
    expect(memoryStatusInfo('hypothesis').label).toMatch(/not verified/);
    expect(memoryStatusInfo('verified').verified).toBe(true);
    expect(memoryStatusInfo('user provided').label).toBe('User provided');
    expect(memoryStatusInfo('outdated').tone).toBe('slate');
    expect(memoryStatusInfo('zzz').verified).toBe(false);
  });
  it('maps operation statuses', () => {
    expect(operationStatusInfo('proposed').tone).toBe('amber');
    expect(operationStatusInfo('failed').tone).toBe('red');
    expect(operationStatusInfo('executed').tone).toBe('green');
    expect(operationStatusInfo('weird').label).toBe('weird');
    expect(canDecideOperation('proposed')).toBe(true);
    expect(canDecideOperation('executed')).toBe(false);
    expect(canCancelOperation('approved')).toBe(true);
    expect(canCancelOperation('failed')).toBe(false);
    expect(isDraftKind('purchase_order_draft')).toBe(true);
    expect(isDraftKind('reminder')).toBe(false);
    expect(resultVerified({ verified: true })).toBe(true);
    expect(resultVerified('x')).toBeNull();
  });
});

describe('evidence links', () => {
  it('maps types to pages', () => {
    expect(evidenceHref('k', { type: 'order', id: 1 })).toBe('/b/k/orders');
    expect(evidenceHref('k', { type: 'product', id: 1 })).toBe('/b/k/inventory');
    expect(evidenceHref('k', { type: 'decision', id: 1 })).toBe('/b/k/decisions');
    expect(evidenceHref('k', { type: 'conversation', id: 'a' }, 'kirana')).toBe('/b/k/counter');
    expect(evidenceHref('w', { type: 'conversation', id: 'a' }, 'fashion')).toBe('/b/w/meetings');
    expect(evidenceHref('k', { type: 'mystery', id: 1 })).toBeNull();
  });
});

describe('ask labels', () => {
  it('labels method and data', () => {
    expect(methodLabel('deterministic')).toBe('Computed from your records');
    expect(methodLabel('llama-x')).toBe('Phrased by llama-x');
    expect(dataLabelText('synthetic_demo')).toMatch(/synthetic/);
    expect(dataLabelText('live')).toBeNull();
  });
});

describe('idempotency key store', () => {
  it('reuses a key for the same intent until released', () => {
    let n = 0;
    const s = createKeyStore(() => `k${++n}`);
    const a = s.keyFor('approve:1');
    expect(s.keyFor('approve:1')).toBe(a);
    expect(s.keyFor('approve:2')).not.toBe(a);
    s.release('approve:1');
    expect(s.keyFor('approve:1')).not.toBe(a);
  });
});

describe('notifications', () => {
  it('polls only while visible', () => {
    expect(shouldPoll('visible')).toBe(true);
    expect(shouldPoll('hidden')).toBe(false);
    expect(shouldPoll('visible', false)).toBe(false);
    expect(unreadBadge(150)).toBe('99+');
    expect(safeLink('/b/x/orders')).toBe('/b/x/orders');
    expect(safeLink('//evil.com')).toBeNull();
    expect(safeLink('https://evil.com')).toBeNull();
    // server links are business-relative and map onto the app's pages
    expect(safeLink('/products/12', 'kirana')).toBe('/b/kirana/inventory');
    expect(safeLink('/decisions', 'kirana')).toBe('/b/kirana/decisions');
    expect(safeLink('/operations/3', 'kirana')).toBe('/b/kirana/operations');
    expect(safeLink('/unknown/x', 'kirana')).toBe('/b/kirana/dashboard');
    expect(safeLink('//evil.com', 'kirana')).toBeNull();
  });
});

describe('analytics defensive rendering', () => {
  it('handles garbage', () => {
    expect(normalizeAnalytics(null).sections).toEqual([]);
    expect(normalizeAnalytics('x').sections).toEqual([]);
    expect(normalizeAnalytics({ sections: { sales_trend: null, summary: {} } }).sections).toEqual([]);
  });
  it('orders known sections, skips empty, reads rule and evidence', () => {
    const r = normalizeAnalytics({
      data_label: 'synthetic_demo',
      sections: {
        best_sellers: { items: [{ name: 'Rice', revenue_paise: 5000 }], rule: 'top by revenue', evidence: [{ type: 'product', id: 1, label: 'Rice' }, { bad: true }] },
        sales_trend: [{ day: '2026-01-01', revenue_paise: 100 }, { day: '2026-01-02', revenue_paise: 300 }],
        stockouts: [],
        summary: ['Sales are flat'],
      },
    });
    expect(r.dataLabel).toBe('synthetic_demo');
    expect(r.sections.map((s) => s.key)).toEqual(['summary', 'sales_trend', 'best_sellers']);
    expect(r.sections[2].rule).toBe('top by revenue');
    expect(r.sections[2].evidence).toHaveLength(1);
  });
  it('bar heights are safe', () => {
    expect(barHeights([])).toEqual([]);
    expect(barHeights([0, 0])).toEqual([0, 0]);
    expect(barHeights([50, 100, 'x', -5])).toEqual([50, 100, 0, 0]);
    expect(valueKey([{ day: 'a', revenue_paise: 1 }])).toBe('revenue_paise');
    expect(valueKey([{ day: 'a' }])).toBeNull();
  });
});

describe('meetings', () => {
  it('labels transcript source honestly', () => {
    expect(meetingSourceLabel(['upload', 'upload'])).toBe('Analysed from an uploaded recording');
    expect(meetingSourceLabel(['sarvam'])).toBe('Captured live');
    expect(meetingSourceLabel(['typed'])).toBe('Analysed from typed text');
    expect(meetingSourceLabel([])).toBeNull();
    expect(displaySpeaker('')).toBe('Unknown speaker');
    expect(displaySpeaker('Speaker 2')).toBe('Unknown speaker');
    expect(displaySpeaker('Asha')).toBe('Asha');
  });
});

// The real /analytics response (captured from the Sunday API on synthetic demo data) renders its nested lists.
import analyticsFixture from './fixtures/analytics_kirana.json';
describe('normalizeAnalytics on the Sunday API shape', () => {
  it('flattens nested lists into sections with rows and evidence', () => {
    const r = normalizeAnalytics(analyticsFixture);
    const by = Object.fromEntries(r.sections.map((s) => [s.key, s]));
    expect(r.dataLabel).toBe('synthetic_demo');
    expect(by.summary.lines[0]).toMatch(/This week/);
    expect(by.sales_trend.rows.length).toBeGreaterThan(0);
    expect(by.best_sellers.rows[0].name).toBeTruthy();
    expect(by.best_sellers.evidence.length).toBeGreaterThan(0);
    expect(by.unavailable_requests.rows.length).toBeGreaterThan(0);
    expect(by.pricing_anomalies.rows.length).toBeGreaterThan(0);
    expect(by.negotiation_patterns.facts.some(([k]) => k === 'agreed pct')).toBe(true);
    // the order follows ANALYTICS_ORDER: summary first
    expect(r.sections[0].key).toBe('summary');
  });
});

describe('analytics money uses ₹ with Indian grouping', () => {
  it('paise fields are rupees, not "Rs"', () => {
    expect(fmtScalar('revenue_paise', 12345600)).toBe('₹1,23,456');
    expect(fmtScalar('revenue_paise', 5050)).toBe('₹50.50');
  });
});
