import { describe, expect, it, vi } from 'vitest';
import { MicLevelMeter, METER_FFT_SIZE, rmsOf, rmsToLevel, type AudioContextLike, type StreamLike } from '../lib/micLevel';

// All browser audio objects below are MOCKS: no real microphone, nothing recorded or uploaded.
function mockTrack() {
  const fns: (() => void)[] = [];
  return {
    stopped: false,
    stop() { this.stopped = true; },
    addEventListener: (_t: 'ended', fn: () => void) => { fns.push(fn); },
    removeEventListener: (_t: 'ended', fn: () => void) => { const i = fns.indexOf(fn); if (i >= 0) fns.splice(i, 1); },
    fireEnded() { for (const f of [...fns]) f(); },
  };
}
function mockStream() { const track = mockTrack(); return { track, stream: { getTracks: () => [track] } as StreamLike }; }

function mockAudio(sample = { value: 0 as number }) {
  const state = { closed: 0, sourceDisconnected: 0, analyserDisconnected: 0, created: 0, fftSize: 0 };
  const create = (): AudioContextLike => {
    state.created++;
    const analyser = {
      fftSize: 2048,
      getFloatTimeDomainData(buf: Float32Array) { buf.fill(sample.value); },
      disconnect() { state.analyserDisconnected++; },
    };
    return {
      createAnalyser: () => analyser,
      createMediaStreamSource: () => ({ connect: (a) => { state.fftSize = a.fftSize; }, disconnect() { state.sourceDisconnected++; } }),
      close: async () => { state.closed++; },
    };
  };
  return { create, state, sample };
}

function setup(value = 0) {
  const { stream, track } = mockStream();
  const gum = vi.fn(async () => stream);
  const audio = mockAudio({ value });
  const onEnded = vi.fn();
  const m = new MicLevelMeter({ getUserMedia: gum, createAudioContext: audio.create, onEnded });
  return { m, gum, track, audio, onEnded };
}

describe('MicLevelMeter (mock microphone)', () => {
  it('does not touch the microphone until start() is called', () => {
    const { m, gum, audio } = setup();
    expect(gum).not.toHaveBeenCalled();
    expect(audio.state.created).toBe(0);
    expect(m.level()).toBe(0);
  });

  it('start opens exactly one stream with an analyser of fftSize 512; repeated start is ignored', async () => {
    const { m, gum, audio } = setup();
    const a = m.start(); const b = m.start();
    expect(await a).toBe(true); expect(await b).toBe(true);
    expect(await m.start()).toBe(true);
    expect(gum).toHaveBeenCalledTimes(1);
    expect(audio.state.created).toBe(1);
    expect(audio.state.fftSize).toBe(METER_FFT_SIZE);
    expect(m.running).toBe(true);
  });

  it('level stays within 0..1, rises fast, decays smoothly, and silence is 0', async () => {
    const { m, audio } = setup(0.5);
    await m.start();
    const first = m.level();
    expect(first).toBeGreaterThan(0); expect(first).toBeLessThanOrEqual(1);
    let v = first;
    for (let i = 0; i < 20; i++) v = m.level();
    expect(v).toBeGreaterThan(first); expect(v).toBeLessThanOrEqual(1);
    audio.sample.value = 0;
    const down = m.level();
    expect(down).toBeLessThan(v); expect(down).toBeGreaterThan(0); // smoothed, not a jump to 0
    for (let i = 0; i < 200; i++) v = m.level();
    expect(v).toBe(0);
  });

  it('room noise below the floor is 0 and invalid samples never produce NaN', async () => {
    expect(rmsToLevel(0.005)).toBe(0);
    expect(rmsToLevel(NaN)).toBe(0);
    expect(rmsToLevel(Infinity)).toBe(0);
    expect(rmsToLevel(5)).toBe(1);
    expect(rmsOf(new Float32Array([NaN, Infinity, -Infinity]))).toBe(0);
    expect(rmsOf(new Float32Array([4, -4]))).toBe(1); // clamped to full scale
    const { m } = setup(NaN);
    await m.start();
    expect(m.level()).toBe(0);
  });

  it('stop releases every track, disconnects nodes, closes the context, and level returns 0; stop is idempotent', async () => {
    const { m, track, audio } = setup(0.4);
    await m.start();
    expect(m.level()).toBeGreaterThan(0);
    m.stop(); m.stop();
    expect(track.stopped).toBe(true);
    expect(audio.state.closed).toBe(1);
    expect(audio.state.sourceDisconnected).toBe(1);
    expect(audio.state.analyserDisconnected).toBe(1);
    expect(m.level()).toBe(0);
    expect(m.running).toBe(false);
  });

  it('stop during a pending getUserMedia releases the late stream and opens no audio graph', async () => {
    const { stream, track } = mockStream();
    let resolve!: (s: StreamLike) => void;
    const gum = vi.fn(() => new Promise<StreamLike>((r) => { resolve = r; }));
    const audio = mockAudio({ value: 0.5 });
    const m = new MicLevelMeter({ getUserMedia: gum, createAudioContext: audio.create });
    const p = m.start();
    m.stop();
    resolve(stream);
    expect(await p).toBe(false);
    expect(track.stopped).toBe(true);
    expect(audio.state.created).toBe(0);
    expect(m.level()).toBe(0);
  });

  it('a track ended by the browser stops the meter and reports onEnded', async () => {
    const { m, track, audio, onEnded } = setup(0.5);
    await m.start();
    track.fireEnded();
    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(audio.state.closed).toBe(1);
    expect(m.level()).toBe(0);
  });

  it('unavailable Web Audio or getUserMedia: available=false, level 0, never throws', async () => {
    const noAudio = new MicLevelMeter({ getUserMedia: vi.fn(), createAudioContext: null });
    expect(noAudio.available).toBe(false);
    expect(await noAudio.start()).toBe(false);
    expect(noAudio.level()).toBe(0);

    const refused = new MicLevelMeter({ getUserMedia: async () => { throw Object.assign(new Error('no'), { name: 'NotAllowedError' }); }, createAudioContext: mockAudio().create });
    expect(await refused.start()).toBe(false);
    expect(refused.available).toBe(false);
    expect(refused.level()).toBe(0);

    const { stream, track } = mockStream();
    const broken = new MicLevelMeter({ getUserMedia: async () => stream, createAudioContext: () => { throw new Error('no audio'); } });
    expect(await broken.start()).toBe(false);
    expect(track.stopped).toBe(true); // the stream is not leaked
    expect(broken.level()).toBe(0);

    const nodeDefaults = new MicLevelMeter(); // node test env: no window / mediaDevices
    expect(await nodeDefaults.start()).toBe(false);
    expect(nodeDefaults.level()).toBe(0);
  });

  it('can be started again after stop (one stream per start)', async () => {
    const { m, gum } = setup(0.5);
    await m.start(); m.stop();
    await m.start();
    expect(gum).toHaveBeenCalledTimes(2);
    expect(m.running).toBe(true);
  });
});
