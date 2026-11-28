'use client';
import Link from 'next/link';
import { Mic } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useBiz } from '@/components/BizContext';
import { AnalyticsPanel } from '@/components/AnalyticsPanel';
import { Button, Card, Empty, ErrorBox, PageTitle, Skeleton, inputCls, useAsync } from '@/components/ui';
import { api, type ReorderCalc } from '@/lib/api';
import { reorderBreakdown } from '@/lib/reorder';
import { formatPaise, formatPaiseShort, formatQty } from '@/lib/format';

function Stat({ label, value, href }: { label: string; value: React.ReactNode; href?: string }) {
  const body = (
    <Card className={href ? 'transition-colors hover:border-glow/50' : ''}>
      <p className="text-xs uppercase tracking-wider text-fog-500">{label}</p>
      <p className="mt-2 text-2xl text-fog-100">{value}</p>
    </Card>
  );
  return href ? <Link href={href}>{body}</Link> : body;
}

function Bars({ data }: { data: { day: string; revenue_paise: number }[] }) {
  const max = Math.max(1, ...data.map((d) => d.revenue_paise));
  const w = 100 / Math.max(1, data.length);
  return (
    <svg viewBox="0 0 100 48" className="h-44 w-full" role="img" aria-label="Revenue by day">
      {data.map((d, i) => {
        const h = (d.revenue_paise / max) * 34;
        return (
          <g key={d.day}>
            <title>{`${d.day}: ${formatPaise(d.revenue_paise)}`}</title>
            <rect x={i * w + w * 0.18} y={40 - h} width={w * 0.64} height={Math.max(h, 0.4)} rx={1} fill="#7aa2ff" opacity={0.85} />
            <text x={i * w + w / 2} y={46} textAnchor="middle" fontSize={3.2} fill="#7e869b">{d.day.slice(5)}</text>
          </g>
        );
      })}
    </svg>
  );
}

