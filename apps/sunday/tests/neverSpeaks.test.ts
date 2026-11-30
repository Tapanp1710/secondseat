import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// Invariant: only the KAIRA voice agent speaks (its page and lib/voice.ts). Every other screen, the counter page in
// particular, stays a silent observer: a speaking screen next to a live microphone would hear itself.
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.(tsx?|mjs)$/.test(n) ? [p] : [];
  });
}
const ROOT = join(__dirname, '..');

describe('only the voice agent speaks', () => {
  it('no app, component or lib file except the agent uses speech synthesis', () => {
    const offenders = ['app', 'components', 'lib'].flatMap((d) => sources(join(ROOT, d)))
      .filter((f) => !/[\\/]agent[\\/]|[\\/]voice\.ts$/.test(f))
      .filter((f) => /speechSynthesis|SpeechSynthesisUtterance/.test(readFileSync(f, 'utf-8')));
    expect(offenders).toEqual([]);
  });
  it('the counter page in particular has no speaking path', () => {
    const src = readFileSync(join(ROOT, 'app', 'b', '[biz]', 'counter', 'page.tsx'), 'utf-8');
    expect(src).not.toMatch(/speechSynthesis|SpeechSynthesisUtterance|setSpeaking|'speaking'/);
  });
});
