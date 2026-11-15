import { describe, expect, it } from 'vitest';
import { GatedChunker, VadGate, TARGET_RATE } from '../lib/audio';

const FRAME = 320; // 20 ms at 16 kHz
const silence = (ms: number) => new Int16Array((TARGET_RATE * ms) / 1000);
const tone = (ms: number, amp = 8000) => {
  const n = (TARGET_RATE * ms) / 1000;
  const a = new Int16Array(n);
  for (let i = 0; i < n; i++) a[i] = Math.round(amp * Math.sin((2 * Math.PI * 220 * i) / TARGET_RATE));
  return a;
};
const total = (segs: { pcm: Int16Array }[]) => segs.reduce((n, s) => n + s.pcm.length, 0);

describe('VadGate', () => {
  it('never emits continuous silence', () => {
    const g = new VadGate();
    let n = 0;
    for (let i = 0; i < 100; i++) n += total(g.push(silence(100))); // 10 s
    expect(n).toBe(0);
    expect(g.isOpen).toBe(false);
  });

  it('includes pre-roll before speech onset, on the wall-clock timeline', () => {
    const g = new VadGate({ preRollMs: 1500, hangoverMs: 1000 });
    for (let i = 0; i < 40; i++) g.push(silence(100)); // 4 s silence
    const segs = g.push(tone(200));
    expect(segs).toHaveLength(1);
    // 4000 ms - 1500 ms pre-roll = starts at 2500 ms
    expect(segs[0].startMs).toBe(2500);
    expect(segs[0].pcm.length).toBe(((1500 + 200) * TARGET_RATE) / 1000);
  });

  it('keeps sending for the hangover after speech ends, then stops', () => {
    const g = new VadGate({ preRollMs: 0, hangoverMs: 1000 });
    const first = g.push(tone(200));
    expect(total(first)).toBe((200 * TARGET_RATE) / 1000);
    let sent = 0;
    for (let i = 0; i < 30; i++) sent += total(g.push(silence(100))); // 3 s silence
    expect(sent).toBe((1000 * TARGET_RATE) / 1000); // exactly the hangover
    expect(g.isOpen).toBe(false);
    expect(total(g.push(silence(500)))).toBe(0);
  });

  it('handles input not aligned to frames', () => {
    const g = new VadGate({ preRollMs: 0, hangoverMs: 0 });
    const t = tone(100);
    let n = 0;
    for (let i = 0; i < t.length; i += 123) n += total(g.push(t.subarray(i, i + 123)));
    expect(n).toBeGreaterThan(0);
    expect(n % FRAME).toBe(0);
  });
});

describe('GatedChunker', () => {
  it('produces no chunks for silence', () => {
    const c = new GatedChunker();
    let n = 0;
    for (let i = 0; i < 50; i++) n += c.push(silence(100)).length;
    n += c.flush().length;
    expect(n).toBe(0);
  });

  it('chunk offsets follow the wall clock across a silent gap', () => {
    const c = new GatedChunker({ preRollMs: 0, hangoverMs: 0 });
    const chunks = [];
    chunks.push(...c.push(tone(1000)));            // 0..1000
    for (let i = 0; i < 50; i++) chunks.push(...c.push(silence(100))); // 1000..6000 silent
    chunks.push(...c.push(tone(1000)));            // 6000..7000
    chunks.push(...c.flush());
    const offsets = chunks.map((x) => x.offsetMs);
    expect(offsets[0]).toBe(0);
    expect(offsets).toContain(6000);
    const seqs = chunks.map((x) => x.seq);
    expect(seqs).toEqual(seqs.map((_, i) => i));
  });
});
