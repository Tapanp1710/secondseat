import { describe, expect, it } from 'vitest';
import { ApiError } from '../lib/api';
import type { LiveChunkResult } from '../lib/api';
import {
  ChunkAssembler, downsample, epistemicLabel, floatToPcm16, isDevelopmentOrigin, liveStartBlocker, originLabel, stopReasonText,
  surfaceLabel, Uploader, type Chunk,
} from '../lib/liveAudio';

const noSleep = () => Promise.resolve();
const ok = (seq: number, events: LiveChunkResult['events'] = []): LiveChunkResult => ({ ack: { seq, status: 'accepted' }, expected_seq: seq + 1, state: 'active', events });

describe('resampling and PCM16', () => {
  it('downsamples 48 kHz to 16 kHz by averaging', () => {
    const x = new Float32Array(4800).fill(0.5);
    const y = downsample(x, 48000);
    expect(y.length).toBe(1600);
    expect(Math.max(...y)).toBeCloseTo(0.5);
  });
  it('refuses to upsample', () => expect(() => downsample(new Float32Array(10), 8000)).toThrow());
  it('clips and converts to signed 16-bit', () => {
    expect(Array.from(floatToPcm16(new Float32Array([0, 1, -1, 2, -2, 0.5])))).toEqual([0, 32767, -32768, 32767, -32768, 16384]);
  });
});

describe('chunk assembly', () => {
  it('emits fixed 500 ms chunks with sequence numbers and timeline offsets', () => {
    const a = new ChunkAssembler(500);
    const cs = a.push(new Int16Array(8000 * 2 + 100));
    expect(cs.map((c) => [c.seq, c.offsetMs, c.pcm.byteLength])).toEqual([[0, 0, 16000], [1, 500, 16000]]);
    const tail = a.flush();
    expect(tail.map((c) => [c.seq, c.offsetMs, c.pcm.byteLength])).toEqual([[2, 1000, 200]]);
  });
  it('a pause moves the timeline without inventing audio', () => {
    const a = new ChunkAssembler(500);
    a.push(new Int16Array(8000));
    a.skip(10_000);
    expect(a.push(new Int16Array(8000))[0].offsetMs).toBe(10_500);
  });
});

describe('uploader', () => {
  const chunk = (seq: number): Chunk => ({ seq, offsetMs: seq * 500, pcm: new ArrayBuffer(16) });

  it('sends in order and forwards events with an advancing cursor', async () => {
    const sent: [number, number][] = [];
    const seen: number[] = [];
    const u = new Uploader(async (c, after) => {
      sent.push([c.seq, after]);
      return ok(c.seq, c.seq === 1 ? [{ id: 7, at: '', type: 'gap', from_seq: 0, to_seq: 0, missing: 1 }] : []);
    }, (evs) => seen.push(...evs.map((e) => e.id)), () => {}, { sleep: noSleep });
    u.enqueue([chunk(0), chunk(1), chunk(2)]);
    await u.drain();
    expect(sent).toEqual([[0, 0], [1, 0], [2, 7]]);
    expect(seen).toEqual([7]);
  });

  it('retries a network failure with backoff and reports reconnecting then live', async () => {
    let fails = 2;
    const states: string[] = [];
    const sent: number[] = [];
    const u = new Uploader(async (c) => {
      if (fails-- > 0) throw new ApiError(0, 'network', 'down');
      sent.push(c.seq);
      return ok(c.seq);
    }, () => {}, (s) => states.push(s), { sleep: noSleep });
    u.enqueue([chunk(0), chunk(1)]);
    await u.drain();
    expect(sent).toEqual([0, 1]);
    expect(u.retries).toBe(2);
    expect(states).toEqual(['reconnecting', 'live']);
  });

  it('bounds the backlog while offline and drops the oldest audio', async () => {
    let online = false;
    const sent: number[] = [];
    const u = new Uploader(async (c) => {
      if (!online) throw new ApiError(503, 'unavailable', 'down');
      sent.push(c.seq);
      return ok(c.seq);
    }, () => {}, () => {}, { maxBacklog: 3, sleep: () => new Promise((r) => setTimeout(r, 1)) });
    u.enqueue([0, 1, 2, 3, 4].map(chunk));
    expect(u.backlog).toBeLessThanOrEqual(3);
    expect(u.dropped).toBe(2);
    online = true;
    await u.drain();
    expect(sent).toEqual([2, 3, 4]);
  });

  it('stops on a terminal server answer and drops a chunk the server can never accept', async () => {
    const reasons: (string | undefined)[] = [];
    const u = new Uploader(async (c) => {
      if (c.seq === 0) throw new ApiError(422, 'invalid_chunk', 'bad');
      throw new ApiError(409, 'stream_paused', 'paused');
    }, () => {}, (s, d) => { if (s === 'stopped') reasons.push(d); }, { sleep: noSleep });
    u.enqueue([chunk(0), chunk(1), chunk(2)]);
    await u.drain();
    expect(u.dropped).toBe(1);
    expect(u.state).toBe('stopped');
    expect(reasons).toEqual(['stream_paused']);
    u.enqueue([chunk(3)]);
    expect(u.backlog).toBe(0);
  });
});

describe('labels', () => {
  it('development transcripts are always labelled as not recognised from audio', () => {
    expect(isDevelopmentOrigin('dev_fixture')).toBe(true);
    expect(originLabel('dev_fixture').title).toMatch(/NOT recognised from audio/);
    expect(originLabel('live_stt').label).toBe('Live transcription');
    expect(originLabel(undefined).label).toBe('Typed');
  });
  it('unknown epistemic states are never shown as verified', () => {
    expect(epistemicLabel('unresolved').label).toBe('Unresolved');
    expect(epistemicLabel('weird').label).toBe('Inferred');
    expect(epistemicLabel(null, 'verified').label).toBe('Verified');
    expect(surfaceLabel('room')).toBe('Said to the meeting');
  });
  it('explains why capture stopped', () => {
    expect(stopReasonText('provider_failed')).toMatch(/Nothing further was recorded/);
    expect(stopReasonText('access_revoked')).toMatch(/discarded/);
    expect(stopReasonText(null)).toBe('');
  });
  it('blocks start until the server can transcribe and consent is explicit', () => {
    const base = { providerReady: true, consent: true, source: 'microphone', policy: 'unknown', mode: 'internal', status: 'active', tabSupported: true };
    expect(liveStartBlocker(base)).toBe('');
    expect(liveStartBlocker({ ...base, consent: false })).toMatch(/agreed/);
    expect(liveStartBlocker({ ...base, providerReady: false })).toMatch(/not available/);
    expect(liveStartBlocker({ ...base, mode: 'off' })).toMatch(/off/);
    expect(liveStartBlocker({ ...base, source: 'tab_audio', tabSupported: false })).toMatch(/Chrome or Edge/);
    expect(liveStartBlocker({ ...base, source: 'tab_audio', policy: 'organiser_only' })).toMatch(/unknown/);
  });
});
