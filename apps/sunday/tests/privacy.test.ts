import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, newKey } from '../lib/api';
import { canRedact, isRedacted, redactRequest } from '../lib/privacy';

describe('consent-withdrawn removal request', () => {
  it('matches the API: reason trimmed and collapsed, stable key, confirm true', () => {
    expect(redactRequest('  consent   withdrawn ', 'abcd1234-ef')).toEqual({
      body: { reason: 'consent withdrawn', idempotency_key: 'abcd1234-ef', confirm: true }, error: '',
    });
  });
  it('refuses an empty or too long reason before sending anything', () => {
    expect(redactRequest('   ', 'abcd1234').body).toBeNull();
    expect(redactRequest('x'.repeat(301), 'abcd1234').error).toMatch(/at most 300/);
  });
  it('the keys newKey() makes are valid redaction keys', () => {
    for (let i = 0; i < 20; i++) expect(redactRequest('consent withdrawn', newKey()).body).not.toBeNull();
    expect(redactRequest('consent withdrawn', 'short').body).toBeNull();
    expect(redactRequest('consent withdrawn', 'bad key with spaces').body).toBeNull();
  });
  it('only an owner sees the action, and only before removal', () => {
    expect(canRedact(true, { redacted_at: null })).toBe(true);
    expect(canRedact(false, { redacted_at: null })).toBe(false);
    expect(canRedact(true, { redacted_at: '2026-11-17T00:00:00Z' })).toBe(false);
    expect(canRedact(true, null)).toBe(false);
    expect(isRedacted({ redacted_at: '2026-11-17T00:00:00Z' })).toBe(true);
    expect(isRedacted({})).toBe(false);
  });
});

describe('redact API call', () => {
  afterEach(() => vi.unstubAllGlobals());
  it('posts to the conversation redact route with the body as given', async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ redacted: true }), { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    await api.redactConversation('wovenwhale', 'c-1', { reason: 'consent withdrawn', idempotency_key: 'abcd1234', confirm: true });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/api/sunday/b/wovenwhale/conversations/c-1/redact');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual({ reason: 'consent withdrawn', idempotency_key: 'abcd1234', confirm: true });
  });
});

describe('sign-out is never claimed when the server did not confirm it', () => {
  it('a confirmed logout or an already-gone session (401) is signed out', async () => {
    const { serverSignOut, ApiError } = await import('../lib/api');
    expect(await serverSignOut(async () => ({}))).toEqual({ ok: true });
    expect(await serverSignOut(async () => { throw new ApiError(401, 'unauthorized', 'x'); })).toEqual({ ok: true });
  });
  it('a network failure or server error is reported', async () => {
    const { serverSignOut, ApiError } = await import('../lib/api');
    const net = await serverSignOut(async () => { throw new ApiError(0, 'network', 'x'); });
    expect(net.ok).toBe(false);
    expect(!net.ok && net.message).toMatch(/could not be reached.*may still be active/);
    const five = await serverSignOut(async () => { throw new ApiError(503, 'unavailable', 'x'); });
    expect(!five.ok && five.message).toMatch(/did not confirm/);
  });
});
