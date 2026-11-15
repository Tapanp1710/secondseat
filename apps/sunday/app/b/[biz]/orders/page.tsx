'use client';
import { useState } from 'react';
import Link from 'next/link';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Badge, Empty, ErrorBox, PageTitle, SkeletonList, useAsync } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDateTime, formatPaise, formatPaiseShort, formatQty } from '@/lib/format';

export default function Orders() {
  const { id, business } = useBiz();
  const o = useAsync(() => api.orders(id), [id]);
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div>
      <PageTitle title="Orders" sub="Storefront and counter sales" />
      {o.loading && <SkeletonList />}
      {o.error && <ErrorBox message={o.message} onRetry={() => void o.reload()} />}
      {o.data && o.data.items.length === 0 && (
        <Empty title="No orders yet" hint="Orders show up here once a sale is placed or confirmed.">
          {business.kind === 'kirana' && <Link className="text-sm text-glow-soft hover:underline" href={`/b/${id}/store`}>Open the store</Link>}
        </Empty>
      )}
      <ul className="space-y-2">
        {o.data?.items.map((r) => {
          const isOpen = open === r.id;
          return (
            <li key={r.id} className="rounded-xl border border-ink-700 bg-ink-850">
              <button className="flex w-full items-center gap-3 px-4 py-3 text-left" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : r.id)}>
                {isOpen ? <ChevronDown size={16} aria-hidden /> : <ChevronRight size={16} aria-hidden />}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{r.customer_name || 'Walk-in'} · {r.items.length} item{r.items.length === 1 ? '' : 's'}</span>
                  <span className="block text-xs text-fog-500">{formatDateTime(r.created_at)}</span>
                </span>
                <Badge tone={r.channel === 'counter' ? 'blue' : 'slate'}>{r.channel}</Badge>
                <span className="w-24 text-right text-sm">{formatPaise(r.total_paise)}</span>
              </button>
              {isOpen && (
                <div className="border-t border-ink-700 px-4 py-3">
                  <ul className="space-y-1 text-sm">
                    {r.items.map((l, i) => (
                      <li key={i} className="flex justify-between gap-2"><span>{l.name} · {formatQty(l.qty_milli, l.unit)} at {formatPaiseShort(l.unit_price_paise)}/{l.unit}</span><span>{formatPaise(l.line_paise)}</span></li>
                    ))}
                  </ul>
                  {r.decision_id && <Link className="mt-2 inline-block text-xs text-glow-soft hover:underline" href={`/b/${id}/decisions`}>Confirmed from a decision</Link>}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
