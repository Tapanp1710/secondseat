'use client';
import Link from 'next/link';
import { ArrowRight, Mic } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useBiz } from '@/components/BizContext';
import { AnalyticsPanel, BarChart } from '@/components/AnalyticsPanel';
import { Button, Card, Empty, ErrorBox, PageTitle, Section, Skeleton, Stat, StatRow, inputCls, useAsync } from '@/components/ui';
import { api, type ReorderCalc, type Summary } from '@/lib/api';
import { reorderBreakdown } from '@/lib/reorder';
import { formatPaise, formatPaiseShort, formatQty } from '@/lib/format';
import { compactRupees, dayParts, plural, sentenceCase } from '@/lib/display';

function RevenueByDay({ data }: { data: Summary['revenue_by_day'] }) {
  const total = data.reduce((a, d) => a + d.revenue_paise, 0);
  const first = dayParts(data[0].day), last = dayParts(data[data.length - 1].day);
  return (
    <Section title="Revenue by day" meta={`${first.date} to ${last.date} · ${formatPaiseShort(total)}`}>
      <div className="pt-3">
        <BarChart caption="Revenue by day" height="h-48 lg:h-64" bars={data.map((d) => {
          const p = dayParts(d.day);
          return { key: d.day, label: p.date.split(' ')[0], sub: p.weekday, value: d.revenue_paise, valueText: compactRupees(d.revenue_paise), srText: `${p.full}: ${formatPaise(d.revenue_paise)}` };
        })} />
      </div>
    </Section>
  );
}

