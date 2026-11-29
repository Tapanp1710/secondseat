'use client';
import Link from 'next/link';
import { useBiz } from '@/components/BizContext';
import type { Evidence } from '@/lib/sunday';
import { evidenceHref, evidenceText } from '@/lib/sunday';

export function EvidenceChips({ items }: { items: Evidence[] }) {
  const { id, business } = useBiz();
  if (!items?.length) return null;
  const cls = 'k-trans inline-flex max-w-full items-center gap-1.5 rounded-md border border-white/[0.08] bg-white/[0.03] px-2 py-1 text-xs text-fog-300';
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Evidence">
      {items.map((e, i) => {
        const href = evidenceHref(id, e, business.kind);
        const inner = <><span className="shrink-0 text-2xs text-fog-500">{e.type}</span><span className="truncate">{evidenceText(e)}</span></>;
        return <li key={`${e.type}-${e.id}-${i}`} className="min-w-0">{href ? <Link href={href} className={`${cls} hover:border-glow/40 hover:text-fog-100`}>{inner}</Link> : <span className={cls}>{inner}</span>}</li>;
      })}
    </ul>
  );
}
