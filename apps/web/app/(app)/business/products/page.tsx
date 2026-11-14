'use client';
import { useState } from 'react';
import { api, type BizProduct, type BizProductSort } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Card, EvidenceChips, Select } from '@/components/ui';
import { BizKpi, DaysPicker, FlagBadges, FlagRules, SortableTable, SourceTables, type Column } from '@/components/business';
import { formatDate, formatInrCompact, formatNum, formatPct } from '@/lib/format';
import { flagLabel } from '@/lib/business';

const SORTS: { value: BizProductSort; label: string; key: keyof BizProduct & string }[] = [
  { value: 'profit', label: 'Gross profit', key: 'gross_profit' }, { value: 'revenue', label: 'Net sales', key: 'net_sales' },
  { value: 'margin', label: 'Margin', key: 'margin_pct' }, { value: 'returns', label: 'Return rate', key: 'return_rate_pct' },
];
const FLAGS = ['bestseller', 'slow_mover', 'high_return', 'low_margin_high_sales', 'seasonal_end'];

export default function ProductsPage() {
  const [days, setDays] = useState(90);
  const [sort, setSort] = useState<BizProductSort>('profit');
  const [flag, setFlag] = useState('');
  const state = useAsync(() => api.business.products(days, sort), [days, sort]);
  const sortKey = SORTS.find((s) => s.value === sort)!.key;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-base font-semibold">Product performance{state.data ? <span className="ml-2 text-xs font-normal text-slate-500">{formatDate(state.data.start)} – {formatDate(state.data.end)}</span> : null}</h2>
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-40"><Select label="Rank by" value={sort} onChange={(v) => setSort(v as BizProductSort)} options={SORTS.map((s) => ({ value: s.value, label: s.label }))} /></div>
          <div className="w-48"><Select label="Flag" value={flag} onChange={setFlag} options={[{ value: '', label: 'All products' }, ...FLAGS.map((f) => ({ value: f, label: flagLabel(f) }))]} /></div>
          <DaysPicker value={days} onChange={setDays} options={[30, 60, 90, 180]} />
        </div>
      </div>
      <Async state={state}>
        {(d) => {
          const rows = flag ? d.items.filter((i) => i.flags.includes(flag)) : d.items;
          const cols: Column<BizProduct>[] = [
            { key: 'name', label: 'Product', render: (p) => <span className="block min-w-[10rem]"><span className="font-medium">{p.name}</span><span className="block text-xs text-slate-400">{p.sku} · {p.category} · {p.supplier}</span></span> },
            { key: 'units', label: 'Units', numeric: true, render: (p) => formatNum(p.units) },
            { key: 'net_sales', label: 'Net sales', numeric: true, render: (p) => formatInrCompact(p.net_sales) },
            { key: 'gross_profit', label: 'Gross profit', numeric: true, render: (p) => formatInrCompact(p.gross_profit) },
            { key: 'margin_pct', label: 'Margin', numeric: true, render: (p) => formatPct(p.margin_pct) },
            { key: 'return_rate_pct', label: 'Returns', numeric: true, render: (p) => formatPct(p.return_rate_pct) },
            { key: 'units_last_28d', label: 'Last 28d', numeric: true, render: (p) => `${formatNum(p.units_last_28d)} (prev ${formatNum(p.units_prior_28d)})` },
            { key: 'available', label: 'Available', numeric: true, render: (p) => (p.available == null ? '—' : formatNum(p.available)) },
            { key: 'flags', label: 'Flags', sortable: false, render: (p) => <FlagBadges flags={p.flags} rules={d.flag_rules} /> },
          ];
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <BizKpi id="products-sold" label="Products sold" value={`${formatNum(d.totals.products_sold)} / ${formatNum(d.totals.products)}`} />
                <BizKpi id="products-net-sales" label="Net sales" value={formatInrCompact(d.totals.net_sales)} />
                <BizKpi id="products-gp" label="Gross profit" value={formatInrCompact(d.totals.gross_profit)} />
                <BizKpi id="products-margin" label="Margin" value={d.totals.margin_pct == null ? null : formatPct(d.totals.margin_pct)} />
              </div>
              <Card title={`Products (${rows.length}${flag ? ` flagged ${flagLabel(flag).toLowerCase()}` : ''})`} testId="biz-products">
                <SortableTable key={`${sort}-${flag}`} rows={rows} columns={cols} rowKey={(p) => p.product_id} initialSort={sortKey} caption="Product performance" />
                <FlagRules rules={d.flag_rules} />
                <EvidenceChips evidence={d.evidence} />
              </Card>
              <SourceTables sources={d.sources} />
            </div>
          );
        }}
      </Async>
    </>
  );
}
