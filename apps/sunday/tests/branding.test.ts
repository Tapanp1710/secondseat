import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ApiError, errorText } from '../lib/api';
import { ASSISTANT_LABEL, BRAND_LINE, PRODUCT_NAME, TAGLINE } from '../lib/brand';
import { agreementInfo } from '../lib/decision';
import { operationActorText } from '../lib/sunday';

// Round 6: the product formerly called Sunday is named Kaira (docs/sunday/KAIRA_RENAME.md). Code identifiers keep their
// names (apps/sunday, lib/sunday.ts, /api/sunday, flattenSundayAnalytics, 'sunday-capture'); nothing a person sees may
// still name the product "Sunday". Both businesses (Kirana and WovenWhale) share these screens and components.
const ROOT = join(__dirname, '..');
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.(tsx?|mjs)$/.test(n) ? [p] : [];
  });
}
/** Source without comments (block comments, and line comments that start a line or follow whitespace). */
function stripComments(src: string): string {
  return src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '$1');
}
const PRODUCT_WORD = /\bSunday\b|\bSUNDAY\b/;

describe('Kaira brand', () => {
  it('brand constants', () => {
    expect(PRODUCT_NAME).toBe('Kaira');
    expect(TAGLINE).toBe('Your AI Business Companion');
    expect(BRAND_LINE).toBe('Kaira — Your AI Business Companion');
    expect(ASSISTANT_LABEL).toBe('Ask Kaira');
  });

  it('the browser title and metadata use the brand line', () => {
    const layout = readFileSync(join(ROOT, 'app', 'layout.tsx'), 'utf-8');
    expect(layout).toMatch(/title: BRAND_LINE/);
    expect(layout).toMatch(/applicationName: PRODUCT_NAME/);
  });

  it('home, navigation and the assistant say Kaira', () => {
    expect(readFileSync(join(ROOT, 'app', 'page.tsx'), 'utf-8')).toMatch(/>Kaira<\/h1>/);
    // the wordmark lives in the orb dock of the navigation since the dedicated orb page
    expect(readFileSync(join(ROOT, 'components', 'OrbDock.tsx'), 'utf-8')).toMatch(/>KAIRA<\/Link>/);
    const ask = readFileSync(join(ROOT, 'app', 'b', '[biz]', 'ask', 'page.tsx'), 'utf-8');
    expect(ask).toMatch(/title="Ask Kaira"/);
    expect(readFileSync(join(ROOT, 'app', 'b', '[biz]', 'dashboard', 'page.tsx'), 'utf-8')).toMatch(/aria-label="Ask Kaira a question"/);
    // The orb's accessible names live in the shared orb contract (lib/orbState.ts, ORB_LABEL) since the round-10 orb.
    const orb = readFileSync(join(ROOT, 'lib', 'orbState.ts'), 'utf-8');
    for (const label of ['Kaira is idle', 'Kaira is listening', 'Kaira is working', 'Kaira needs your approval', 'Kaira has an error',
      'Kaira is waiting for microphone permission', 'Kaira is paused, microphone off', 'Kaira is reviewing the conversation']) {
      expect(orb).toContain(`'${label}'`);
    }
  });

  it('no app, component or lib file shows "Sunday" as the product name (comments and identifiers excluded)', () => {
    const offenders = ['app', 'components', 'lib'].flatMap((d) => sources(join(ROOT, d))).flatMap((f) =>
      stripComments(readFileSync(f, 'utf-8')).split('\n').filter((l) => PRODUCT_WORD.test(l)).map((l) => `${f}: ${l.trim()}`));
    expect(offenders).toEqual([]);
  });

  it('the scan sees through identifiers but catches visible text', () => {
    expect(PRODUCT_WORD.test(stripComments("const x = flattenSundayAnalytics(r); // Sunday API shape"))).toBe(false);
    expect(PRODUCT_WORD.test(stripComments("<p>Sunday is listening</p>"))).toBe(true);
    expect(PRODUCT_WORD.test(stripComments("<Link>SUNDAY</Link>"))).toBe(true);
  });

  it('messages built at run time say Kaira', () => {
    expect(readFileSync(join(ROOT, 'lib', 'api.ts'), 'utf-8')).toContain("'Cannot reach the Kaira API. Check that the backend is running.'");
    expect(errorText(new ApiError(409, 'conflict', 'the price changed'))).toMatch(/^The price changed since Kaira proposed this/);
    const unknown = agreementInfo({ agreement: 'unknown' } as unknown as Parameters<typeof agreementInfo>[0]);
    expect(unknown?.explain).toMatch(/^Kaira cannot tell/);
  });

  it("operation history shows the stored actor label 'sunday' as Kaira; people and other labels are unchanged", () => {
    expect(operationActorText({ actor_label: 'sunday', actor: null })).toBe('Kaira');
    expect(operationActorText({ actor_label: 'user', actor: 'Ravi Sharma (Kirana owner)' })).toBe('user');
    expect(operationActorText({ actor_label: null, actor: 'Ravi Sharma (Kirana owner)' })).toBe('Ravi Sharma (Kirana owner)');
    expect(operationActorText({ actor_label: 'worker' })).toBe('worker');
    expect(operationActorText({})).toBeNull();
  });
});
