'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Compass, X } from 'lucide-react';
import { api, type Overview, type Risk } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Badge, Card, EvidenceChips, PageHeader, SeverityBadge } from '@/components/ui';
import { LineSeries } from '@/components/charts';
import { formatDate, formatInrCompact, formatNum, formatPct, formatRate, titleCase, formatInr } from '@/lib/format';

const DEMO_PROMPT = 'Can we accept a wholesale order of 200 units of the Indigo Slub Linen Shirt for delivery within 10 days?';

function Kpi({ label, value, delta, id }: { label: string; value: string; delta?: number | null; id: string }) {
  return (
    <div className="card p-4" data-testid={`kpi-${id}`}>
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight">{value}</p>
      {delta != null && Number.isFinite(delta) ? (
        <p className={`mt-1 inline-flex items-center gap-1 text-xs font-medium ${delta >= 0 ? 'text-emerald-700' : 'text-red-700'}`}>
          {delta >= 0 ? <ArrowUpRight className="h-3.5 w-3.5" aria-hidden /> : <ArrowDownRight className="h-3.5 w-3.5" aria-hidden />}
          {formatNum(Math.abs(delta))}% vs prior 30d
        </p>
      ) : <p className="mt-1 text-xs text-slate-400">last 30 days</p>}
    </div>
  );
}

function pctDelta(cur: number, prev: number | undefined): number | null {
  return prev ? ((cur - prev) / Math.abs(prev)) * 100 : null;
}

function RiskList({ items }: { items: Risk[] }) {
  if (!items.length) return <p className="text-sm text-slate-500">No risks flagged.</p>;
  return (
    <ul className="space-y-3">
      {items.map((r) => (
        <li key={r.id} className="text-sm">
          <div className="flex items-center gap-2"><SeverityBadge severity={r.severity} /><span className="font-medium">{r.title}</span></div>
          <p className="mt-0.5 text-slate-600">{r.detail}</p>
          <EvidenceChips evidence={r.evidence} />
        </li>
      ))}
    </ul>
  );
}

