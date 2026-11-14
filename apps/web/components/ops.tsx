'use client';
import { useEffect, useRef, useState } from 'react';
import { api, type InventoryRow, type PO, type ProductPerf, type SupplierRow } from '@/lib/api';
import { useAsync, useDebounced } from '@/lib/hooks';
import {
  Async, Badge, Card, Drawer, EvidenceChips, Empty, KeyValues, Select, SeverityBadge, TableWrap,
} from './ui';
import { Bars, LineSeries } from './charts';
import { formatDate, formatInr, formatInrCompact, formatNum, formatPct, formatRate, shortDate, titleCase } from '@/lib/format';
import { MemoryList } from './MemoryList';

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="card p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-0.5 text-lg font-semibold">{value}</p>
    </div>
  );
}

export function PoTable({ rows }: { rows: PO[] }) {
  if (!rows.length) return <p className="text-sm text-slate-500">No purchase orders.</p>;
  const cols = Object.keys(rows[0]);
  return (
    <TableWrap>
      <thead><tr>{cols.map((c) => <th key={c} className="th">{c.replace(/_/g, ' ')}</th>)}</tr></thead>
      <tbody className="divide-y divide-slate-100">
        {rows.map((r, i) => (
          <tr key={i}>{cols.map((c) => <td key={c} className="td whitespace-nowrap">{r[c] == null ? '—' : String(r[c])}</td>)}</tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

function ProductTable({ rows }: { rows: ProductPerf[] }) {
  if (!rows.length) return <Empty />;
  return (
    <TableWrap>
      <thead><tr><th className="th">Product</th><th className="th">Units</th><th className="th">Revenue</th><th className="th">Margin</th><th className="th">Returns</th></tr></thead>
      <tbody className="divide-y divide-slate-100">
        {rows.map((p) => (
          <tr key={p.product_id}>
            <td className="td"><span className="font-medium">{p.name}</span><span className="block text-xs text-slate-400">{p.sku} · {p.category}</span></td>
            <td className="td">{formatNum(p.units)}</td><td className="td">{formatInrCompact(p.revenue)}</td>
            <td className="td">{formatPct(p.margin_pct)}</td><td className="td">{formatRate(p.return_rate)}</td>
          </tr>
        ))}
      </tbody>
    </TableWrap>
  );
}

export function SalesTab({ days }: { days: number }) {
  const state = useAsync(() => api.sales(days), [days]);
  return (
    <Async state={state}>
      {(d) => (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Net sales" value={formatInrCompact(d.totals.revenue)} />
            <Stat label="Returns-adjusted" value={formatInrCompact(d.totals.returns_adjusted_revenue)} />
            <Stat label="Orders" value={formatNum(d.totals.orders)} />
            <Stat label="Avg order value" value={formatInr(d.totals.aov)} />
            <Stat label="Gross margin / growth" value={`${formatPct(d.totals.gross_margin_pct)} / ${formatPct(d.totals.growth_pct)}`} />
          </div>
          <Card title="Revenue and orders">
            {d.series.length ? (
              <LineSeries label={`Revenue and orders, last ${days} days`} data={d.series} xKey="date" yFormat={formatInrCompact}
                series={[{ key: 'revenue', name: 'Net sales' }, { key: 'orders', name: 'Orders', yAxisId: 'right', color: '#94a3b8' }]} />
            ) : <Empty />}
          </Card>
          <Card title="By category">
            {d.by_category.length ? (
              <TableWrap>
                <thead><tr><th className="th">Category</th><th className="th">Revenue</th><th className="th">Units</th><th className="th">Margin</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {d.by_category.map((c) => (
                    <tr key={c.category}><td className="td font-medium">{c.category}</td><td className="td">{formatInrCompact(c.revenue)}</td><td className="td">{formatNum(c.units)}</td><td className="td">{formatPct(c.margin_pct)}</td></tr>
                  ))}
                </tbody>
              </TableWrap>
            ) : <Empty />}
          </Card>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card title="Top products"><ProductTable rows={d.top_products} /></Card>
            <Card title="Bottom products"><ProductTable rows={d.bottom_products} /></Card>
          </div>
          <Card title="Promotions">
            {d.promotions.length ? (
              <TableWrap>
                <thead><tr><th className="th">Promotion</th><th className="th">Dates</th><th className="th">Discount</th><th className="th">Revenue</th><th className="th">Uplift</th><th className="th">Margin</th><th className="th">Outcome</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {d.promotions.map((p) => (
                    <tr key={p.promotion_id}>
                      <td className="td"><span className="font-medium">{p.name}</span><span className="block text-xs text-slate-400">{p.code}</span></td>
                      <td className="td whitespace-nowrap">{formatDate(p.starts_on)} – {formatDate(p.ends_on)}</td>
                      <td className="td">{formatPct(p.discount_pct)}</td><td className="td">{formatInrCompact(p.revenue)}</td>
                      <td className={`td font-medium ${p.uplift_pct >= 0 ? 'text-emerald-700' : 'text-red-700'}`}>{formatPct(p.uplift_pct)}</td>
                      <td className="td">{formatPct(p.margin_pct)}</td><td className="td min-w-48">{p.outcome_summary}</td>
                    </tr>
                  ))}
                </tbody>
              </TableWrap>
            ) : <Empty>No promotions in this window.</Empty>}
          </Card>
        </div>
      )}
    </Async>
  );
}

const statusTone = { stockout: 'red', at_risk: 'amber', healthy: 'emerald', excess: 'indigo' } as const;

/** Evidence-backed explanation of past stockouts for one product (GET /api/insights/root-cause/:id). */
function RootCauseCard({ productId }: { productId: number }) {
  const state = useAsync(() => api.rootCause(productId), [productId]);
  return (
    <Card title="Why did it run out? (root-cause analysis)">
      <Async state={state}>
        {(rc) => rc.episodes.length === 0 ? (
          <p className="text-sm text-slate-500">No stockout episodes in the recorded period.</p>
        ) : (
          <div className="space-y-4" data-testid="root-cause">
            <p className="text-sm text-slate-600">
              Out of stock on {formatNum(rc.stockout_days_total)} days across {rc.stockout_episodes_total} episode(s). Showing the longest.
            </p>
            {rc.episodes.map((e) => (
              <div key={e.start} className="rounded-lg border border-slate-200 p-3">
                <p className="text-sm font-semibold">{formatDate(e.start)} – {formatDate(e.end)} · {e.days} days</p>
                <ol className="mt-2 space-y-2">
                  {e.causes.map((c, i) => (
                    <li key={i} className="text-sm">
                      <span className="font-medium">{i + 1}. {c.title}.</span> <span className="text-slate-600">{c.detail}</span>
                      <EvidenceChips evidence={c.evidence} />
                    </li>
                  ))}
                </ol>
                {e.consequences.length > 0 && (
                  <div className="mt-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Consequences</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-600">
                      {e.consequences.map((c, i) => <li key={i}>{c.detail}</li>)}
                    </ul>
                  </div>
                )}
                {e.memory.length > 0 && (
                  <div className="mt-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Recorded at the time</p>
                    <ul className="mt-1 space-y-1 text-sm text-slate-600">
                      {e.memory.slice(0, 4).map((m) => <li key={m.id}>{formatDate(m.occurred_at)} · {m.title}</li>)}
                    </ul>
                  </div>
                )}
              </div>
            ))}
            <p className="text-xs text-slate-400">{rc.method}</p>
          </div>
        )}
      </Async>
    </Card>
  );
}

function InventoryDrawer({ row, onClose }: { row: InventoryRow | null; onClose: () => void }) {
  const state = useAsync(() => api.inventoryDetail(row!.product_id), [row?.product_id], !!row);
  return (
    <Drawer open={!!row} onClose={onClose} title={row ? `${row.name} (${row.sku})` : ''} wide>
      <Async state={state}>
        {(d) => (
          <>
            <Card title="Stock history">
              {d.history.length ? <LineSeries label="Stock history" data={d.history} xKey="date" height={220}
                series={[{ key: 'on_hand', name: 'On hand' }, { key: 'available', name: 'Available', color: '#059669' }, { key: 'inbound', name: 'Inbound', color: '#d97706' }]} /> : <Empty />}
            </Card>
            <Card title="Daily demand">
              {d.demand.length ? <Bars label="Daily demand" data={d.demand} xKey="date" xFormat={shortDate} height={200} series={[{ key: 'units', name: 'Units' }]} /> : <Empty />}
            </Card>
            <Card title="Open purchase orders"><PoTable rows={d.open_pos} /></Card>
            <RootCauseCard productId={Number(row!.product_id)} />
            <Card title="Product"><KeyValues data={d.product} /><EvidenceChips evidence={d.evidence} /></Card>
          </>
        )}
      </Async>
    </Drawer>
  );
}

export function InventoryTab() {
  const [q, setQ] = useState('');
  const [category, setCategory] = useState('');
  const [status, setStatus] = useState('');
  const dq = useDebounced(q);
  const state = useAsync(() => api.inventory({ q: dq, category, status }), [dq, category, status]);
  const [sel, setSel] = useState<InventoryRow | null>(null);
  const cats = useRef(new Set<string>());
  state.data?.items.forEach((i) => cats.current.add(i.category));

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label htmlFor="inv-q" className="label">Search products</label>
          <input id="inv-q" type="search" className="input" placeholder="Name or SKU" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select label="Category" value={category} onChange={setCategory} options={[{ value: '', label: 'All categories' }, ...[...cats.current].sort().map((c) => ({ value: c, label: c }))]} />
        <Select label="Status" value={status} onChange={setStatus} options={[{ value: '', label: 'All statuses' }, ...(['stockout', 'at_risk', 'healthy', 'excess'] as const).map((s) => ({ value: s, label: titleCase(s) }))]} />
      </div>
      <Async state={state}>
        {(d) => (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              <Stat label="SKUs" value={formatNum(d.summary.skus)} /><Stat label="Stock-outs" value={formatNum(d.summary.stockout_skus)} />
              <Stat label="Below reorder" value={formatNum(d.summary.below_reorder)} /><Stat label="Excess" value={formatNum(d.summary.excess_skus)} />
              <Stat label="Capital tied up" value={formatInrCompact(d.summary.capital_tied_inr)} />
            </div>
            <Card>
              {d.items.length ? (
                <TableWrap>
                  <thead><tr><th className="th">Product</th><th className="th">Status</th><th className="th">On hand</th><th className="th">Available</th><th className="th">Inbound</th><th className="th">Demand/day</th><th className="th">Cover (days)</th><th className="th">Reorder pt</th><th className="th">Next receipt</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {d.items.map((r) => (
                      <tr key={r.product_id} className="hover:bg-slate-50" data-testid="inventory-row">
                        <td className="td">
                          <button className="text-left font-medium text-indigo-700 hover:underline" onClick={() => setSel(r)}>{r.name}</button>
                          <span className="block text-xs text-slate-400">{r.sku} · {r.category}</span>
                        </td>
                        <td className="td"><Badge tone={statusTone[r.status]}>{titleCase(r.status)}</Badge></td>
                        <td className="td">{formatNum(r.on_hand)}</td><td className="td">{formatNum(r.available)}</td><td className="td">{formatNum(r.inbound)}</td>
                        <td className="td">{formatNum(r.avg_daily_demand_28d)}</td><td className="td">{r.days_of_cover == null ? '—' : formatNum(r.days_of_cover)}</td>
                        <td className="td">{formatNum(r.reorder_point)}</td>
                        <td className="td whitespace-nowrap">{r.next_receipt ? `${r.next_receipt.po_no} · ${formatDate(r.next_receipt.promised_on)}` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </TableWrap>
              ) : <Empty>No products match these filters.</Empty>}
            </Card>
          </>
        )}
      </Async>
      <InventoryDrawer row={sel} onClose={() => setSel(null)} />
    </div>
  );
}

const trendTone = { improving: 'emerald', stable: 'slate', deteriorating: 'red' } as const;

function SupplierDrawer({ s, onClose }: { s: SupplierRow | null; onClose: () => void }) {
  const state = useAsync(() => api.supplierDetail(s!.supplier_id), [s?.supplier_id], !!s);
  return (
    <Drawer open={!!s} onClose={onClose} title={s?.name ?? ''} wide>
      <Async state={state}>
        {(d) => (
          <>
            <Card title="On-time delivery by month">
              {d.monthly.length ? <Bars label="Monthly on-time rate" data={d.monthly.map((m) => ({ ...m, on_time_pct: m.on_time_rate <= 1 ? m.on_time_rate * 100 : m.on_time_rate }))} xKey="month" height={220} yFormat={(v) => `${v}%`} series={[{ key: 'on_time_pct', name: 'On-time %' }]} /> : <Empty />}
            </Card>
            <Card title="Purchase orders"><PoTable rows={d.purchase_orders} /></Card>
            <Card title="Related organisational memory">{d.memory.length ? <MemoryList items={d.memory} /> : <p className="text-sm text-slate-500">No related memory.</p>}</Card>
            <Card title="Supplier"><KeyValues data={d.supplier} /><EvidenceChips evidence={d.evidence} /></Card>
          </>
        )}
      </Async>
    </Drawer>
  );
}

export function SuppliersTab({ focus }: { focus?: string }) {
  const state = useAsync(() => api.suppliers(), []);
  const [sel, setSel] = useState<SupplierRow | null>(null);
  const focused = useRef(false);
  useEffect(() => {
    if (focus && state.data && !focused.current) {
      const m = state.data.items.find((s) => s.name.toLowerCase().includes(focus.toLowerCase()));
      if (m) { focused.current = true; setSel(m); }
    }
  }, [focus, state.data]);
  return (
    <>
      <Async state={state} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <Card>
            <TableWrap>
              <thead><tr><th className="th">Supplier</th><th className="th">On-time (90d)</th><th className="th">Avg delay</th><th className="th">Lead days</th><th className="th">Trend</th><th className="th">Open / late POs</th><th className="th">SKUs</th><th className="th">Revenue dependency</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.items.map((s) => (
                  <tr key={s.supplier_id} className="hover:bg-slate-50" data-testid="supplier-row">
                    <td className="td"><button className="text-left font-medium text-indigo-700 hover:underline" onClick={() => setSel(s)}>{s.name}</button><span className="block text-xs text-slate-400">{s.city} · {s.speciality}</span></td>
                    <td className="td">{formatRate(s.on_time_rate_90d)}</td><td className="td">{formatNum(s.avg_delay_days_90d)} d</td>
                    <td className="td">{formatNum(s.avg_lead_days_90d)} (base {s.base_lead_days})</td>
                    <td className="td"><Badge tone={trendTone[s.trend]}>{s.trend}</Badge></td>
                    <td className="td">{s.pos_open} / {s.pos_late_open}</td><td className="td">{s.skus_supplied}</td><td className="td">{formatPct(s.revenue_dependency_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          </Card>
        )}
      </Async>
      <SupplierDrawer s={sel} onClose={() => setSel(null)} />
    </>
  );
}

export function FulfilmentTab({ days }: { days: number }) {
  const state = useAsync(() => api.fulfilment(days), [days]);
  return (
    <Async state={state}>
      {(d) => (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Awaiting shipment" value={formatNum(d.awaiting_shipment)} /><Stat label="Late rate" value={formatRate(d.late_rate)} />
            <Stat label="Delivery success" value={formatRate(d.delivery_success_rate)} /><Stat label="Avg fulfilment" value={`${formatNum(d.avg_fulfilment_days)} d`} />
            <Stat label="Refunds" value={formatInrCompact(d.refunds_total_inr)} />
          </div>
          <Card title="Shipments">
            {d.series.length ? <Bars label="Shipped, delivered, late and failed per day" data={d.series} xKey="date" xFormat={shortDate}
              series={[{ key: 'shipped', name: 'Shipped', color: '#94a3b8' }, { key: 'delivered', name: 'Delivered', color: '#059669' }, { key: 'late', name: 'Late', color: '#d97706' }, { key: 'failed', name: 'Failed', color: '#dc2626' }]} /> : <Empty />}
          </Card>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card title="Carriers">
              {d.by_carrier.length ? (
                <TableWrap>
                  <thead><tr><th className="th">Carrier</th><th className="th">Shipments</th><th className="th">Late</th><th className="th">Failed</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">{d.by_carrier.map((c) => <tr key={c.carrier}><td className="td font-medium">{c.carrier}</td><td className="td">{formatNum(c.shipments)}</td><td className="td">{formatRate(c.late_rate)}</td><td className="td">{formatRate(c.failed_rate)}</td></tr>)}</tbody>
                </TableWrap>
              ) : <Empty />}
            </Card>
            <Card title="Returns by reason">
              {d.returns.length ? (
                <TableWrap>
                  <thead><tr><th className="th">Reason</th><th className="th">Count</th><th className="th">Refund</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">{d.returns.map((r) => <tr key={r.reason}><td className="td font-medium">{titleCase(r.reason)}</td><td className="td">{formatNum(r.count)}</td><td className="td">{formatInrCompact(r.refund_inr)}</td></tr>)}</tbody>
                </TableWrap>
              ) : <Empty />}
            </Card>
          </div>
        </div>
      )}
    </Async>
  );
}

export function RisksTab({ days }: { days: number }) {
  const state = useAsync(() => api.risks(days), [days]);
  return (
    <Async state={state} isEmpty={(d) => d.items.length === 0}>
      {(d) => (
        <ul className="space-y-3">
          {d.items.map((r) => (
            <li key={r.id} className="card p-4 text-sm">
              <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={r.severity} /><span className="font-medium">{r.title}</span><span className="text-xs text-slate-400">{r.entity.type}: {r.entity.name}</span></div>
              <p className="mt-1 text-slate-600">{r.detail}</p>
              <EvidenceChips evidence={r.evidence} />
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}
