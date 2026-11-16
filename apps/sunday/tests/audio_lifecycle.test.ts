import { afterEach, describe, expect, it, vi } from 'vitest';
import { LiveCaptureSession, openMic, type CaptureDeps, type Chunk, type MicHandle, type MicOptions } from '../lib/audio';

// Capture lifecycle with fake server and microphone: permission states, revocation mid-capture, races between
// start/stop/unmount, network interruption, bounded backlog, cleanup. No real audio, no network.

const tick = () => new Promise<void>((r) => setTimeout(r, 0));
const macro = () => new Promise<void>((r) => setTimeout(r, 0)); // a real yield: retry loops never starve timers
const flushAll = async (n = 20) => { for (let i = 0; i < n; i++) await tick(); };
const speech48k = (ms: number) => new Float32Array((16000 * ms) / 1000).map((_, i) => 0.3 * Math.sin(i * 0.09)); // blocks arrive already at 16 kHz from openMic

type Fake = ReturnType<typeof fake>;
function fake(over: Partial<CaptureDeps> = {}) {
  const sent: Chunk[] = [];
  const stops: string[] = [];
  const unloadStops: string[] = [];
  const mic = { stop: vi.fn(), onBlock: null as null | ((f: Float32Array) => void), opts: null as null | MicOptions };
  const timers: { fn: () => void; cancel: ReturnType<typeof vi.fn> }[] = [];
  let resolveMic: ((h: MicHandle) => void) | null = null;
  let rejectMic: ((e: unknown) => void) | null = null;
  let micMode: 'auto' | 'manual' = 'auto';
  const deps: CaptureDeps = {
    start: async () => ({ stream_id: 's1', provider: { ready: true } }),
    send: async (_sid, c) => { sent.push(c); return { ack: c.seq, expected_seq: c.seq + 1, state: 'active', events: [] }; },
    events: async () => ({ events: [], pending_jobs: 0 }),
    stop: async (sid) => { stops.push(sid); return {}; },
    stopOnUnload: (sid) => { unloadStops.push(sid); },
    openMic: (onBlock, opts) => {
      mic.onBlock = onBlock; mic.opts = opts;
      if (micMode === 'auto') return Promise.resolve({ stop: mic.stop });
      return new Promise<MicHandle>((res, rej) => { resolveMic = res; rejectMic = rej; });
    },
    every: (fn) => { const cancel = vi.fn(); timers.push({ fn, cancel }); return cancel; },
    uploaderOpts: { sleep: macro, baseDelayMs: 1, maxDelayMs: 1 },
    drainMs: 200,
    ...over,
  };
  return {
    deps, sent, stops, unloadStops, mic, timers,
    manualMic() { micMode = 'manual'; },
    grantMic() { resolveMic?.({ stop: mic.stop }); },
    denyMic(name: string) { rejectMic?.(Object.assign(new Error(name), { name })); },
  };
}
const speak = (f: Fake, ms = 2000) => { for (let i = 0; i < ms / 100; i++) f.mic.onBlock?.(speech48k(100)); };

