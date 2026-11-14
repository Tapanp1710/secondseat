import { afterEach, describe, expect, it, vi } from 'vitest';
import { hasBasisLabels, parseBasis, parseBasisLine } from '../lib/basis';
import {
  asList, changePct, evidenceHref, flagLabel, formatDelta, formatMultiple, maybe, outcomeTone, sortRows, sourceLabel, toEvidenceRows,
} from '../lib/business';
import { assistantSuggestions, decisionExamples, guidedDemoPrompt, memorySearchPlaceholder, orgKeyOf } from '../lib/orgPrompts';
import { api } from '../lib/api';

describe('basis labels', () => {
  it('parses the orchestrator prefixes', () => {
    expect(parseBasisLine('Fact (records): net sales ₹1,000')).toEqual({ kind: 'fact', label: 'Fact (records)', text: 'net sales ₹1,000' });
    expect(parseBasisLine('Inference: couriers drive tickets').kind).toBe('inference');
    expect(parseBasisLine('Forecast (ledger): ₹4,910,108').label).toBe('Forecast (ledger)');
    expect(parseBasisLine('Assumption: elasticity 0.7').kind).toBe('assumption');
    expect(parseBasisLine('Hypothetical (simulated, not a forecast): +63%').label).toBe('Hypothetical (simulated, not a forecast)');
  });
  it('accepts markdown bullets and bold labels from LLM replies', () => {
    expect(parseBasisLine('- **Fact:** 12 SKUs are out of stock')).toMatchObject({ kind: 'fact', text: '12 SKUs are out of stock' });
    expect(parseBasisLine('**Inference**: likely seasonal').kind).toBe('inference');
  });
  it('leaves unlabelled text alone', () => {
    expect(parseBasisLine('Factories are busy: yes')).toEqual({ kind: null, label: null, text: 'Factories are busy: yes' });
    expect(parseBasisLine('12 SKUs are out of stock.').kind).toBeNull();
  });
  it('splits a reply into paragraphs and keeps continuation lines', () => {
    const r = 'Fact (records): a\nmore of a\n\nInference: b\nAssumption: c\n\nplain closing line';
    const segs = parseBasis(r);
    expect(segs.map((s) => s.kind)).toEqual(['fact', 'inference', 'assumption', null]);
    expect(segs[0].text).toBe('a\nmore of a');
    expect(hasBasisLabels(r)).toBe(true);
    expect(hasBasisLabels('Just text.\n\nMore text.')).toBe(false);
  });
});

describe('business helpers', () => {
  it('never turns a missing figure into zero', () => {
    expect(maybe(null, (n) => `${n}`)).toBeNull();
    expect(maybe(undefined, (n) => `${n}`)).toBeNull();
    expect(maybe(0, (n) => `${n}`)).toBe('0');
  });
  it('computes and formats deltas', () => {
    expect(changePct(110, 100)).toBeCloseTo(10);
    expect(changePct(5, 0)).toBeNull();
    expect(changePct(null, 10)).toBeNull();
    expect(formatDelta(12.345)).toBe('+12.3%');
    expect(formatDelta(-4)).toBe('−4%');
    expect(formatDelta(0, 'pts')).toBe('±0 pts');
    expect(formatDelta(null)).toBeNull();
    expect(formatMultiple(2.345)).toBe('2.35×');
    expect(formatMultiple(null)).toBe('—');
  });
  it('sorts with nulls last in both directions', () => {
    const rows = [{ k: 2 }, { k: null }, { k: 5 }, { k: 1 }];
    expect(sortRows(rows, 'k', 'desc').map((r) => r.k)).toEqual([5, 2, 1, null]);
    expect(sortRows(rows, 'k', 'asc').map((r) => r.k)).toEqual([1, 2, 5, null]);
    expect(sortRows([{ s: 'b' }, { s: 'a' }], 's', 'asc').map((r) => r.s)).toEqual(['a', 'b']);
  });
  it('labels sources, flags and outcomes', () => {
    expect(sourceLabel('campaign_daily')).toBe('ss.campaign_daily');
    expect(sourceLabel('shipment_costs')).toBe('ss.shipments.cost');
    expect(sourceLabel('orders.campaign_id')).toBe('orders.campaign_id');
    expect(flagLabel('roas_below_1_5')).toBe('ROAS < 1.5');
    expect(flagLabel('slow_mover')).toBe('Slow mover');
    expect(outcomeTone('success')).toBe('emerald');
    expect(outcomeTone('contradicted')).toBe('red');
    expect(outcomeTone('pending')).toBe('slate');
  });
  it('normalises free-form decision fields and evidence', () => {
    expect(asList(null)).toEqual([]);
    expect(asList('x')).toEqual(['x']);
    expect(asList([{ label: 'A', reason: 'cheaper' }, 'B'])).toEqual(['A — cheaper', 'B']);
    expect(toEvidenceRows('decisions:12')).toEqual([{ table: 'decisions', id: '12', label: 'decisions 12' }]);
    expect(toEvidenceRows([{ table: 'incidents', id: 3, label: 'Outage' }])[0]).toMatchObject({ table: 'incidents', id: 3, label: 'Outage' });
    expect(evidenceHref('decisions', 7)).toBe('/business/decisions/7');
    expect(evidenceHref('ss.shipments')).toBe('/business/logistics');
    expect(evidenceHref('unknown_table')).toBeNull();
  });
});

describe('org prompts', () => {
  it('defaults to saanjh and keeps its wording', () => {
    expect(orgKeyOf(null)).toBe('saanjh');
    expect(guidedDemoPrompt('saanjh')).toContain('Indigo Slub Linen Shirt');
    expect(decisionExamples('saanjh')[1]).toBe('Should we run a 20% discount on all kurtas for the next 14 days?');
    expect(memorySearchPlaceholder('saanjh')).toBe('e.g. Kaveri, discount, delay');
  });
  it('uses wovenwhale questions without Saanjh names', () => {
    const q = assistantSuggestions('wovenwhale');
    expect(q).toContain('Which courier is underperforming?');
    expect(q).toContain('What happens if marketing spend increases by 20%?');
    expect([...q, ...decisionExamples('wovenwhale')].join(' ')).not.toMatch(/Kaveri|Indigo Slub/);
    expect(guidedDemoPrompt('wovenwhale')).toBeNull();
    expect(assistantSuggestions('other').length).toBeGreaterThan(0);
  });
});

describe('org-aware api', () => {
  afterEach(() => vi.unstubAllGlobals());
  it('sends org on login only when chosen', async () => {
    const calls: { url: string; body: unknown }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      calls.push({ url, body: init.body ? JSON.parse(String(init.body)) : undefined });
      return new Response(JSON.stringify({ user: {}, org: 'x' }), { status: 200 });
    }));
    await api.login('a@b.c', 'pw');
    await api.login('a@b.c', 'pw', 'wovenwhale');
    await api.demoAccounts('wovenwhale');
    await api.business.overview(30);
    await api.business.decisions({ outcome_class: 'failure' });
    expect(calls[0].body).toEqual({ email: 'a@b.c', password: 'pw' });
    expect(calls[1].body).toEqual({ email: 'a@b.c', password: 'pw', org: 'wovenwhale' });
    expect(calls[2].url).toBe('/api/auth/demo-accounts?org=wovenwhale');
    expect(calls[3].url).toBe('/api/business/overview?days=30');
    expect(calls[4].url).toBe('/api/business/decisions?outcome_class=failure');
  });
});
