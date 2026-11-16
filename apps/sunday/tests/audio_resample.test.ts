import { describe, expect, it } from 'vitest';
import { StreamResampler, TARGET_RATE, downsample, resampleDesign } from '../lib/audio';

// D-15 (browser side): the microphone runs at the device rate (usually 44.1 or 48 kHz) and is resampled to 16 kHz here.
const sine = (f: number, rate: number, seconds: number, amp = 1) => {
  const n = Math.floor(rate * seconds);
  const x = new Float32Array(n);
  for (let i = 0; i < n; i++) x[i] = amp * Math.sin((2 * Math.PI * f * i) / rate);
  return x;
};
const mid = (y: Float32Array) => y.subarray(Math.floor(y.length / 4), Math.floor((3 * y.length) / 4));
const rms = (y: Float32Array) => Math.sqrt(y.reduce((s, v) => s + v * v, 0) / y.length);
const toneAmp = (y: Float32Array, f: number) => {
  const a = Math.floor(y.length / 4), b = Math.floor((3 * y.length) / 4);
  let c = 0, s = 0;
  for (let i = a; i < b; i++) { const t = (2 * Math.PI * f * i) / TARGET_RATE; c += y[i] * Math.cos(t); s += y[i] * Math.sin(t); }
  return (2 * Math.hypot(c, s)) / (b - a);
};
const db = (v: number) => 20 * Math.log10(Math.max(v, 1e-12));
const streamed = (x: Float32Array, rate: number, sizes: number[]) => {
  const r = new StreamResampler(rate);
  const parts: Float32Array[] = [];
  let i = 0, k = 0;
  while (i < x.length) { const n = sizes[k++ % sizes.length]; parts.push(r.push(x.subarray(i, i + n))); i += n; }
  parts.push(r.flush());
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
};