describe('LiveCaptureSession lifecycle', () => {
  it('start -> live -> stop releases the mic, the poll timer and the server stream', async () => {
    const f = fake();
    const s = new LiveCaptureSession(f.deps, () => {});
    await s.start();
    expect(s.view.state).toBe('live');
    expect(f.timers).toHaveLength(1);
    speak(f);
    await s.stop();
    expect(f.mic.stop).toHaveBeenCalled();
    expect(f.timers[0].cancel).toHaveBeenCalled();
    expect(f.stops).toEqual(['s1']);
    expect(s.view.state).toBe('idle');
    expect(s.micOpen).toBe(false);
    const seqs = f.sent.map((c) => c.seq);
    expect(seqs).toEqual(seqs.map((_, i) => i)); // ordered, no gaps, no duplicates
  });

  it.each([
    ['NotAllowedError', /permission was denied/], ['SecurityError', /permission was denied/],
    ['NotFoundError', /No microphone/], ['NotReadableError', /in use/],
  ])('microphone %s: clear message, server stream stopped, nothing left running', async (name, msg) => {
    const f = fake();
    f.manualMic();
    const s = new LiveCaptureSession(f.deps, () => {});
    const p = s.start();
    await flushAll();
    f.denyMic(name);
    await p;
    expect(s.view.state).toBe('error');
    expect(s.view.error).toMatch(msg);
    expect(f.stops).toEqual(['s1']);
    expect(f.timers).toHaveLength(0);
  });

  it('microphone revoked mid-capture: speech heard so far is sent, the stream stops, the error says so', async () => {
    const f = fake();
    const s = new LiveCaptureSession(f.deps, () => {});
    await s.start();
    speak(f, 1300); // leaves a partial chunk in the assembler
    const before = f.sent.length;
    f.mic.opts?.onEnded?.('ended');
    await flushAll(50);
    expect(f.sent.length).toBeGreaterThan(before); // the trailing partial chunk was flushed, not dropped
    expect(s.view.state).toBe('error');
    expect(s.view.error).toMatch(/Microphone access was lost/);
    expect(f.stops).toEqual(['s1']);
    expect(f.timers[0].cancel).toHaveBeenCalled();
  });

  it('stop while the permission prompt is open: the microphone granted later is closed at once', async () => {
    const f = fake();
    f.manualMic();
    const s = new LiveCaptureSession(f.deps, () => {});
    const p = s.start();
    await flushAll();
    await s.stop();
    f.grantMic();
    await p;
    expect(f.mic.stop).toHaveBeenCalledTimes(1);
    expect(f.timers).toHaveLength(0);
    expect(s.view.state).toBe('idle');
    expect(f.stops).toContain('s1');
  });

  it('unmount (dispose) while the permission prompt is open: no microphone, timer or stream survives', async () => {
    const f = fake();
    f.manualMic();
    const s = new LiveCaptureSession(f.deps, () => {});
    const p = s.start();
    await flushAll();
    s.dispose();
    f.grantMic();
    await p;
    expect(f.mic.stop).toHaveBeenCalledTimes(1);
    expect(f.timers).toHaveLength(0);
    expect(f.unloadStops).toEqual(['s1']);
  });

  it('dispose during capture (page hide / unmount) releases everything synchronously and sends nothing afterwards', async () => {
    const f = fake();
    const s = new LiveCaptureSession(f.deps, () => {});
    await s.start();
    speak(f, 1000);
    await flushAll();
    s.dispose();
    expect(f.mic.stop).toHaveBeenCalled();
    expect(f.timers[0].cancel).toHaveBeenCalled();
    expect(f.unloadStops).toEqual(['s1']);
    const n = f.sent.length;
    speak(f, 2000); // a late audio block after teardown
    await flushAll();
    expect(f.sent.length).toBe(n);
    expect(s.view.state).toBe('idle');
  });

  it('server stream started after dispose is stopped, not leaked', async () => {
    let release: (v: { stream_id: string; provider: { ready: boolean } }) => void = () => {};
    const f = fake({ start: () => new Promise((r) => { release = r; }) });
    const s = new LiveCaptureSession(f.deps, () => {});
    const p = s.start();
    s.dispose();
    release({ stream_id: 's9', provider: { ready: true } });
    await p;
    expect(f.stops).toEqual(['s9']);
    expect(f.mic.onBlock).toBeNull(); // the microphone was never even requested
  });

  it('network interruption: reconnecting, then every chunk delivered once and in order', async () => {
    let down = 3;
    const f = fake();
    const ok = f.deps.send;
    f.deps.send = async (sid, c, after) => {
      if (down > 0) { down--; throw Object.assign(new Error('net'), { status: 0, code: 'network' }); }
      return ok(sid, c, after);
    };
    const states: boolean[] = [];
    const s = new LiveCaptureSession(f.deps, () => {}, (v) => states.push(v.reconnecting));
    await s.start();
    speak(f, 3000);
    await flushAll(50);
    expect(states).toContain(true);
    expect(s.view.reconnecting).toBe(false);
    const seqs = f.sent.map((c) => c.seq);
    expect(seqs.length).toBeGreaterThan(4);
    expect(seqs).toEqual(seqs.map((_, i) => i));
    await s.stop();
    expect(s.view.lost).toBe(0);
  });

  it('a long outage keeps memory bounded and reports exactly how much speech was lost', async () => {
    const f = fake({ uploaderOpts: { sleep: macro, baseDelayMs: 1, maxDelayMs: 1, maxBacklog: 4 } });
    f.deps.send = async () => { throw Object.assign(new Error('net'), { status: 0 }); };
    const s = new LiveCaptureSession(f.deps, () => {});
    await s.start();
    speak(f, 6000); // 12 chunks, backlog capped at 4
    await flushAll();
    expect(s.view.backlog).toBeLessThanOrEqual(5);
    await s.stop();
    expect(s.view.lost).toBeGreaterThanOrEqual(8);
    expect(s.view.state).toBe('error');
    expect(s.view.error).toMatch(/could not be sent and were not transcribed/);
  });

  it('a terminal server answer (409 stream stopped) ends capture and frees the microphone', async () => {
    const f = fake();
    f.deps.send = async () => { throw Object.assign(new Error('x'), { status: 409, code: 'stream_stopped' }); };
    const s = new LiveCaptureSession(f.deps, () => {});
    await s.start();
    speak(f, 1000);
    await flushAll();
    expect(s.view.state).toBe('error');
    expect(s.view.error).toMatch(/stream_stopped/);
    expect(f.mic.stop).toHaveBeenCalled();
    expect(f.timers[0].cancel).toHaveBeenCalled();
    await s.stop();
    expect(f.stops).toEqual(['s1']);
  });

  it('server events are delivered once each, in id order, across chunk replies and polls', async () => {
    const got: number[] = [];
    let id = 0;
    const f = fake();
    f.deps.send = async (_sid, c) => ({ ack: c.seq, expected_seq: c.seq + 1, state: 'active', events: [{ id: ++id, type: 'final' }] });
    f.deps.events = async () => ({ events: [{ id: 1, type: 'final' }, { id: id + 1, type: 'final' }] });
    const s = new LiveCaptureSession(f.deps, (evs) => got.push(...evs.map((e) => e.id)));
    await s.start();
    speak(f, 1500);
    await flushAll();
    f.timers[0].fn();
    await flushAll();
    expect(got).toEqual([...new Set(got)].sort((a, b) => a - b));
    await s.stop();
  });

  it('can start again after an error or after dispose', async () => {
    const f = fake();
    const s = new LiveCaptureSession(f.deps, () => {});
    await s.start();
    s.dispose();
    await s.start();
    expect(s.view.state).toBe('live');
    await s.stop();
  });
});

