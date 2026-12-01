// Ask KAIRA hands-free conversation: microphone audio -> one spoken question at a time -> a short spoken reply.
import { VadGate, TARGET_RATE, rmsInt16 } from './audio';

const MIN_SAMPLES = Math.round(TARGET_RATE * 0.5);  // shorter bursts are coughs and clicks, not questions
const MAX_SAMPLES = TARGET_RATE * 25;               // the server takes at most 30 s; flush long monologues early

/** Collects speech from 16 kHz PCM16 blocks and returns a whole utterance once the speaker pauses (~0.8 s). */
export class UtteranceCollector {
  private gate = new VadGate({ preRollMs: 300, hangoverMs: 800 });
  private parts: Int16Array[] = [];
  private n = 0;

  push(block: Int16Array): Int16Array | null {
    for (const s of this.gate.push(block)) { this.parts.push(s.pcm); this.n += s.pcm.length; }
    if (this.n && (!this.gate.isOpen || this.n >= MAX_SAMPLES)) return this.flush();
    return null;
  }

  /** Drop anything collected so far (e.g. KAIRA's own voice while it was speaking). */
  reset(): void { this.parts = []; this.n = 0; }

  get hearing(): boolean { return this.gate.isOpen; }

  private flush(): Int16Array | null {
    const out = new Int16Array(this.n);
    let o = 0;
    for (const p of this.parts) { out.set(p, o); o += p.length; }
    this.reset();
    // at least 0.25 s of real speech (20 ms frames above the gate's threshold), not just pre-roll and hangover
    const frame = TARGET_RATE / 50;
    let loud = 0;
    for (let i = 0; i + frame <= out.length; i += frame) if (rmsInt16(out.subarray(i, i + frame)) > this.gate.threshold) loud++;
    return out.length >= MIN_SAMPLES && loud >= 12 ? out : null;
  }
}

/** KAIRA's spoken reply: the answer's first sentence, without dates in brackets or table detail, rupees read out. */
export function conciseAnswer(answer: string, maxChars = 170): string {
  const first = answer.split('\n').map((l) => l.replace(/^[•\-\s]+/, '').trim()).find(Boolean) ?? '';
  let s = first
    .replace(/\b(\w+)\(s\)/g, '$1s')               // "order(s)" -> "orders" (before brackets are dropped)
    .replace(/\s*\([^)]*\)/g, '')                 // "(2026-11-30 IST)", "(pending, created …)"
    .replace(/₹\s?([\d,]+(?:\.\d+)?)/g, (_, n: string) => `${n.replace(/,/g, '')} rupees`)
    .replace(/\s+([:;,.])/g, '$1')
    .replace(/\s{2,}/g, ' ')
    .trim();
  if (s.length > maxChars) {
    const cut = s.slice(0, maxChars);
    const end = Math.max(cut.lastIndexOf('. '), cut.lastIndexOf('; '), cut.lastIndexOf(', '));
    s = (end > 40 ? cut.slice(0, end) : cut.replace(/\s+\S*$/, '')).replace(/[,;:]$/, '') + '.';
  }
  return s;
}
