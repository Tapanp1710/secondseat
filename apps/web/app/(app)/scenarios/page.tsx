'use client';
import { useState } from 'react';
import { FlaskConical } from 'lucide-react';
import { api, type ScenarioComparison, type ScenarioKind, type ScenarioRun } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Card, ErrorBox, PageHeader, Select, TableWrap } from '@/components/ui';
import { LineSeries } from '@/components/charts';
import { formatDateTime, titleCase, toText, unitValue } from '@/lib/format';

const KINDS: { id: ScenarioKind; label: string }[] = [
  { id: 'order_quantity', label: 'Wholesale order' },
  { id: 'promotion', label: 'Promotion' },
  { id: 'supplier_change', label: 'Supplier change' },
  { id: 'reorder_point', label: 'Reorder point' },
  { id: 'delivery_commitment', label: 'Delivery commitment' },
  { id: 'demand_supply_shock', label: 'Demand / supplier shock' },
  { id: 'price_change', label: 'Price change' },
  { id: 'order_cancellation', label: 'Order cancellation' },
  { id: 'supplier_outage', label: 'Supplier unavailable' },
];

// The input each kind varies when comparing variants side by side.
const VARY: Partial<Record<ScenarioKind, { key: string; field: string; label: string; example: string }>> = {
  order_quantity: { key: 'quantity', field: 'quantity', label: 'Compare quantities', example: '50, 100, 200' },
  promotion: { key: 'discount_pct', field: 'discount_pct', label: 'Compare discounts (%)', example: '10, 15, 25' },
  reorder_point: { key: 'reorder_point', field: 'reorder_point', label: 'Compare reorder points', example: '50, 100, 150' },
  delivery_commitment: { key: 'days', field: 'commit_days', label: 'Compare promised days', example: '2, 3, 5' },
  demand_supply_shock: { key: 'demand_change_pct', field: 'demand_change_pct', label: 'Compare demand changes (%)', example: '0, 20, 40' },
  price_change: { key: 'price_change_pct', field: 'price_change_pct', label: 'Compare price changes (%)', example: '-10, 5, 10' },
  order_cancellation: { key: 'quantity', field: 'cancel_qty', label: 'Compare cancelled quantities', example: '20, 50, 100' },
  supplier_outage: { key: 'outage_days', field: 'outage_days', label: 'Compare outage lengths (days)', example: '7, 14, 30' },
};

