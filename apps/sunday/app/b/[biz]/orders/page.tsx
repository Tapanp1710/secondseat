'use client';
import { useState } from 'react';
import Link from 'next/link';
import { ChevronRight } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Badge, Button, Empty, ErrorBox, PageTitle, SkeletonList, useAsync } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDateTime, formatPaise, formatPaiseShort, formatQty } from '@/lib/format';

const STEP = 30;

export default function Orders() {
  const { id, business } = useBiz();
  const o = useAsync(() => api.orders(id), [id]);
  const [open, setOpen] = useState<number | null>(null);
  const [shown, setShown] = useState(STEP);
  const items = o.data?.items ?? [];
  return (
    <div>
      <PageTitle title="Orders" sub="Storefront and counter sales" />
      {o.loading && <SkeletonList />}
      {o.error && <ErrorBox message={o.message} onRetry={() => void o.reload()} />}
      {o.data && items.length === 0 && (
        <Empty title="No orders yet" hint="Orders show up here once a sale is placed or confirmed.">
          {business.kind === 'kirana' && <Link className="text-sm text-glow-soft hover:underline" href={`/b/${id}/store`}>Open the store</Link>}
        </Empty>
      )}
      {items.length > 0 && (
        <section className="k-panel overflow-hidden" aria-labelledby="orders-h">
          <div className="flex items-baseline justify-between gap-3 border-b border-white/[0.07] px-4 py-3.5 sm:px-5">
            <h2 id="orders-h" className="text-sm font-semibold text-fog-200">Recent orders</h2>
            <span className="text-xs text-fog-500">Latest <span className="k-num">{Math.min(shown, items.length)}</span> of <span className="k-num">{items.length}</span></span>
          </div>
          <ul className="k-rows">
            {items.slice(0, shown).map((r) => {
              const isOpen = open === r.id;
              return (
                <li key={r.id} className={isOpen ? 'bg-white/[0.025]' : undefined}>
                  <button className="k-trans flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-white/[0.025] sm:px-5" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : r.id)}>
                    <ChevronRight size={15} aria-hidden className={`k-trans shrink-0 text-fog-500 ${isOpen ? 'rotate-90' : ''}`} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm text-fog-100">{r.customer_name || 'Walk-in'}<span className="text-fog-500"> · {r.items.length} item{r.items.length === 1 ? '' : 's'}</span></span>
                      <span className="block truncate text-xs text-fog-500"><span className="k-num">{formatDateTime(r.created_at)}</span>{r.items.length > 0 && <> · {r.items.map((l) => l.name).join(", ")}</>}</span>
                    </span>
                    <Badge tone={r.channel === 'counter' ? 'blue' : 'slate'}>{r.channel}</Badge>
                    <span className="k-num w-20 shrink-0 text-right text-sm text-fog-100 sm:w-28">{formatPaise(r.total_paise)}</span>
                  </button>
                  {isOpen && (
                    <div className="pb-3.5 pl-11 pr-4 sm:pl-12 sm:pr-5">
                      <ul className="k-inset k-rows px-3">
                        {r.items.map((l, i) => (
                          <li key={i} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                            <span className="min-w-0 text-fog-200">{l.name} · {formatQty(l.qty_milli, l.unit)} at {formatPaiseShort(l.unit_price_paise)}/{l.unit}</span>
                            <span className="k-num shrink-0 text-fog-100">{formatPaise(l.line_paise)}</span>
                          </li>
                        ))}
                      </ul>
                      {r.decision_id && <Link className="mt-2 inline-block text-xs text-glow-soft hover:underline" href={`/b/${id}/decisions`}>Confirmed from a decision</Link>}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {items.length > shown && (
            <div className="flex justify-center border-t border-white/[0.07] py-2.5">
              <Button variant="ghost" className="!min-h-[32px] text-xs" onClick={() => setShown((n) => n + STEP)}>Show more</Button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
