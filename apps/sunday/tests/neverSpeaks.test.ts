import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// Invariant: Sunday is an invisible observer. It never speaks to or interrupts customers, so no screen may use speech
// synthesis (at the Kirana counter the customer would hear it and the live microphone could pick it up).
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.(tsx?|mjs)$/.test(n) ? [p] : [];
  });
}
const ROOT = join(__dirname, '..');

describe('Sunday never speaks', () => {
  it('no app, component or lib file uses speech synthesis', () => {
    const offenders = ['app', 'components', 'lib'].flatMap((d) => sources(join(ROOT, d)))
      .filter((f) => /speechSynthesis|SpeechSynthesisUtterance/.test(readFileSync(f, 'utf-8')));
    expect(offenders).toEqual([]);
  });
  it('the counter page in particular has no speaking path', () => {
    const src = readFileSync(join(ROOT, 'app', 'b', '[biz]', 'counter', 'page.tsx'), 'utf-8');
    expect(src).not.toMatch(/speechSynthesis|SpeechSynthesisUtterance|setSpeaking|'speaking'/);
  });
});
