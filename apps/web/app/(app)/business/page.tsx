'use client';
import { useState } from 'react';
import { api, type BizFin, type BizOverview } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Card, EvidenceChips } from '@/components/ui';
import { ComboSeries } from '@/components/charts';
import { BizKpi, DaysPicker, MissingSources, SourceTables } from '@/components/business';
import { formatDate, formatInr, formatInrCompact, formatNum, formatPct, shortDate } from '@/lib/format';
import { changePct, maybe } from '@/lib/business';

type K = keyof BizFin;

function Body({ d }: { d: BizOverview }) {
  const c = d.current;
  const p = d.previous;
  // Prefer the API's change_pct; fall back to computing from the prior window (both from records).
  const delta = (k: K) => {
    const fromApi = d.change_pct[k];
    return fromApi != null ? fromApi : changePct(c[k] as number | null, p[k] as number | null);
  };
  const pts = (k: K) => {
    const a = c[k] as number | null; const b = p[k] as number | null;
    return a == null || b == null ? null : a - b;
  };
  const src = d.sources;
  const inr = (v: number | null) => maybe(v, formatInrCompact);
  const pct = (v: number | null) => maybe(v, formatPct);
  const weekly = d.weekly.map((w) => ({ ...w }));
  const hasMarketing = weekly.some((w) => w.marketing_spend != null);

  return (
    <div className="space-y-5">
      <MissingSources missing={d.missing_sources} notes={d.notes} />
      <p className="text-xs text-slate-500" data-testid="biz-window">
        {formatDate(c.start)} – {formatDate(c.end)} compared with {formatDate(p.start)} – {formatDate(p.end)}. Refunds from {c.refund_source === 'payments' ? 'ss.payments' : 'refunded returns (ss.returns)'}.
      </p>

      <section aria-label="Revenue" className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-5">
        <BizKpi id="gross-revenue" label="Gross revenue" value={inr(c.gross_revenue)} delta={delta('gross_revenue')} missing={src.revenue} />
        <BizKpi id="net-sales" label="Net sales" value={inr(c.net_sales)} delta={delta('net_sales')} sub={`after ${formatInrCompact(c.discounts)} discounts`} missing={src.revenue} />
        <BizKpi id="refunds" label="Refunds" value={inr(c.refunds)} delta={delta('refunds')} invert missing={src.refunds} />
        <BizKpi id="net-revenue" label="Net revenue" value={inr(c.net_revenue)} delta={delta('net_revenue')} missing={src.revenue} />
        <BizKpi id="cogs" label="COGS" value={inr(c.cogs)} delta={delta('cogs')} invert missing={src.cogs} />
        <BizKpi id="gross-profit" label="Gross profit" value={inr(c.gross_profit)} delta={delta('gross_profit')} missing={src.cogs} />
        <BizKpi id="gross-margin" label="Gross margin (on net revenue)" value={pct(c.gross_margin_pct)} delta={pts('gross_margin_pct')} deltaUnit="pts" missing={src.cogs} />
        <BizKpi id="marketing" label="Marketing spend" value={inr(c.marketing_spend)} delta={delta('marketing_spend')} invert missing={src.marketing} />
        <BizKpi id="contribution" label="Contribution margin" value={inr(c.contribution_margin)} delta={delta('contribution_margin')}
          sub={c.contribution_margin_pct != null ? `${formatPct(c.contribution_margin_pct)} of net revenue` : undefined}
          missing={d.missing_sources.filter((m) => ['campaign_daily', 'shipment_costs', 'payments'].includes(m))} />
        <BizKpi id="opex" label="Operating expenses" value={inr(c.operating_expenses)} delta={delta('operating_expenses')} invert missing={src.operating_expenses} />
        <BizKpi id="operating-profit" label="Operating profit" value={inr(c.operating_profit)} delta={delta('operating_profit')}
          missing={d.missing_sources.filter((m) => ['campaign_daily', 'shipment_costs', 'payments', 'expenses'].includes(m))} />
      </section>

      <section aria-label="Unit economics" className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-5">
        <BizKpi id="orders" label="Orders" value={formatNum(c.orders)} delta={delta('orders')} sub={`${formatNum(c.cancelled_orders)} cancelled`} />
        <BizKpi id="aov" label="Avg order value" value={maybe(c.aov, formatInr)} delta={delta('aov')} missing={src.revenue} />
        <BizKpi id="refund-rate" label="Refund rate" value={pct(c.refund_rate_pct)} delta={pts('refund_rate_pct')} deltaUnit="pts" invert missing={src.refunds} />
        <BizKpi id="cac" label="CAC" value={maybe(c.cac, formatInr)} delta={delta('cac')} invert sub={`${formatNum(c.new_customers)} new customers`} missing={src.marketing} />
        <BizKpi id="repeat-share" label="Repeat-customer share" value={pct(c.repeat_customer_share_pct)} delta={pts('repeat_customer_share_pct')} deltaUnit="pts" missing={src.customers} />
      </section>

      <Card title="Weekly net revenue, gross margin and marketing spend" testId="biz-weekly">
        {weekly.length ? (
          <>
            <ComboSeries
              label="Weekly net revenue and marketing spend in rupees, with gross margin percentage" data={weekly} xKey="week_end"
              leftFormat={formatInrCompact} rightFormat={(v) => `${formatNum(v)}%`}
              bars={[{ key: 'net_revenue', name: 'Net revenue' }, ...(hasMarketing ? [{ key: 'marketing_spend', name: 'Marketing spend', color: '#d97706' }] : [])]}
              lines={[{ key: 'gross_margin_pct', name: 'Gross margin %', color: '#059669', yAxisId: 'right' }]}
            />
            {!hasMarketing && <p className="mt-2 text-xs text-slate-500">Marketing spend: not recorded for this organisation (source: ss.campaign_daily).</p>}
            <details className="mt-3 text-xs text-slate-600">
              <summary className="cursor-pointer font-medium">Weekly figures (table)</summary>
              <div className="mt-2 overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-100">
                  <thead><tr><th className="th">Week ending</th><th className="th text-right">Net revenue</th><th className="th text-right">Gross margin</th><th className="th text-right">Marketing</th><th className="th text-right">Orders</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {weekly.map((w) => (
                      <tr key={w.week_end}>
                        <td className="td whitespace-nowrap">{shortDate(w.week_end)}</td>
                        <td className="td text-right tabular-nums">{formatInrCompact(w.net_revenue)}</td>
                        <td className="td text-right tabular-nums">{formatPct(w.gross_margin_pct)}</td>
                        <td className="td text-right tabular-nums">{w.marketing_spend == null ? 'Not recorded' : formatInrCompact(w.marketing_spend)}</td>
                        <td className="td text-right tabular-nums">{formatNum(w.orders)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        ) : <p className="text-sm text-slate-500">No weekly finance rows in range.</p>}
      </Card>

      <Card title="Definitions">
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {Object.entries(d.definitions).map(([k, v]) => (
            <div key={k} className="min-w-0"><dt className="text-xs font-semibold text-slate-600">{k.replace(/_pct$/, ' %').replace(/_/g, ' ')}</dt><dd className="text-slate-700">{v}</dd></div>
          ))}
        </dl>
        <EvidenceChips evidence={d.evidence} />
      </Card>
      <SourceTables sources={d.sources} />
    </div>
  );
}

export default function BusinessOverviewPage() {
  const [days, setDays] = useState(30);
  const state = useAsync(() => api.business.overview(days), [days]);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold">Financial overview{state.data ? <span className="ml-2 text-xs font-normal text-slate-500">as of {formatDate(state.data.as_of)}</span> : null}</h2>
        <DaysPicker value={days} onChange={setDays} options={[7, 14, 30, 60, 90]} />
      </div>
      <Async state={state}>{(d) => <Body d={d} />}</Async>
    </>
  );
}
