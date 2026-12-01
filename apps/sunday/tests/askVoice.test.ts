import { describe, expect, it } from 'vitest';
import { conciseAnswer, UtteranceCollector } from '../lib/askVoice';

describe('KAIRA speaks briefly', () => {
  it('reads only the first sentence, without bracketed dates, with rupees spoken', () => {
    const a = 'Today (2026-11-30 IST): ₹152 from 1 completed order(s).\nSales over the last 7 days (2026-11-24 to 2026-11-30 IST): ₹10,215.50 from 41 orders.';
    expect(conciseAnswer(a)).toBe('Today: 152 rupees from 1 completed orders.');
  });
  it('keeps a refusal short', () => {
    const a = "I can't do that. Kaira only answers questions from Sharma Kirana Store's records; it never sends messages, changes prices or records, approves or cancels anything, or books tickets. Nothing was changed.\nI can only answer questions…";
    const s = conciseAnswer(a);
    expect(s.startsWith("I can't do that.")).toBe(true);
    expect(s.length).toBeLessThanOrEqual(171);
  });
  it('drops list bullets', () => {
    expect(conciseAnswer('• Ghee: 0.5 l in stock (about 0.5 days left).')).toBe('Ghee: 0.5 l in stock.');
  });
});

function tone(seconds: number, amp: number): Int16Array {
  const n = Math.round(16000 * seconds);
  const x = new Int16Array(n);
  for (let i = 0; i < n; i++) x[i] = Math.round(amp * 32767 * Math.sin((2 * Math.PI * 220 * i) / 16000));
  return x;
}

describe('one spoken question at a time', () => {
  it('returns the utterance once the speaker pauses, not before', () => {
    const c = new UtteranceCollector();
    expect(c.push(tone(1, 0))).toBeNull();          // silence
    expect(c.push(tone(1.2, 0.3))).toBeNull();      // speaking
    const u = c.push(tone(1.2, 0));                 // pause longer than the 0.8 s hangover
    expect(u).not.toBeNull();
    expect(u!.length).toBeGreaterThanOrEqual(16000 * 1.2);
    expect(c.push(tone(1, 0))).toBeNull();          // nothing more until someone speaks again
  });
  it('ignores a short click', () => {
    const c = new UtteranceCollector();
    c.push(tone(1, 0));
    c.push(tone(0.05, 0.4));
    expect(c.push(tone(0.2, 0))).toBeNull();
    expect(c.push(tone(1.5, 0))).toBeNull();
  });
});