/** Every input behind a suggested order (the API's one shared calculation), so the number can be checked by hand. */
function ReorderExplain({ c }: { c: ReorderCalc }) {
  return (
    <details className="mt-1 text-xs text-fog-500" data-testid="reorder-explain">
      <summary className="cursor-pointer text-fog-300 hover:text-fog-100">How this was worked out</summary>
      <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1">
        {reorderBreakdown(c).map(([k, v]) => <div key={k} className="contents"><dt className="text-fog-500">{k}</dt><dd className="break-words text-fog-200">{v}</dd></div>)}
      </dl>
      {c.notes.length > 0 && <ul className="mt-2 list-inside list-disc text-amberx">{c.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
      <p className="mt-2 text-fog-600">Rule: {c.rule}</p>
    </details>
  );
}

function Insights({ biz }: { biz: string }) {
  const q = useAsync(() => api.bizInsights(biz, 14), [biz]);
  const i = q.data;
  return (
    <section aria-labelledby="insights-h" className="space-y-3">
      <h2 id="insights-h" className="text-base text-fog-100">Insights</h2>
      {q.loading && <Skeleton className="h-24" />}
      {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
      {i && (
        <Card className="space-y-4">
          <p className="rounded-lg border border-amberx/40 bg-amberx/10 px-3 py-2 text-sm text-amberx" data-testid="insights-label">{i.label}</p>
          <p className="text-xs text-fog-500">Based on {i.basis.orders} orders over {i.window_days} days ({i.basis.days_with_sales} days with sales, {formatPaiseShort(i.basis.revenue_paise)}).</p>
          {i.headline.length > 0 && <ul className="list-inside list-disc space-y-1 text-sm">{i.headline.map((h, k) => <li key={k}>{h}</li>)}</ul>}
          <div className="grid gap-4 md:grid-cols-2 [&>*]:min-w-0">
            <div>
              <h3 className="mb-2 text-sm text-fog-300">Reorder suggestions</h3>
              {i.reorder.length === 0 ? <p className="text-sm text-fog-500">Nothing needs reordering.</p> : (
                <ul className="divide-y divide-ink-700">{i.reorder.map((r) => (
                  <li key={r.product_id} className="py-2 text-sm" data-testid="reorder-item"><span className="text-fog-100">{r.name}</span> <span className="text-amberx">order {formatQty(r.suggested_qty_milli, r.unit)}</span>
                    <p className="text-xs text-fog-500">{r.reorder ? `${formatQty(r.stock_milli, r.unit)} in stock${r.days_of_cover !== null && r.days_of_cover !== undefined ? `, about ${r.days_of_cover} days left` : ''}.` : r.reason}</p>
                    {r.reorder ? <ReorderExplain c={r.reorder} /> : null}</li>))}</ul>
              )}
            </div>
            <div>
              <h3 className="mb-2 text-sm text-fog-300">Slow movers</h3>
              {i.slow_movers.length === 0 ? <p className="text-sm text-fog-500">None.</p> : (
                <ul className="divide-y divide-ink-700">{i.slow_movers.map((p) => (
                  <li key={p.product_id} className="flex justify-between gap-2 py-2 text-sm"><span>{p.name}</span><span className="text-fog-500">{formatQty(p.stock_milli, p.unit)} in stock</span></li>))}</ul>
              )}
            </div>
          </div>
          <p className="text-xs text-fog-600">Rules: {i.rules.reorder} {i.rules.daily_rate}</p>
        </Card>
      )}
    </section>
  );
}

export default function Dashboard() {
  const { id, business } = useBiz();
  const router = useRouter();
  const s = useAsync(() => api.summary(id), [id]);
  return (
    <div>
      <PageTitle title="Dashboard" sub={`${business.name} at a glance`} />
      {business.kind === 'kirana' && (
        <Link href={`/b/${id}/counter`} data-testid="counter-cta"
          className="mb-5 flex items-center justify-between gap-4 rounded-2xl border border-glow/40 bg-glow/10 px-5 py-4 hover:bg-glow/15">
          <span>
            <span className="block text-base text-fog-100">Start at the counter</span>
            <span className="block text-sm text-fog-300">Speak the deal in Telugu, Hindi or English. Approve the sale. The books update.</span>
          </span>
          <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-glow text-ink-950"><Mic size={26} aria-hidden /></span>
        </Link>
      )}
      {s.error && <ErrorBox message={s.message} onRetry={() => void s.reload()} />}
      {s.loading && <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>}
      {s.data && (
        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Revenue today" value={formatPaise(s.data.revenue_today_paise)} />
            <Stat label="Revenue, 7 days" value={formatPaise(s.data.revenue_7d_paise)} />
            <Stat label="Orders today" value={s.data.orders_today} />
            <Stat label="Pending decisions" value={s.data.pending_decisions} href={`/b/${id}/decisions`} />
          </div>
          <Card>
            <h2 className="mb-2 text-sm text-fog-300">Revenue by day</h2>
            {s.data.revenue_by_day.length ? <Bars data={s.data.revenue_by_day} /> : <Empty title="No sales yet" hint="Revenue appears here after the first order." />}
          </Card>
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <h2 className="mb-3 text-sm text-fog-300">Low stock</h2>
              {s.data.low_stock.length === 0 ? <p className="text-sm text-fog-500">Nothing is running low.</p> : (
                <ul className="divide-y divide-ink-700">
                  {s.data.low_stock.map((p) => (
                    <li key={p.id} className="flex justify-between py-2 text-sm"><span>{p.name}</span><span className="text-amberx">{formatQty(p.stock_milli, p.unit)} left</span></li>
                  ))}
                </ul>
              )}
              <Link href={`/b/${id}/inventory`} className="mt-3 inline-block text-xs text-glow-soft hover:underline">Open inventory</Link>
            </Card>
            <Card>
              <h2 className="mb-3 text-sm text-fog-300">Top products</h2>
              {s.data.top_products.length === 0 ? <p className="text-sm text-fog-500">No sales yet.</p> : (
                <ul className="divide-y divide-ink-700">
                  {s.data.top_products.map((p) => (
                    <li key={p.product_id} className="flex justify-between gap-2 py-2 text-sm"><span>{p.name}</span><span className="text-fog-300">{formatPaiseShort(p.revenue_paise)} · qty {p.qty_milli / 1000}</span></li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
      <form className="mt-6 flex gap-2" role="search" onSubmit={(e) => { e.preventDefault(); const q = new FormData(e.currentTarget).get('q'); router.push(`/b/${id}/ask${q ? `?q=${encodeURIComponent(String(q))}` : ''}`); }}>
        <input name="q" aria-label="Ask Kaira a question" className={inputCls} placeholder="Ask Kaira about your business…" />
        <Button type="submit" variant="primary">Ask</Button>
      </form>
      <div className="mt-6"><Insights biz={id} /></div>
      <AnalyticsPanel biz={id} />
    </div>
  );
}