/** Every input behind a suggested order (the API's one shared calculation), so the number can be checked by hand. */
function ReorderExplain({ c }: { c: ReorderCalc }) {
  return (
    <details className="mt-1.5 text-xs text-fog-500" data-testid="reorder-explain">
      <summary className="k-trans cursor-pointer text-fog-300 hover:text-fog-100">How this was worked out</summary>
      <dl className="k-inset mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 px-3 py-2.5">
        {reorderBreakdown(c).map(([k, v]) => <div key={k} className="contents"><dt className="text-fog-500">{k}</dt><dd className="k-num break-words text-fog-200">{v}</dd></div>)}
      </dl>
      {c.notes.length > 0 && <ul className="mt-2 space-y-1 text-amberx">{c.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
      <p className="mt-2 leading-relaxed text-fog-600">Rule: {c.rule}</p>
    </details>
  );
}

function Insights({ biz }: { biz: string }) {
  const q = useAsync(() => api.bizInsights(biz, 14), [biz]);
  const i = q.data;
  return (
    <Card className="sm:p-6">
      <section aria-labelledby="insights-h">
        <div className="mb-5">
          <h2 id="insights-h" className="text-base font-semibold text-fog-100">Insights</h2>
          {i && (
            <p className="mt-0.5 text-xs text-fog-500">
              {plural(i.basis.orders, 'order')} over {i.window_days} days, {i.basis.days_with_sales} with sales, {formatPaiseShort(i.basis.revenue_paise)} · <span data-testid="insights-label">{sentenceCase(i.label)}</span>
            </p>
          )}
        </div>
        {q.loading && <Skeleton className="h-24" />}
        {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
        {i && (
          <div className="space-y-6">
            {i.headline.length > 0 && (
              <ul className="space-y-1.5 text-sm text-fog-200">
                {i.headline.map((h, k) => <li key={k} className="flex gap-2.5"><span aria-hidden className="mt-[0.6em] h-1 w-1 shrink-0 rounded-full bg-fog-500" /><span className="min-w-0">{h}</span></li>)}
              </ul>
            )}
            <div className="grid gap-x-12 gap-y-6 border-t border-white/[0.07] pt-6 md:grid-cols-2 [&>*]:min-w-0">
              <div>
                <h3 className="mb-2 text-sm font-semibold text-fog-100">Reorder suggestions</h3>
                {i.reorder.length === 0 ? <p className="text-sm text-fog-500">Nothing needs reordering.</p> : (
                  <ul className="k-rows">{i.reorder.map((r) => (
                    <li key={r.product_id} className="py-3 text-sm" data-testid="reorder-item">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="min-w-0 text-fog-100">{r.name}</span>
                        <span className="k-num shrink-0 text-amberx">order {formatQty(r.suggested_qty_milli, r.unit)}</span>
                      </div>
                      <p className="k-num mt-0.5 text-xs text-fog-500">{r.reorder ? `${formatQty(r.stock_milli, r.unit)} in stock${r.days_of_cover !== null && r.days_of_cover !== undefined ? `, about ${r.days_of_cover} days left` : ''}.` : r.reason}</p>
                      {r.reorder ? <ReorderExplain c={r.reorder} /> : null}
                    </li>))}
                  </ul>
                )}
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-fog-100">Slow movers</h3>
                {i.slow_movers.length === 0 ? <p className="text-sm text-fog-500">None.</p> : (
                  <ul className="k-rows">{i.slow_movers.map((p) => (
                    <li key={p.product_id} className="flex justify-between gap-3 py-3 text-sm"><span className="min-w-0 text-fog-100">{p.name}</span><span className="k-num shrink-0 text-fog-300">{formatQty(p.stock_milli, p.unit)} in stock</span></li>))}
                  </ul>
                )}
              </div>
            </div>
            <details className="text-xs text-fog-500">
              <summary className="k-trans cursor-pointer text-fog-300 hover:text-fog-100">How this is calculated</summary>
              <p className="mt-2 leading-relaxed">Rules: {i.rules.reorder} {i.rules.daily_rate}</p>
            </details>
          </div>
        )}
      </section>
    </Card>
  );
}

export default function Dashboard() {
  const { id, business } = useBiz();
  const router = useRouter();
  const s = useAsync(() => api.summary(id), [id]);
  const d = s.data;
  const kirana = business.kind === 'kirana';
  return (
    <div className="space-y-6">
      <PageTitle title="Dashboard" sub={`${business.name} at a glance`} />

      <Card className="sm:p-6">
        {s.error && <ErrorBox message={s.message} onRetry={() => void s.reload()} />}
        {s.loading && <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-14" />)}</div>}
        {d && (
          <StatRow>
            <Stat label="Revenue today" value={formatPaise(d.revenue_today_paise)} />
            <Stat label="Revenue, 7 days" value={formatPaise(d.revenue_7d_paise)} />
            <Stat label="Orders today" value={d.orders_today} />
            <Stat label="Pending decisions" value={d.pending_decisions} tone={d.pending_decisions > 0 ? 'amber' : undefined}
              hint={<Link href={`/b/${id}/decisions`} className="k-trans text-glow-soft hover:text-fog-100">{d.pending_decisions > 0 ? 'Review decisions' : 'Open decisions'}</Link>} />
          </StatRow>
        )}
        <div className={`mt-6 grid gap-4 border-t border-white/[0.07] pt-6 ${kirana ? 'lg:grid-cols-2' : ''}`}>
          {kirana && (
            <Link href={`/b/${id}/counter`} data-testid="counter-cta"
              className="k-inset k-trans group flex items-center gap-4 px-4 py-3.5 hover:border-glow/40 hover:bg-glow/[0.06]">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-glow text-ink-950 shadow-[0_6px_18px_-8px_rgba(130,167,255,0.8)]"><Mic size={20} aria-hidden /></span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-fog-100">Start at the counter</span>
                <span className="block text-xs leading-relaxed text-fog-500">Speak the deal in Telugu, Hindi or English. Approve the sale. The books update.</span>
              </span>
              <ArrowRight size={16} aria-hidden className="k-trans shrink-0 text-fog-500 group-hover:translate-x-0.5 group-hover:text-fog-100" />
            </Link>
          )}
          <form className="flex min-w-0 items-center gap-2 self-center" role="search" onSubmit={(e) => { e.preventDefault(); const q = new FormData(e.currentTarget).get('q'); router.push(`/b/${id}/ask${q ? `?q=${encodeURIComponent(String(q))}` : ''}`); }}>
            <input name="q" aria-label="Ask Kaira a question" className={`${inputCls} min-h-[44px]`} placeholder="Ask Kaira about your business…" />
            <Button type="submit" variant={kirana ? 'default' : 'primary'} className="min-h-[44px] shrink-0">Ask</Button>
          </form>
        </div>
      </Card>

      {d && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
          <Card className="sm:p-6">
            {d.revenue_by_day.length ? <RevenueByDay data={d.revenue_by_day} /> : (
              <Section title="Revenue by day"><Empty title="No sales yet" hint="Revenue appears here after the first order." /></Section>
            )}
          </Card>
          <Card className="space-y-6 sm:p-6">
            <Section title="Low stock" meta={d.low_stock.length ? plural(d.low_stock.length, 'product') : undefined}
              actions={<Link href={`/b/${id}/inventory`} className="k-trans text-xs text-glow-soft hover:text-fog-100">Open inventory</Link>}>
              {d.low_stock.length === 0 ? <p className="text-sm text-fog-500">Nothing is running low.</p> : (
                <ul className="k-rows">
                  {d.low_stock.map((p) => (
                    <li key={p.id} className="flex items-baseline justify-between gap-3 py-2.5 text-sm">
                      <span className="min-w-0 text-fog-100">{p.name}</span>
                      <span className="k-num shrink-0 text-right"><span className="text-amberx">{formatQty(p.stock_milli, p.unit)} left</span>
                        {typeof p.low_stock_milli === 'number' && <span className="block text-xs text-fog-500">level {formatQty(p.low_stock_milli, p.unit)}</span>}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
            <div className="border-t border-white/[0.07] pt-6">
              <Section title="Best sellers" meta="last 7 days">
                {d.top_products.length === 0 ? <p className="text-sm text-fog-500">No sales yet.</p> : (
                  <ul className="k-rows">
                    {d.top_products.map((p, i) => {
                      const unit = (p as { unit?: string }).unit;
                      return (
                        <li key={p.product_id} className="flex items-baseline justify-between gap-3 py-2.5 text-sm">
                          <span className="min-w-0 text-fog-100"><span className="k-num mr-2.5 text-fog-600">{i + 1}</span>{p.name}</span>
                          <span className="k-num shrink-0 text-right"><span className="text-fog-100">{formatPaiseShort(p.revenue_paise)}</span>
                            <span className="block text-xs text-fog-500">{unit ? formatQty(p.qty_milli, unit) : `qty ${p.qty_milli / 1000}`} sold</span></span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Section>
            </div>
          </Card>
        </div>
      )}

      <Insights biz={id} />
      <AnalyticsPanel biz={id} />
    </div>
  );
}
