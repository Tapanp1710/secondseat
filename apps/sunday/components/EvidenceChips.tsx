'use client';
import Link from 'next/link';
import { useBiz } from '@/components/BizContext';
import type { Evidence } from '@/lib/sunday';
import { evidenceHref, evidenceText } from '@/lib/sunday';

export function EvidenceChips({ items }: { items: Evidence[] }) {
  const { id, business } = useBiz();
  if (!items?.length) return null;
  const cls = 'inline-flex max-w-full items-center gap-1 rounded-full border border-ink-600 bg-ink-900 px-2.5 py-1 text-xs text-fog-300';
  return (
    <ul className="flex flex-wrap gap-2" aria-label="Evidence">
      {items.map((e, i) => {
        const href = evidenceHref(id, e, business.kind);
        const inner = <><span className="text-fog-500">{e.type}</span><span className="truncate">{evidenceText(e)}</span></>;
        return <li key={`${e.type}-${e.id}-${i}`} className="min-w-0">{href ? <Link href={href} className={`${cls} hover:border-glow/60 hover:text-fog-100`}>{inner}</Link> : <span className={cls}>{inner}</span>}</li>;
      })}
    </ul>
  );
}
