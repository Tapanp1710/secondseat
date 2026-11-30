import { describe, expect, it } from 'vitest';
import { parseWake, spokenAnswer } from '../lib/wake';

describe('Hey Kaira', () => {
  it.each([
    ['Hey Kaira, how much sales did I do today?', 'how much sales did I do today?'],
    ['hey kyra how much did I sell today', 'how much did I sell today'],
    ['Kaira what is low in stock', 'what is low in stock'],
    ['OK Keira, aloo ka stock kitna hai?', 'aloo ka stock kitna hai?'],
    ['హే కైరా, ఈరోజు ఎంత అమ్మాను?', 'ఈరోజు ఎంత అమ్మాను?'],
    ['हे कायरा आज कितनी बिक्री हुई', 'आज कितनी बिक्री हुई'],
    ['Hey Kaira', ''],
  ])('"%s" is a question for KAIRA', (line, q) => {
    expect(parseWake(line)).toEqual({ wake: true, question: q });
  });
  it.each(['ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?', 'aloo 40 rupaye kilo', 'okra 2 kilo', 'Karan said 38', 'hey there'])('"%s" is a counter line', (line) => {
    expect(parseWake(line).wake).toBe(false);
  });
  it('speaks the first sentences of an answer, with rupees read out', () => {
    const s = spokenAnswer('Today (2026-11-30 IST): ₹152 from 1 completed order(s).\nSales over the last 7 days: ₹10,215.50 from 41 orders.\n' + 'x'.repeat(400));
    expect(s).toContain('152 rupees from 1 completed order');
    expect(s.length).toBeLessThanOrEqual(320);
  });
});