function GuidedDemo() {
  const [hidden, setHidden] = useState(true);
  useEffect(() => {
    try { setHidden(localStorage.getItem('ss_guide_dismissed') === '1'); } catch { setHidden(false); }
  }, []);
  if (hidden) return null;
  const dismiss = () => { setHidden(true); try { localStorage.setItem('ss_guide_dismissed', '1'); } catch { /* ignore */ } };
  const steps = [
    { n: 1, title: 'Ask the Decision Room', text: 'Review a 200-unit wholesale order against stock, suppliers and past decisions.', href: `/decisions?prompt=${encodeURIComponent(DEMO_PROMPT)}`, cta: 'Open Decision Room' },
    { n: 2, title: 'Inspect a supplier', text: 'See why Kaveri Weaves is flagged and what the organisation remembers about them.', href: '/operations?tab=suppliers&focus=Kaveri', cta: 'Open Suppliers' },
    { n: 3, title: 'Check the track record', text: 'Every forecast is logged before the outcome is known, then scored against baselines.', href: '/predictions', cta: 'Open Predictive Accountability' },
  ];
  return (
    <section className="card border-indigo-200 bg-indigo-50/50 p-4" aria-label="Guided demo" data-testid="guided-demo">
      <div className="flex items-start justify-between gap-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-indigo-900"><Compass className="h-4 w-4" aria-hidden /> Guided demo</h2>
        <button onClick={dismiss} aria-label="Dismiss guided demo" className="rounded p-1 text-indigo-700 hover:bg-indigo-100"><X className="h-4 w-4" /></button>
      </div>
      <ol className="mt-3 grid gap-3 md:grid-cols-3">
        {steps.map((s) => (
          <li key={s.n} className="rounded-md border border-indigo-100 bg-white p-3 text-sm">
            <p className="font-medium">{s.n}. {s.title}</p>
            <p className="mt-1 text-slate-600">{s.text}</p>
            <Link href={s.href} className="mt-2 inline-block font-medium text-indigo-700 hover:underline">{s.cta} →</Link>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Body({ d }: { d: Overview }) {
  const k = d.kpis;
  return (
    <div className="space-y-5">
      <GuidedDemo />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Kpi id="revenue" label="Revenue" value={formatInrCompact(k.revenue_30d)} delta={pctDelta(k.revenue_30d, k.revenue_prev_30d)} />
        <Kpi id="orders" label="Orders" value={formatNum(k.orders_30d)} delta={pctDelta(k.orders_30d, k.orders_prev_30d)} />
        <Kpi id="aov" label="Avg order value" value={formatInr(k.aov_30d)} delta={pctDelta(k.aov_30d, k.aov_prev_30d)} />
        <Kpi id="margin" label="Gross margin" value={formatPct(k.gross_margin_pct_30d)} />
        <Kpi id="returns" label="Return rate" value={formatRate(k.return_rate_30d)} />
        <Kpi id="late" label="Late deliveries" value={formatRate(k.late_delivery_rate_30d)} />
        <Kpi id="stockouts" label="Stock-out SKUs" value={formatNum(k.stockout_skus)} />
        <Kpi id="pos" label="Delayed open POs" value={formatNum(k.open_pos_delayed)} />
      </div>

      <Card title="Revenue and orders, last 90 days">
        {d.revenue_series.length ? (
          <LineSeries
            label="Daily revenue and orders for the last 90 days" data={d.revenue_series} xKey="date" yFormat={formatInrCompact}
            series={[{ key: 'revenue', name: 'Revenue' }, { key: 'orders', name: 'Orders', yAxisId: 'right', color: '#94a3b8' }]}
          />
        ) : <p className="text-sm text-slate-500">No sales data in range.</p>}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Major risks" testId="risks"><RiskList items={d.risks} /></Card>
        <Card title="Supplier risks" testId="supplier-risks"><RiskList items={d.supplier_risks} /></Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Forecast alerts" testId="forecast-alerts">
          {d.forecast_alerts.length ? (
            <ul className="space-y-3">
              {d.forecast_alerts.map((f) => (
                <li key={f.prediction_id} className="text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="indigo">{titleCase(f.domain)}</Badge>
                    <Link href={`/predictions/${f.prediction_id}`} className="font-medium text-indigo-700 hover:underline">{f.entity.name}</Link>
                  </div>
                  <p className="mt-0.5 text-slate-600">{f.summary}</p>
                  <p className="text-xs text-slate-400">{formatDate(f.target_start)} – {formatDate(f.target_end)}</p>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-slate-500">No live forecast alerts.</p>}
        </Card>
        <Card title="Recent decisions" testId="recent-decisions" actions={<Link href="/memory" className="text-xs font-medium text-indigo-700 hover:underline">All memory →</Link>}>
          {d.recent_decisions.length ? (
            <ul className="space-y-3">
              {d.recent_decisions.map((r) => (
                <li key={r.id} className="text-sm">
                  <p className="font-medium">{r.title}</p>
                  <p className="text-xs text-slate-500">{formatDate(r.decided_at)} · {r.department} · {r.owner.name}{r.outcome_status ? ` · ${titleCase(r.outcome_status)}` : ''}</p>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-slate-500">No recent decisions.</p>}
        </Card>
      </div>

      <Card title="SecondSeat observations" testId="observations">
        {d.observations.length ? (
          <ul className="space-y-4">
            {d.observations.map((o, i) => (
              <li key={i} className="text-sm"><p>{o.text}</p><EvidenceChips evidence={o.evidence} /></li>
            ))}
          </ul>
        ) : <p className="text-sm text-slate-500">No observations yet.</p>}
      </Card>
    </div>
  );
}

function AttentionStrip() {
  const alerts = useAsync(() => api.alerts({ status: 'active', min_severity: 'medium' }), []);
  const follow = useAsync(() => api.followUps(), []);
  if (!alerts.data && !follow.data) return null;
  const items = alerts.data?.items ?? [];
  const high = items.filter((a) => a.severity === 'high');
  const unacked = items.filter((a) => a.status === 'open').length;
  return (
    <section aria-label="Needs attention" className="mb-5 grid gap-3 sm:grid-cols-3" data-testid="attention">
      <Link href="/alerts" className="card block p-4 hover:bg-slate-50">
        <p className="text-xs font-medium uppercase text-slate-500">Early warnings</p>
        <p className="mt-1 text-2xl font-semibold">{items.length}</p>
        <p className="text-xs text-slate-500">{high.length} high · {unacked} not yet acknowledged</p>
      </Link>
      <div className="card p-4 sm:col-span-1">
        <p className="text-xs font-medium uppercase text-slate-500">Most severe</p>
        <ul className="mt-1 space-y-1 text-sm">{high.slice(0, 3).map((a) => <li key={a.id} className="line-clamp-1">{a.title}</li>)}
          {high.length === 0 && <li className="text-slate-500">No high-severity alerts.</li>}</ul>
      </div>
      <Link href="/decisions" className="card block p-4 hover:bg-slate-50">
        <p className="text-xs font-medium uppercase text-slate-500">Decision follow-ups due</p>
        <p className="mt-1 text-2xl font-semibold">{follow.data?.items.length ?? '—'}</p>
        <p className="text-xs text-slate-500">Accepted decisions whose outcome has not been recorded</p>
      </Link>
    </section>
  );
}

export default function OverviewPage() {
  const state = useAsync(() => api.overview(), []);
  return (
    <>
      <PageHeader title="Executive overview" subtitle={state.data ? `As of ${formatDate(state.data.as_of)}` : undefined} />
      <AttentionStrip />
      <Async state={state}>{(d) => <Body d={d} />}</Async>
    </>
  );
}
