'use client';
import { useState } from 'react';
import { api, type BizCarrier, type BizCouriers, type BizSupport, type BizSupportCategory } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Badge, Card, EvidenceChips, TableWrap } from '@/components/ui';
import { LineSeries } from '@/components/charts';
import { BizKpi, DaysPicker, MissingSources, NotRecorded, SortableTable, SourceTables, type Column } from '@/components/business';
import { formatDate, formatInr, formatInrCompact, formatNum, formatPct } from '@/lib/format';
import { formatDelta, maybe } from '@/lib/business';

/** Pivot weekly per-carrier rows into one row per week for the line chart. */
function pivotWeekly(rows: BizCouriers['weekly']): { data: Record<string, string | number | null>[]; carriers: string[] } {
  const carriers = Array.from(new Set(rows.map((r) => r.carrier)));
  const byWeek = new Map<string, Record<string, string | number | null>>();
  for (const r of rows) {
    const w = byWeek.get(r.week_end) ?? { week_end: r.week_end };
    w[r.carrier] = r.late_rate_pct;
    byWeek.set(r.week_end, w);
  }
  return { data: Array.from(byWeek.values()).sort((a, b) => String(a.week_end).localeCompare(String(b.week_end))), carriers };
}

function Couriers({ d }: { d: BizCouriers }) {
  const miss = d.missing_sources;
  const nr = (k: string) => <NotRecorded compact sources={[k]} />;
  const cols: Column<BizCarrier>[] = [
    { key: 'carrier', label: 'Carrier', render: (c) => <span className="flex items-center gap-1.5 whitespace-nowrap font-medium">{c.carrier}{c.underperforming && <Badge tone="red">Underperforming</Badge>}</span> },
    { key: 'shipments', label: 'Shipments', numeric: true, render: (c) => formatNum(c.shipments) },
    { key: 'late_rate_pct', label: 'Late', numeric: true, render: (c) => `${formatPct(c.late_rate_pct)} (${formatNum(c.late)})` },
    { key: 'failed_rto_rate_pct', label: 'Failed/RTO', numeric: true, render: (c) => `${formatPct(c.failed_rto_rate_pct)} (${formatNum(c.failed_or_rto)})` },
    { key: 'avg_attempts', label: 'Avg attempts', numeric: true, render: (c) => (c.avg_attempts == null ? (miss.includes('shipment_attempts') ? nr('shipment_attempts') : '—') : formatNum(c.avg_attempts)) },
    { key: 'avg_cost', label: 'Avg cost', numeric: true, render: (c) => (c.avg_cost == null ? (miss.includes('shipment_costs') ? nr('shipment_costs') : '—') : formatInr(c.avg_cost)) },
    { key: 'late_delivery_tickets', label: 'Delivery tickets', numeric: true, render: (c) => formatNum(c.late_delivery_tickets) },
    { key: 'refunds_on_affected_orders', label: 'Refunds on affected', numeric: true, render: (c) => formatInrCompact(c.refunds_on_affected_orders) },
  ];
  const { data, carriers } = pivotWeekly(d.weekly);
  return (
    <div className="space-y-5">
      <MissingSources missing={miss} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <BizKpi id="late-rate" label="Overall late rate" value={maybe(d.overall_late_rate_pct, formatPct)} sub={`orders placed ${formatDate(d.start)} – ${formatDate(d.end)}`} />
        <BizKpi id="carriers" label="Carriers" value={formatNum(d.carriers.length)} />
        <BizKpi id="underperforming" label="Underperforming" value={formatNum(d.carriers.filter((c) => c.underperforming).length)} />
        <BizKpi id="shipments" label="Shipments" value={formatNum(d.carriers.reduce((a, c) => a + c.shipments, 0))} />
      </div>
      <Card title="Couriers" testId="biz-couriers">
        <SortableTable rows={d.carriers} columns={cols} rowKey={(c) => c.carrier} initialSort="late_rate_pct" caption="Courier performance" />
        <dl className="mt-3 space-y-1 text-xs text-slate-600">
          {Object.entries(d.definitions).map(([k, v]) => <div key={k}><dt className="inline font-semibold">{k.replace(/_/g, ' ')}: </dt><dd className="inline">{v}</dd></div>)}
        </dl>
        <EvidenceChips evidence={d.evidence} />
      </Card>
      {data.length > 0 && (
        <Card title="Weekly late rate by carrier (last 26 weeks)">
          <LineSeries label="Weekly late-delivery rate by carrier" data={data} xKey="week_end" yFormat={(v) => `${formatNum(v)}%`}
            series={carriers.map((c) => ({ key: c, name: c }))} />
        </Card>
      )}
      <SourceTables sources={d.sources} label="Courier source tables" />
    </div>
  );
}

