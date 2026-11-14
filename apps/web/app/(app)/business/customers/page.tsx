'use client';
import { api, type BizCustomers } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Card, EvidenceChips } from '@/components/ui';
import { LineSeries } from '@/components/charts';
import { BizKpi, SortableTable, SourceTables, type Column } from '@/components/business';
import { formatDate, formatInrCompact, formatNum, formatPct, titleCase } from '@/lib/format';
import { formatDelta } from '@/lib/business';

type AtRisk = BizCustomers['high_value_at_risk'][number];
type SegRow = BizCustomers['inactivity_by_segment'][number];
const SEGMENTS = ['new', 'repeat', 'high_value', 'discount_sensitive', 'inactive', 'churn_risk', 'high_returns'];
const monthLabel = (m: string) => {
  const d = new Date(`${m}-01T00:00:00`);
  return Number.isNaN(d.getTime()) ? m : d.toLocaleDateString('en-IN', { month: 'short', year: '2-digit' });
};

function Body({ d }: { d: BizCustomers }) {
  const atRiskCols: Column<AtRisk>[] = [
    { key: 'code', label: 'Customer', render: (c) => <span className="font-mono text-xs">{c.code}</span> },
    { key: 'segment', label: 'Segment', render: (c) => <span className="whitespace-nowrap">{titleCase(c.segment)}{c.loyalty_tier ? ` · ${c.loyalty_tier}` : ''}</span> },
    { key: 'orders', label: 'Orders', numeric: true, render: (c) => formatNum(c.orders) },
    { key: 'net_sales', label: 'Lifetime net sales', numeric: true, render: (c) => formatInrCompact(c.net_sales) },
    { key: 'days_since_last_order', label: 'Days since order', numeric: true, render: (c) => `${formatNum(c.days_since_last_order)} (${formatDate(c.last_order)})` },
    { key: 'reasons', label: 'Why at risk', sortable: false, render: (c) => <span className="block min-w-[14rem] text-xs">{c.reasons.join('; ')}</span> },
  ];
  const segCols: Column<SegRow>[] = [
    { key: 'segment', label: 'Segment', render: (s) => titleCase(s.segment) },
    { key: 'customers', label: 'Customers', numeric: true, render: (s) => formatNum(s.customers) },
    { key: 'inactive_pct_now', label: 'Inactive now', numeric: true, render: (s) => formatPct(s.inactive_pct_now) },
    { key: 'inactive_pct_30d_ago', label: '30 days ago', numeric: true, render: (s) => formatPct(s.inactive_pct_30d_ago) },
    { key: 'change_pts', label: 'Change', numeric: true, render: (s) => formatDelta(s.change_pts, 'pts') ?? '—' },
  ];
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <BizKpi id="customers" label="Customers" value={formatNum(d.customers)} sub={`${formatNum(d.customers_with_orders)} have ordered`} />
        {SEGMENTS.map((k) => (
          <BizKpi key={k} id={`seg-${k}`} label={titleCase(k)} value={d.segments[k] == null ? null : formatNum(d.segments[k])} />
        ))}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Monthly repeat-purchase rate" testId="biz-repeat">
          {d.monthly_repeat_rate.length ? (
            <LineSeries label="Monthly repeat-purchase rate and ordering customers" data={d.monthly_repeat_rate} xKey="month" xFormat={monthLabel}
              yFormat={(v) => `${formatNum(v)}%`}
              series={[{ key: 'repeat_purchase_rate_pct', name: 'Repeat-purchase rate %' }, { key: 'ordering_customers', name: 'Ordering customers', yAxisId: 'right', color: '#94a3b8' }]} />
          ) : <p className="text-sm text-slate-500">No orders in the last 12 months.</p>}
        </Card>
        <Card title="Inactivity by segment (no order in 90 days)">
          <SortableTable rows={d.inactivity_by_segment} columns={segCols} rowKey={(s) => s.segment} initialSort="change_pts" caption="Inactivity by segment" />
        </Card>
      </div>
      <Card title="High-value customers at risk" testId="biz-at-risk">
        <p className="mb-2 text-xs text-slate-500">Customers are identified by code only. Churn risk is a documented rule on recorded behaviour, not a predictive model.</p>
        <SortableTable rows={d.high_value_at_risk} columns={atRiskCols} rowKey={(c) => c.code} initialSort="net_sales" caption="High-value customers at risk" />
        <EvidenceChips evidence={d.evidence} />
      </Card>
      <Card title="Segment rules">
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {Object.entries(d.rules).map(([k, v]) => <div key={k}><dt className="text-xs font-semibold text-slate-600">{titleCase(k)}</dt><dd className="text-slate-700">{v}</dd></div>)}
        </dl>
      </Card>
      <SourceTables sources={d.sources} />
    </div>
  );
}

export default function CustomersPage() {
  const state = useAsync(() => api.business.customers(), []);
  return (
    <>
      <h2 className="mb-4 text-base font-semibold">Customers{state.data ? <span className="ml-2 text-xs font-normal text-slate-500">as of {formatDate(state.data.as_of)}</span> : null}</h2>
      <Async state={state}>{(d) => <Body d={d} />}</Async>
    </>
  );
}
