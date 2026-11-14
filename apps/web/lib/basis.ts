// Assistant replies to business questions label each statement with its basis, e.g.
// "Fact (records): …", "Inference: …", "Forecast (ledger): …", "Assumption: …", "Hypothetical (simulated, not a forecast): …".
// Paragraphs are separated by blank lines. This module splits a reply into labelled segments for display.

export type BasisKind = 'fact' | 'inference' | 'forecast' | 'assumption' | 'hypothetical';
export type BasisSegment = { kind: BasisKind | null; label: string | null; text: string };

const KINDS: Record<string, BasisKind> = {
  fact: 'fact', inference: 'inference', forecast: 'forecast', assumption: 'assumption', hypothetical: 'hypothetical',
};

// Optional list marker / bold, the label word, an optional parenthetical qualifier, then a colon.
const LABEL_RE = /^\s*(?:[-*•]\s+)?(?:\*\*|__)?(Fact|Inference|Forecast|Assumption|Hypothetical)(\s*\([^)]{1,60}\))?(?:\*\*|__)?\s*:(?:\*\*|__)?\s*/i;

/** Parse one paragraph; returns the basis label (if it starts with one) and the remaining text. */
export function parseBasisLine(line: string): BasisSegment {
  const m = LABEL_RE.exec(line);
  if (!m) return { kind: null, label: null, text: line };
  const word = m[1].toLowerCase();
  const qualifier = m[2]?.trim() ?? '';
  const label = `${m[1][0].toUpperCase()}${word.slice(1)}${qualifier ? ` ${qualifier}` : ''}`;
  return { kind: KINDS[word], label, text: line.slice(m[0].length) };
}

/** Split a reply into paragraphs (blank-line separated; single lines that start with a label also split). */
export function parseBasis(reply: string): BasisSegment[] {
  const out: BasisSegment[] = [];
  for (const para of reply.split(/\n\s*\n/)) {
    if (!para.trim()) continue;
    // Within a paragraph, a new line that begins with a basis label starts a new segment.
    let cur: BasisSegment | null = null;
    for (const line of para.split('\n')) {
      const seg = parseBasisLine(line);
      if (seg.kind || !cur) {
        if (cur) out.push(cur);
        cur = seg;
      } else {
        cur.text += `\n${line}`;
      }
    }
    if (cur) out.push(cur);
  }
  return out;
}

export function hasBasisLabels(reply: string): boolean {
  return parseBasis(reply).some((s) => s.kind !== null);
}

export const BASIS_STYLE: Record<BasisKind, { cls: string; title: string }> = {
  fact: { cls: 'bg-emerald-50 text-emerald-800 ring-emerald-200', title: 'Read from the organisation’s records' },
  inference: { cls: 'bg-sky-50 text-sky-800 ring-sky-200', title: 'Reasoned from the records; not itself a record' },
  forecast: { cls: 'bg-indigo-50 text-indigo-800 ring-indigo-200', title: 'From the append-only prediction ledger' },
  assumption: { cls: 'bg-amber-50 text-amber-900 ring-amber-200', title: 'An assumption the answer depends on' },
  hypothetical: { cls: 'bg-violet-50 text-violet-800 ring-violet-200', title: 'Simulated scenario — not a forecast or a record' },
};