function Support({ d }: { d: BizSupport }) {
  const t = d.totals;
  const catCols: Column<BizSupportCategory>[] = [
    { key: 'category', label: 'Category' },
    { key: 'tickets', label: 'Tickets', numeric: true, render: (c) => formatNum(c.tickets) },
    { key: 'previous', label: 'Previous', numeric: true, render: (c) => formatNum(c.previous) },
    { key: 'change', label: 'Change', numeric: true, render: (c) => `${c.change > 0 ? '+' : ''}${formatNum(c.change)}${c.change_pct != null ? ` (${formatDelta(c.change_pct)})` : ''}` },
  ];
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <BizKpi id="tickets" label="Tickets" value={formatNum(t.tickets)} delta={t.change_pct} invert sub={`${formatDate(d.start)} – ${formatDate(d.end)}`} />
        <BizKpi id="backlog" label="Open backlog" value={formatNum(t.open_backlog)} sub={`${formatNum(t.escalated)} escalated in window`} />
        <BizKpi id="first-response" label="Median first response" value={maybe(t.median_first_response_hours, (v) => `${formatNum(v)} h`)} missing={['ticket_response_times']} />
        <BizKpi id="resolution" label="Median resolution" value={maybe(t.median_resolution_hours, (v) => `${formatNum(v)} h`)} missing={['support_tickets.resolved_at']} />
        <BizKpi id="csat" label="CSAT" value={maybe(t.csat_avg, (v) => `${formatNum(v)} / 5`)} sub={`${formatNum(t.csat_responses)} responses`} missing={['ticket_csat']} />
        <BizKpi id="prev-tickets" label="Previous window" value={formatNum(t.previous_tickets)} />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Tickets by category" testId="biz-support">
          <SortableTable rows={d.by_category} columns={catCols} rowKey={(c) => c.category} initialSort="tickets" caption="Support tickets by category" />
        </Card>
        <Card title="Root causes">
          {d.root_causes.length ? (
            <ul className="space-y-1 text-sm">{d.root_causes.map((r) => <li key={r.root_cause} className="flex justify-between gap-3"><span className="min-w-0 break-words">{r.root_cause}</span><span className="tabular-nums text-slate-600">{formatNum(r.tickets)}</span></li>)}</ul>
          ) : <NotRecorded sources={['support_tickets.root_cause']} />}
        </Card>
        <Card title="Backlog by department">
          {d.backlog_by_department.length ? (
            <TableWrap>
              <thead><tr><th className="th">Department</th><th className="th text-right">Open</th><th className="th text-right">Escalated</th><th className="th text-right">Oldest (days)</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.backlog_by_department.map((r) => <tr key={r.department}><td className="td">{r.department}</td><td className="td text-right">{formatNum(r.open)}</td><td className="td text-right">{formatNum(r.escalated)}</td><td className="td text-right">{formatNum(r.oldest_days)}</td></tr>)}
              </tbody>
            </TableWrap>
          ) : <p className="text-sm text-slate-500">No open tickets.</p>}
        </Card>
        <Card title="Recent escalations">
          {d.escalations.length ? (
            <ul className="space-y-2 text-sm">
              {d.escalations.map((e) => (
                <li key={e.id}><span className="font-medium">{e.category}</span>{e.priority ? <> · <Badge tone={e.priority === 'high' || e.priority === 'urgent' ? 'red' : 'slate'}>{e.priority}</Badge></> : null}
                  <span className="block text-xs text-slate-500">{formatDate(e.opened_on)}{e.department ? ` · ${e.department}` : ''}</span>
                  {e.summary && <span className="block text-slate-600">{e.summary}</span>}</li>
              ))}
            </ul>
          ) : <p className="text-sm text-slate-500">No escalated tickets.</p>}
        </Card>
      </div>
      <EvidenceChips evidence={d.evidence} />
      <SourceTables sources={d.sources} label="Support source tables" />
    </div>
  );
}

export default function LogisticsPage() {
  const [days, setDays] = useState(90);
  const [supDays, setSupDays] = useState(60);
  const couriers = useAsync(() => api.business.couriers(days), [days]);
  const support = useAsync(() => api.business.support(supDays), [supDays]);
  return (
    <div className="space-y-8">
      <section aria-labelledby="h-couriers">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 id="h-couriers" className="text-base font-semibold">Couriers</h2>
          <DaysPicker value={days} onChange={setDays} options={[30, 60, 90, 180]} />
        </div>
        <Async state={couriers}>{(d) => <Couriers d={d} />}</Async>
      </section>
      <section aria-labelledby="h-support">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 id="h-support" className="text-base font-semibold">Customer support</h2>
          <DaysPicker value={supDays} onChange={setSupDays} options={[14, 30, 60, 90]} />
        </div>
        <Async state={support}>{(d) => <Support d={d} />}</Async>
      </section>
    </div>
  );
}