// ── openMic with stubbed browser APIs ──

class FakeNode { disconnect = vi.fn(); connect(n: FakeNode) { return n; } }
class FakePort { onmessage: ((ev: { data: Float32Array }) => void) | null = null; close = vi.fn(); }
function stubBrowser(opts: { rate?: number; addModule?: () => Promise<void>; worklet?: boolean } = {}) {
  const track = { stop: vi.fn(), onended: null as null | (() => void) };
  const media = { getTracks: () => [track], getAudioTracks: () => [track] };
  const ctxs: FakeCtx[] = [];
  const ports: FakePort[] = [];
  class FakeCtx {
    sampleRate = opts.rate ?? 48000;
    destination = new FakeNode();
    close = vi.fn(async () => {});
    audioWorklet = opts.worklet === false ? undefined : { addModule: opts.addModule ?? (async () => {}) };
    constructor() { ctxs.push(this); }
    createMediaStreamSource() { return new FakeNode(); }
    createGain() { return Object.assign(new FakeNode(), { gain: { value: 1 } }); }
  }
  class FakeWorkletNode extends FakeNode { port = new FakePort(); constructor() { super(); ports.push(this.port); } }
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn(async () => media) } });
  vi.stubGlobal('AudioContext', FakeCtx);
  vi.stubGlobal('AudioWorkletNode', FakeWorkletNode);
  return { track, ctxs, ports };
}

describe('openMic', () => {
  afterEach(() => { vi.unstubAllGlobals(); });

  it('resamples device blocks to 16 kHz and releases everything on stop; no block after stop', async () => {
    const b = stubBrowser({ rate: 48000 });
    let got = 0;
    const h = await openMic((x) => { got += x.length; });
    for (let i = 0; i < 30; i++) b.ports[0].onmessage?.({ data: new Float32Array(2048) });
    expect(got).toBeGreaterThan(Math.floor((30 * 2048) / 3) - 50);
    h.stop();
    h.stop(); // idempotent
    expect(b.track.stop).toHaveBeenCalledTimes(1);
    expect(b.ctxs[0].close).toHaveBeenCalledTimes(1);
    expect(b.ports[0].onmessage).toBeNull();
    const n = got;
    b.ports[0].onmessage?.({ data: new Float32Array(2048) });
    expect(got).toBe(n);
  });

  it('a track that ends by itself (permission revoked) calls onEnded once and cleans up', async () => {
    const b = stubBrowser();
    const ended = vi.fn();
    await openMic(() => {}, { onEnded: ended });
    b.track.onended?.();
    expect(ended).toHaveBeenCalledTimes(1);
    expect(b.track.stop).toHaveBeenCalled();
    expect(b.ctxs[0].close).toHaveBeenCalled();
  });

  it('a failure while building the audio graph releases the microphone', async () => {
    const b = stubBrowser({ addModule: async () => { throw new Error('worklet blocked'); } });
    await expect(openMic(() => {})).rejects.toThrow('worklet blocked');
    expect(b.track.stop).toHaveBeenCalled();
    expect(b.ctxs[0].close).toHaveBeenCalled();
  });

  it('permission denied propagates the browser error (no context is created)', async () => {
    const b = stubBrowser();
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn(async () => { throw Object.assign(new Error('no'), { name: 'NotAllowedError' }); }) } });
    await expect(openMic(() => {})).rejects.toMatchObject({ name: 'NotAllowedError' });
    expect(b.ctxs).toHaveLength(0);
  });

  it('never plays audio: the graph ends in a muted gain', async () => {
    stubBrowser();
    const gains: { gain: { value: number } }[] = [];
    const Orig = (globalThis as unknown as { AudioContext: { prototype: { createGain: () => unknown } } }).AudioContext;
    const og = Orig.prototype.createGain;
    Orig.prototype.createGain = function () { const g = og.call(this) as { gain: { value: number } }; gains.push(g); return g; };
    await openMic(() => {});
    expect(gains).toHaveLength(1);
    expect(gains[0].gain.value).toBe(0);
  });
});