function CompareView({ c }: { c: ScenarioComparison }) {
  return (
    <div className="space-y-4" data-testid="scenario-compare">
      <HypotheticalBanner />
      <Card title={`Comparison: ${titleCase(c.kind)}`}>
        <TableWrap>
          <thead><tr><th className="th">Metric</th><th className="th">Current plan</th>
            {c.variants.map((v, i) => <th key={i} className={`th ${c.recommended_index === i ? 'text-emerald-700' : ''}`}>{v.label}{c.recommended_index === i ? ' ✓' : ''}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {c.table.map((row, i) => (
              <tr key={i}><td className="td font-medium">{row.label}</td><td className="td">{unitValue(row.baseline, row.unit)}</td>
                {row.values.map((v, j) => <td key={j} className={`td ${c.recommended_index === j ? 'font-semibold text-emerald-700' : ''}`}>{v == null ? '—' : unitValue(v, row.unit)}</td>)}</tr>
            ))}
          </tbody>
        </TableWrap>
        <p className="mt-3 text-sm" data-testid="compare-rule">
          {c.recommended_index != null ? <>Suggested: <strong>{c.variants[c.recommended_index].label}</strong>. </> : <>No variant meets the rule. </>}
          <span className="text-slate-600">Rule: {c.selection_rule}</span>
        </p>
        <p className="mt-1 text-xs text-slate-500">{c.note}</p>
      </Card>
    </div>
  );
}

function NumField({ id, label, value, onChange, min = 0, step = 1 }: { id: string; label: string; value: string; onChange: (v: string) => void; min?: number; step?: number }) {
  return (
    <div><label htmlFor={id} className="label">{label}</label><input id={id} type="number" min={min} step={step} className="input" value={value} onChange={(e) => onChange(e.target.value)} required /></div>
  );
}

function HypotheticalBanner() {
  return (
    <div role="note" data-testid="hypothetical-label" className="rounded-md border-2 border-dashed border-amber-400 bg-amber-50 px-3 py-2 text-sm font-semibold text-amber-900">
      HYPOTHETICAL — not recorded in the prediction ledger or organisational memory
    </div>
  );
}

function ResultView({ run }: { run: ScenarioRun }) {
  const r = run.results;
  return (
    <div className="space-y-4" data-testid="scenario-result">
      <HypotheticalBanner />
      <Card title={`Result: ${titleCase(run.kind)}`}>
        <p className="mb-3 text-sm text-slate-700">{r.summary}</p>
        <TableWrap>
          <thead><tr><th className="th">Metric</th><th className="th">Baseline</th><th className="th">Scenario</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {r.metrics.map((m, i) => (
              <tr key={i}><td className="td font-medium">{m.label}</td><td className="td">{unitValue(m.baseline, m.unit)}</td><td className="td font-semibold text-indigo-700">{unitValue(m.scenario, m.unit)}</td></tr>
            ))}
          </tbody>
        </TableWrap>
      </Card>
      {r.series && r.series.length > 0 && (
        <Card title="Baseline vs scenario over time">
          <LineSeries label="Baseline versus scenario series" data={r.series} xKey="day" xFormat={(v) => v} series={[{ key: 'baseline', name: 'Baseline', color: '#94a3b8' }, { key: 'scenario', name: 'Scenario' }]} />
        </Card>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Risks">{r.risks.length ? <ul className="list-disc space-y-1 pl-5 text-sm">{r.risks.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p className="text-sm text-slate-500">No specific risks identified.</p>}</Card>
        <Card title="Assumptions">{r.assumptions.length ? <ul className="list-disc space-y-1 pl-5 text-sm">{r.assumptions.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p className="text-sm text-slate-500">None stated.</p>}</Card>
      </div>
      {r.reproducibility && (
        <p className="text-xs text-slate-400" data-testid="fingerprint">
          Reproducible: engine {r.reproducibility.engine_version}, data as of {r.reproducibility.data_as_of}, fingerprint {r.reproducibility.fingerprint.slice(0, 12)}… — the same inputs on the same data give the same result.
        </p>
      )}
    </div>
  );
}

export default function ScenariosPage() {
  const { can } = useAuth();
  const [kind, setKind] = useState<ScenarioKind>('order_quantity');
  const inv = useAsync(() => api.inventory({}), []);
  const sup = useAsync(() => api.suppliers(), []);
  const history = useAsync(() => api.scenarios(), []);
  const [productId, setProductId] = useState('');
  const [supplierId, setSupplierId] = useState('');
  const [category, setCategory] = useState('');
  const [f, setF] = useState<Record<string, string>>({ quantity: '200', ship_within_days: '10', discount_pct: '15', days: '14', reorder_point: '100', reorder_qty: '300', orders_per_day: '40', commit_days: '3',
    demand_change_pct: '20', supplier_extra_delay_days: '10', shock_days: '30', price_change_pct: '-10', price_days: '30',
    cancel_qty: '50', outage_days: '21' });
  const [variants, setVariants] = useState('');
  const [cmp, setCmp] = useState<ScenarioComparison | null>(null);
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [run, setRun] = useState<ScenarioRun | null>(null);

  const products = inv.data?.items ?? [];
  const categories = [...new Set(products.map((p) => p.category))].sort();
  const pid = productId || String(products[0]?.product_id ?? '');
  const sid = supplierId || String(sup.data?.items[0]?.supplier_id ?? '');
  const n = (k: string) => Number(f[k]);
  const idVal = (v: string) => (/^\d+$/.test(v) ? Number(v) : v);

  function inputs(): Record<string, unknown> {
    switch (kind) {
      case 'order_quantity': return { product_id: idVal(pid), quantity: n('quantity'), ship_within_days: n('ship_within_days') };
      case 'promotion': return { category: category || null, discount_pct: n('discount_pct'), days: n('days') };
      case 'supplier_change': return { product_id: idVal(pid), new_supplier_id: idVal(sid) };
      case 'reorder_point': return { product_id: idVal(pid), reorder_point: n('reorder_point'), reorder_qty: n('reorder_qty') };
      case 'delivery_commitment': return { days: n('commit_days'), orders_per_day: n('orders_per_day') };
      case 'demand_supply_shock': return { product_id: idVal(pid), demand_change_pct: n('demand_change_pct'), supplier_extra_delay_days: n('supplier_extra_delay_days'), days: n('shock_days') };
      case 'price_change': return { category: category || null, price_change_pct: n('price_change_pct'), days: n('price_days') };
      case 'order_cancellation': return { product_id: idVal(pid), quantity: n('cancel_qty'), days: 30 };
      case 'supplier_outage': return { supplier_id: idVal(sid), outage_days: n('outage_days') };
    }
  }
  const vary = VARY[kind];
  const variantValues = variants.split(',').map((x) => x.trim()).filter((x) => x !== '' && !Number.isNaN(Number(x))).slice(0, 4);

  async function compare() {
    if (!vary || variantValues.length < 2) return;
    setBusy(true); setErr(null); setRun(null);
    try {
      setCmp(await api.compareScenarios(kind, variantValues.map((v) => ({ label: `${vary.key.replace(/_/g, ' ')} ${v}`, inputs: { ...inputs(), [vary.key]: Number(v) } }))));
      history.reload();
    } catch (ex) { setErr(ex instanceof Error ? ex.message : 'Comparison failed'); }
    finally { setBusy(false); }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    setCmp(null);
    try { setRun(await api.runScenario(kind, inputs())); history.reload(); }
    catch (ex) { setErr(ex instanceof Error ? ex.message : 'Scenario failed'); }
    finally { setBusy(false); }
  }

  const needsProduct = kind === 'order_quantity' || kind === 'supplier_change' || kind === 'reorder_point' || kind === 'demand_supply_shock'
    || kind === 'order_cancellation';
  const needsSupplier = kind === 'supplier_change' || kind === 'supplier_outage';
  const productOpts = products.map((p) => ({ value: String(p.product_id), label: `${p.name} (${p.sku})` }));
  const supplierOpts = (sup.data?.items ?? []).map((s) => ({ value: String(s.supplier_id), label: s.name }));

  return (
    <>
      <PageHeader title="Scenario simulator" subtitle="Explore what-ifs against current data. Nothing here changes the business." />
      <div className="mb-4"><HypotheticalBanner /></div>
      <div className="grid gap-5 xl:grid-cols-[360px_1fr]">
        <div className="space-y-5">
          <form onSubmit={submit} className="card space-y-3 p-4" aria-label="Scenario form">
            <Select label="Scenario type" id="scenario-kind" value={kind} onChange={(v) => { setKind(v as ScenarioKind); setRun(null); setCmp(null); setVariants(''); }} options={KINDS.map((k) => ({ value: k.id, label: k.label }))} />
            {needsProduct && <Select label="Product" id="scenario-product" value={pid} onChange={setProductId} options={productOpts.length ? productOpts : [{ value: '', label: inv.loading ? 'Loading products…' : 'No products' }]} />}
            {kind === 'order_quantity' && (<><NumField id="quantity" label="Quantity (units)" value={f.quantity} onChange={set('quantity')} min={1} /><NumField id="ship" label="Ship within (days)" value={f.ship_within_days} onChange={set('ship_within_days')} min={1} /></>)}
            {kind === 'promotion' && (<>
              <Select label="Category" id="scenario-category" value={category} onChange={setCategory} options={[{ value: '', label: 'All categories' }, ...categories.map((c) => ({ value: c, label: c }))]} />
              <NumField id="discount" label="Discount (%)" value={f.discount_pct} onChange={set('discount_pct')} min={1} /><NumField id="days" label="Duration (days)" value={f.days} onChange={set('days')} min={1} />
            </>)}
            {kind === 'price_change' && (<>
              <Select label="Category" id="scenario-category" value={category} onChange={setCategory} options={[{ value: '', label: 'All categories' }, ...categories.map((c) => ({ value: c, label: c }))]} />
              <NumField id="pchg" label="Price change (%)" value={f.price_change_pct} onChange={set('price_change_pct')} min={-50} />
              <NumField id="pdays" label="Over (days)" value={f.price_days} onChange={set('price_days')} min={7} />
            </>)}
            {kind === 'order_cancellation' && <NumField id="cqty" label="Units cancelled" value={f.cancel_qty} onChange={set('cancel_qty')} min={1} />}
            {kind === 'supplier_outage' && <NumField id="odays" label="Supplier unavailable for (days)" value={f.outage_days} onChange={set('outage_days')} min={1} />}
            {needsSupplier && <Select label={kind === 'supplier_outage' ? 'Supplier' : 'New supplier'} id="scenario-supplier" value={sid} onChange={setSupplierId} options={supplierOpts.length ? supplierOpts : [{ value: '', label: sup.loading ? 'Loading suppliers…' : 'No suppliers' }]} />}
            {kind === 'reorder_point' && (<><NumField id="rop" label="Reorder point (units)" value={f.reorder_point} onChange={set('reorder_point')} /><NumField id="roq" label="Reorder quantity (units)" value={f.reorder_qty} onChange={set('reorder_qty')} min={1} /></>)}
            {kind === 'delivery_commitment' && (<><NumField id="cdays" label="Promised delivery (days)" value={f.commit_days} onChange={set('commit_days')} min={1} /><NumField id="opd" label="Orders per day" value={f.orders_per_day} onChange={set('orders_per_day')} min={1} /></>)}
            {kind === 'demand_supply_shock' && (<>
              <NumField id="dchg" label="Demand change (%)" value={f.demand_change_pct} onChange={set('demand_change_pct')} min={-90} />
              <NumField id="late" label="Supplier extra delay (days)" value={f.supplier_extra_delay_days} onChange={set('supplier_extra_delay_days')} />
              <NumField id="sdays" label="Horizon (days)" value={f.shock_days} onChange={set('shock_days')} min={7} />
            </>)}
            {(inv.error || sup.error) && <ErrorBox error={(inv.error ?? sup.error)!} onRetry={() => { inv.reload(); sup.reload(); }} />}
            <button className="btn-primary w-full" disabled={busy || !can('analyst') || (needsProduct && !pid) || (needsSupplier && !sid)}>
              <FlaskConical className="h-4 w-4" aria-hidden /> {busy ? 'Running…' : 'Run scenario'}
            </button>
            {!can('analyst') && <p className="text-xs text-slate-500">Scenarios require an analyst account or higher.</p>}
            {vary && can('analyst') && (
              <div className="border-t border-slate-100 pt-3">
                <label htmlFor="variants" className="label">{vary.label} (2–4, comma-separated)</label>
                <input id="variants" className="input" placeholder={vary.example} value={variants} onChange={(e) => setVariants(e.target.value)} />
                <button type="button" className="btn-secondary mt-2 w-full" disabled={busy || variantValues.length < 2 || (needsProduct && !pid)} onClick={() => void compare()}>
                  Compare {variantValues.length >= 2 ? variantValues.length : ''} variants
                </button>
              </div>
            )}
          </form>

          <Card title="History" testId="scenario-history">
            <Async state={history} isEmpty={(d) => d.items.length === 0}>
              {(d) => (
                <ul className="space-y-2">
                  {d.items.map((s) => (
                    <li key={s.id}>
                      <button className="w-full rounded-md border border-slate-200 p-2 text-left text-sm hover:bg-slate-50" onClick={() => { setCmp(null); setKind(s.kind); if (s.results) setRun(s); }}>
                        <span className="font-medium">{titleCase(s.kind)}</span> <span className="text-xs text-amber-700">hypothetical</span>
                        <span className="line-clamp-2 block text-xs text-slate-500">{s.results?.summary ?? toText(s.inputs)}</span>
                        {s.created_at && <span className="text-xs text-slate-400">{formatDateTime(s.created_at)}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Async>
          </Card>
        </div>
        <div>
          {err && <ErrorBox error={{ message: err }} />}
          {cmp ? <CompareView c={cmp} /> : run ? <ResultView run={run} /> : !err && <div className="card p-8 text-center text-sm text-slate-500">Configure a scenario and run it to see baseline-versus-scenario results.</div>}
        </div>
      </div>
    </>
  );
}