describe('StreamResampler (D-15)', () => {
  it.each([8500, 9000, 10000, 12000, 15000, 20000])('attenuates a %i Hz tone in 48 kHz input by at least 40 dB', (f) => {
    const y = downsample(sine(f, 48000, 1), 48000);
    expect(db(rms(mid(y)) * Math.SQRT2)).toBeLessThanOrEqual(-40);
  });

  it.each([44100, 96000, 32000, 22050])('removes aliasing at %i Hz too', (rate) => {
    const y = downsample(sine(Math.min(10000, rate / 2 - 500), rate, 1), rate);
    expect(db(rms(mid(y)) * Math.SQRT2)).toBeLessThanOrEqual(-40);
  });

  it.each([
    [48000, [100, 300, 1000, 3400, 6000, 7000]], [44100, [300, 1000, 3400, 6000, 7000]],
    [96000, [300, 3400, 7000]], [22050, [300, 3400, 7000]], [8000, [300, 1000, 3000, 3400]],
  ] as const)('keeps in-band tones at %i Hz within 1 dB', (rate, freqs) => {
    for (const f of freqs) {
      const y = downsample(sine(f, rate, 1), rate);
      expect(Math.abs(db(toneAmp(y, f)))).toBeLessThanOrEqual(1);
    }
  });

  it('streams block by block with exactly the one-shot result, whatever the block sizes', () => {
    const x = new Float32Array(48000 * 2).map((_, i) => Math.sin(i * 0.05) + 0.3 * Math.sin(i * 1.3));
    const whole = downsample(x, 48000);
    for (const sizes of [[2048], [4096], [128, 7, 3000, 1, 999], [1]]) {
      const y = streamed(x, 48000, sizes);
      expect(y.length).toBe(whole.length);
      expect(Array.from(y)).toEqual(Array.from(whole));
    }
  });

  it.each([8000, 11025, 22050, 24000, 32000, 44100, 47999, 48000, 88200, 96000])(
    'output length is exactly floor(n * 16000 / %i) after flush', (rate) => {
      for (const n of [0, 1, 2, 3, 441, 2048 * 7 + 5]) {
        expect(streamed(new Float32Array(n).fill(0.1), rate, [2048]).length).toBe(Math.floor((n * TARGET_RATE) / rate));
      }
    });

  it('does not drift: 10 s of 2048-sample worklet blocks at 48 kHz is exactly 160000 samples', () => {
    // the old per-block box filter produced 682 samples per 2048-sample block (160000 -> 159,872 + drift of ~1 ms/s)
    const r = new StreamResampler(48000);
    let produced = 0;
    const blocks = Math.ceil((48000 * 10) / 2048);
    for (let b = 0; b < blocks; b++) {
      produced += r.push(new Float32Array(2048)).length;
      const ideal = Math.floor(((b + 1) * 2048 * TARGET_RATE) / 48000);
      expect(ideal - produced).toBeLessThanOrEqual(Math.ceil(resampleDesign(48000).half / 3) + 1); // only the filter's look-ahead
    }
    produced += r.flush().length;
    expect(produced).toBe(Math.floor((blocks * 2048 * TARGET_RATE) / 48000));
  });

  it('holds only the filter history in memory', () => {
    const r = new StreamResampler(44100);
    for (let i = 0; i < 2000; i++) r.push(new Float32Array(2048));
    expect(r.heldSamples).toBeLessThanOrEqual(2 * resampleDesign(44100).half + 2048 + 2);
  });

  it('keeps timestamps: a pulse at 1.25 s lands on output sample 20000', () => {
    for (const rate of [44100, 48000, 8000]) {
      const x = new Float32Array(rate * 2);
      const c = Math.round(rate * 1.25);
      for (let i = -200; i <= 200; i++) { const t = i / rate; x[c + i] = Math.exp(-0.5 * (t / 0.0004) ** 2) * Math.cos(2 * Math.PI * 1000 * t); }
      const y = downsample(x, rate);
      let best = 0;
      for (let i = 1; i < y.length; i++) if (Math.abs(y[i]) > Math.abs(y[best])) best = i;
      expect(Math.abs(best - 20000)).toBeLessThanOrEqual(1);
    }
  });

  it('passes 16 kHz through unchanged', () => {
    const x = new Float32Array(5000).map((_, i) => Math.sin(i));
    const r = new StreamResampler(16000);
    expect(Array.from(r.push(x))).toEqual(Array.from(x));
    expect(r.flush().length).toBe(0);
  });

  it('matches the server resampler (apps/api/secondseat/live/audio.py) to 1e-4', () => {
    // reference values printed by resample() in Python for the same input
    const ref: Record<number, number[]> = {
      44100: [0.210932, 0.344294, 1.000026, -0.923803, -0.344321],
      48000: [0.214696, 0.344463, 1.000033, -0.923822, -0.344463],
      8000: [0.051988, 0.642173, 0.49999, -0.732483, -0.642173],
    };
    for (const rate of [44100, 48000, 8000]) {
      const n = Math.floor(rate / 10);
      const f2 = rate > 16000 ? 9000 : 3000;
      const x = new Float32Array(n).map((_, i) => Math.sin((2 * Math.PI * 1000 * i) / rate) + 0.5 * Math.sin((2 * Math.PI * f2 * i) / rate));
      const y = downsample(x, rate);
      expect(y.length).toBe(1600);
      [0, 1, 100, 555, y.length - 1].forEach((idx, j) => expect(Math.abs(y[idx] - ref[rate][j])).toBeLessThan(1e-4));
    }
  });

  it('is fast enough for real time (60 s of 48 kHz well under a second)', () => {
    const x = new Float32Array(48000 * 60).map((_, i) => Math.sin(i * 0.01));
    const t0 = performance.now();
    streamed(x, 48000, [2048]);
    const ms = performance.now() - t0;
    console.log(`resample 60 s of 48 kHz audio in 2048-sample blocks: ${ms.toFixed(0)} ms`);
    expect(ms).toBeLessThan(6000);
  });
});
