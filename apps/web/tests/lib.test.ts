import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError, qs, setUnauthorizedHandler } from '../lib/api';
import { formatInrCompact, formatPct, formatRate, titleCase, toText, unitValue } from '../lib/format';
import { atLeast } from '../lib/roles';

describe('roles', () => {
  it('mirrors the server hierarchy', () => {
    expect(atLeast('executive', 'manager')).toBe(true);
    expect(atLeast('manager', 'manager')).toBe(true);
    expect(atLeast('analyst', 'manager')).toBe(false);
    expect(atLeast('viewer', 'analyst')).toBe(false);
    expect(atLeast(undefined, 'viewer')).toBe(false);
  });
});

describe('format', () => {
  it('uses lakh and crore for INR', () => {
    expect(formatInrCompact(2_50_00_000)).toBe('₹2.5 Cr');
    expect(formatInrCompact(1_20_000)).toBe('₹1.2 L');
    expect(formatInrCompact(null)).toBe('—');
  });
  it('distinguishes percentages from fractional rates', () => {
    expect(formatPct(12.5)).toBe('12.5%');
    expect(formatRate(0.25)).toBe('25%');
    expect(formatRate(80)).toBe('80%');
  });
  it('renders units and text', () => {
    expect(unitValue(12, 'days')).toBe('12 days');
    expect(unitValue(40, '%')).toBe('40%');
    expect(unitValue('n/a', 'units')).toBe('n/a');
    expect(titleCase('supplier_delay')).toBe('Supplier Delay');
    expect(toText(['a', { b: 1 }])).toBe('a; {"b":1}');
  });
});

describe('api client', () => {
  afterEach(() => { vi.unstubAllGlobals(); setUnauthorizedHandler(null); });

  it('drops empty query parameters', () => {
    expect(qs({ a: 1, b: '', c: null, d: undefined, e: 'x y' })).toBe('?a=1&e=x+y');
    expect(qs({})).toBe('');
  });

  it('surfaces the API error envelope', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'duplicate', message: 'An identical current note already exists' } }), { status: 409 })));
    const err = await api.createNote({ category: 'fact', epistemic_status: 'stated', confidence: 0.5, title: 'abc', body: 'x' }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.code).toBe('duplicate');
  });

  it('calls the unauthorised handler on 401 (except login)', async () => {
    const onUnauth = vi.fn();
    setUnauthorizedHandler(onUnauth);
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 401 })));
    await api.alerts({}).catch(() => undefined);
    expect(onUnauth).toHaveBeenCalledTimes(1);
    await api.login('a@b.c', 'x').catch(() => undefined);
    expect(onUnauth).toHaveBeenCalledTimes(1);
  });

  it('reports network failures without crashing', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('failed'); }));
    const err = await api.meta().catch((e) => e);
    expect(err.code).toBe('network');
  });

  it('posts alert actions to the right route with a JSON body', async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    await api.alertAction('abc', 'acknowledge', 'on it');
    expect(f.mock.calls[0][0]).toBe('/api/alerts/abc/acknowledge');
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ note: 'on it' });
    await api.compareScenarios('order_quantity', [{ inputs: { quantity: 1 } }, { inputs: { quantity: 2 } }]);
    expect(f.mock.calls[1][0]).toBe('/api/scenarios/compare');
  });

  it('lists and opens conversations, and links a remembered answer to its conversation', async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => new Response('{"items":[],"messages":[]}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    await api.conversations();
    expect(f.mock.calls[0][0]).toBe('/api/assistant/conversations');
    await api.conversation('a b/c');
    expect(f.mock.calls[1][0]).toBe('/api/assistant/conversations/a%20b%2Fc');
    await api.createNote({ category: 'fact', epistemic_status: 'inferred', confidence: 0.6, title: 'abc', body: 'x', conversation_id: 'c1' });
    expect(JSON.parse(String(f.mock.calls[2][1]?.body))).toMatchObject({ epistemic_status: 'inferred', conversation_id: 'c1' });
  });

  it('runs the new scenario kinds through the same endpoint', async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    await api.runScenario('supplier_outage', { supplier_id: 1, outage_days: 14 });
    expect(f.mock.calls[0][0]).toBe('/api/scenarios/run');
    expect(JSON.parse(String(f.mock.calls[0][1]?.body))).toEqual({ kind: 'supplier_outage', inputs: { supplier_id: 1, outage_days: 14 } });
  });
});
