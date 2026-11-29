'use client';
import { useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Badge, Button, Empty, ErrorBox, PageTitle, SkeletonList, inputCls, useAsync } from '@/components/ui';
import { api, errorText, newKey, type Product, type ProductDetail } from '@/lib/api';
import { formatDateTime, formatPaise, formatQty, parseQtyInput, parseRupeesInput } from '@/lib/format';
import { reorderFormFrom, validateProductReorder, type ReorderForm } from '@/lib/reorder';

/** A product's own reorder rule (owner decision 3). Empty = use the business setting. Shows only what the API stored. */
function ReorderSettings({ p, onClose, onSaved }: { p: Product; onClose: () => void; onSaved: (p: ProductDetail) => void }) {
  const { id } = useBiz();
  const q = useAsync(() => api.product(id, p.id), [id, p.id]);
  const [f, setF] = useState<ReorderForm | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const cur = q.data;
  const form = f ?? (cur ? reorderFormFrom(cur) : null);
  async function save() {
    if (!cur || !form || busy) return;
    setErr(''); setMsg('');
    const v = validateProductReorder(form, cur, p.unit);
    if (v.errors.length) { setErr(`Not saved. ${v.errors.join(' ')}`); return; }
    if (!Object.keys(v.body).length) { setMsg('Nothing changed.'); return; }
    setBusy(true);
    try {
      const saved = await api.patchProduct(id, p.id, v.body);
      q.setData(saved); setF(reorderFormFrom(saved)); onSaved(saved);
      setMsg('Reorder settings saved.');
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  const set = (k: keyof ReorderForm) => (e: React.ChangeEvent<HTMLInputElement>) => { setMsg(''); setF({ ...(form as ReorderForm), [k]: e.target.value }); };
  return (
    <div className="space-y-2" role="group" aria-label={`Reorder settings for ${p.name}`}>
      {q.loading && <p className="text-xs text-fog-500" role="status">Loading…</p>}
      {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
      {cur && form && (
        <>
          <p className="text-xs text-fog-500" data-testid="reorder-in-effect">In effect: {cur.reorder_rule_in_effect.cover_days} days of demand, {cur.reorder_rule_in_effect.level_multiplier} × low-stock level
            {cur.reorder_rule_in_effect.pack_size_milli ? `, packs of ${formatQty(cur.reorder_rule_in_effect.pack_size_milli, p.unit)}` : ', no pack size'} ({cur.reorder_rule_in_effect.source === 'product' ? 'this product' : 'business setting'}).</p>
          <div className="grid gap-2 sm:grid-cols-3">
            <label className="block text-xs text-fog-500">Cover days (1–90)<input className={`${inputCls} mt-1`} inputMode="numeric" maxLength={3} placeholder="business" value={form.cover} onChange={set('cover')} /></label>
            <label className="block text-xs text-fog-500">Level multiplier (1.0–10.0)<input className={`${inputCls} mt-1`} inputMode="decimal" maxLength={4} placeholder="business" value={form.mult} onChange={set('mult')} /></label>
            <label className="block text-xs text-fog-500">Pack size ({p.unit})<input className={`${inputCls} mt-1`} inputMode="decimal" maxLength={12} placeholder="none" value={form.pack} onChange={set('pack')} /></label>
          </div>
          <p className="text-xs text-fog-600">Leave a box empty to use the business setting (or no pack).</p>
          <div className="flex gap-2">
            <Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving…' : 'Save reorder settings'}</Button>
            <Button variant="ghost" disabled={busy} onClick={onClose}>Close</Button>
          </div>
        </>
      )}
      <div aria-live="polite">{msg && <p className="text-xs text-okx">{msg}</p>}{err && <p role="alert" className="text-xs text-redx">{err}</p>}</div>
    </div>
  );
}
const REASONS: Record<string, string> = {
  counter_sale: 'Counter sale', storefront_order: 'Storefront order', seed: 'Opening stock', restock: 'Restock', adjustment: 'Stock adjustment',
};
/** A movement reason as words: known reasons by name, anything else with its underscores turned into spaces. */
function reasonText(r: string): string {
  if (REASONS[r]) return REASONS[r];
  const t = (r || '').replace(/_/g, ' ').trim();
  return t ? t[0].toUpperCase() + t.slice(1) : 'Reason not recorded';
}

type Mode = 'price' | 'restock' | 'reorder';

/** The three owner actions, kept quiet: small ghost buttons. */
function RowActions({ onPick }: { onPick: (m: Mode) => void }) {
  const b = '!min-h-[30px] !px-2 !py-1 text-xs md:!px-2.5';
  return (
    <div className="flex flex-wrap gap-0.5 md:flex-nowrap md:justify-end">
      <Button variant="ghost" className={b} onClick={() => onPick('price')}>Edit price</Button>
      <Button variant="ghost" className={b} onClick={() => onPick('restock')}>Restock</Button>
      <Button variant="ghost" className={b} onClick={() => onPick('reorder')}>Reorder settings</Button>
    </div>
  );
}

function Row({ p, owner, onChanged }: { p: Product; owner: boolean; onChanged: (p: Product) => void }) {
  const { id } = useBiz();
  const [mode, setMode] = useState<'none' | Mode>('none');
  const [val, setVal] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const key = useRef<string | null>(null); // one idempotency key per restock intent, reused on retry

  async function save() {
    setErr('');
    setBusy(true);
    try {
      if (mode === 'price') {
        const paise = parseRupeesInput(val);
        if (paise === null || paise <= 0) { setErr('Enter a price in rupees greater than 0.'); return; }
        if (paise > 10_000_000) { setErr('That price is too large (at most ₹1,00,000).'); return; }
        onChanged(await api.patchProduct(id, p.id, { price_paise: paise }));
      } else if (mode === 'restock') {
        const milli = parseQtyInput(val);
        if (milli === null) { setErr(`Enter a quantity in ${p.unit} greater than 0.`); return; }
        if (milli > 10_000_000) { setErr(`That quantity is too large (at most 10000 ${p.unit}).`); return; }
        key.current = key.current ?? newKey();
        onChanged(await api.restock(id, p.id, milli, key.current));
        key.current = null;
      }
      setMode('none'); setVal('');
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }
  function pick(m: Mode) {
    setErr('');
    if (m === 'price') { setMode('price'); setVal(String(p.price_paise / 100)); }
    else if (m === 'restock') { setMode('restock'); setVal(''); key.current = null; }
    else setMode('reorder');
  }
  const editing = owner && mode !== 'none';

  return (
    <tr className={`k-trans group align-top ${editing ? 'bg-white/[0.03]' : 'hover:bg-white/[0.02]'}`}>
      <td className="py-3 pl-4 pr-3 sm:pl-5">
        <span className="block text-sm text-fog-100">{p.name}</span>
        <span className="block text-xs text-fog-500">{p.category}<span className="text-fog-600"> · {p.sku}</span></span>
        <span className="k-num mt-0.5 block text-xs text-fog-300 sm:hidden">{formatPaise(p.price_paise)}<span className="text-fog-500">/{p.unit}</span></span>
        {/* touch and narrow screens: the actions sit under the name, always visible */}
        {owner && !editing && <div className="-ml-2 mt-1.5 max-sm:w-[calc(100vw-4.5rem)] md:hidden"><RowActions onPick={pick} /></div>}
        {editing && (
          <div className="mt-3 max-w-xl border-l-2 border-glow/40 pl-3">
            {mode === 'reorder' ? (
              <ReorderSettings p={p} onClose={() => setMode('none')} onSaved={(np) => onChanged(np)} />
            ) : (
              <div className="space-y-2">
                <label className="block text-xs text-fog-500">
                  {mode === 'price' ? `New price per ${p.unit} (₹)` : `Add quantity (${p.unit})`}
                  <input className={`${inputCls} mt-1 !w-36`} inputMode="decimal" maxLength={12} value={val}
                    onChange={(e) => { setVal(e.target.value); key.current = null; /* a different quantity is a new intent */ }} />
                </label>
                <div className="flex gap-2">
                  <Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving…' : 'Save'}</Button>
                  <Button variant="ghost" disabled={busy} onClick={() => { setMode('none'); setErr(''); }}>Cancel</Button>
                </div>
                {err && <p role="alert" className="text-xs text-redx">{err}</p>}
              </div>
            )}
          </div>
        )}
      </td>
      <td className="whitespace-nowrap py-3 pr-4 text-right">
        <span className={`k-num block text-sm ${p.low_stock ? 'text-amberx' : 'text-fog-100'}`}>{formatQty(p.stock_milli, p.unit)}</span>
        {p.low_stock && <span className="mt-1 inline-block"><Badge tone="amber">Low stock</Badge></span>}
      </td>
      <td className="k-num hidden whitespace-nowrap py-3 pr-4 text-right text-sm text-fog-200 sm:table-cell">{formatPaise(p.price_paise)}<span className="text-fog-500">/{p.unit}</span></td>
      <td className="hidden py-2 pr-3 md:table-cell">
        {!owner ? <span className="block pt-1 text-right text-xs text-fog-600">Owner only</span> : !editing && (
          // pointer devices: shown on row hover or keyboard focus (opacity only, so Tab always reaches them)
          <div className="k-trans [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-focus-within:opacity-100 [@media(hover:hover)]:group-hover:opacity-100">
            <RowActions onPick={pick} />
          </div>
        )}
      </td>
    </tr>
  );
}

const MOVES_STEP = 20;

export default function Inventory() {
  const { id, isOwner } = useBiz();
  const prods = useAsync(() => api.products(id), [id]);
  const moves = useAsync(() => api.movements(id), [id]);
  const [q, setQ] = useState('');
  const [cat, setCat] = useState('');
  const [lowOnly, setLowOnly] = useState(false);
  const [shown, setShown] = useState(MOVES_STEP);

  function changed(p: Product) {
    prods.setData((d) => d && { items: d.items.map((x) => (x.id === p.id ? p : x)) });
    void moves.reload(true);
  }

  const all = prods.data?.items ?? [];
  const cats = Array.from(new Set(all.map((p) => p.category))).sort();
  const lowCount = all.filter((p) => p.low_stock).length;
  const needle = q.trim().toLowerCase();
  const rows = all.filter((p) => (!cat || p.category === cat) && (!lowOnly || p.low_stock)
    && (!needle || p.name.toLowerCase().includes(needle) || p.category.toLowerCase().includes(needle) || p.sku.toLowerCase().includes(needle)));
  const mv = moves.data?.items ?? [];
  const clear = () => { setQ(''); setCat(''); setLowOnly(false); };

  return (
    <div className="space-y-6">
      <PageTitle title="Inventory" sub={isOwner ? 'Edit prices and restock' : 'View only: staff cannot edit stock or prices'} />
      {prods.loading && <SkeletonList />}
      {prods.error && <ErrorBox message={prods.message} onRetry={() => void prods.reload()} />}
      {prods.data && all.length === 0 && <Empty title="No products" hint="Products appear here once the catalogue is loaded." />}
      {prods.data && all.length > 0 && (
        <section className="k-panel overflow-hidden" aria-labelledby="inv-h">
          <div className="flex flex-col gap-3 border-b border-white/[0.07] px-4 py-3.5 sm:px-5 lg:flex-row lg:items-center lg:justify-between">
            <h2 id="inv-h" className="text-sm font-semibold text-fog-200">Products
              <span className="ml-2 font-normal text-fog-500">
                {rows.length === all.length ? <span className="k-num">{all.length}</span> : <><span className="k-num">{rows.length}</span> of <span className="k-num">{all.length}</span></>}
                {lowCount > 0 && <> · <span className="text-amberx"><span className="k-num">{lowCount}</span> low</span></>}
              </span>
            </h2>
            <div className="flex flex-wrap items-center gap-2" role="search" aria-label="Filter products">
              <div className="relative min-w-[10rem] flex-1 basis-full sm:basis-auto lg:w-60 lg:flex-none">
                <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fog-600" aria-hidden />
                <input type="search" aria-label="Filter by name or category" className={`${inputCls} !py-1.5 pl-8`} placeholder="Filter by name or category" value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
              <select aria-label="Category" className={`${inputCls} !w-auto !py-1.5`} value={cat} onChange={(e) => setCat(e.target.value)}>
                <option value="">All categories</option>{cats.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
              {lowCount > 0 && (
                <button type="button" aria-pressed={lowOnly} onClick={() => setLowOnly(!lowOnly)}
                  className={`k-trans min-h-[34px] rounded-k-sm border px-3 text-xs ${lowOnly ? 'border-amberx/40 bg-amberx/10 text-amberx' : 'border-white/10 text-fog-300 hover:border-white/20 hover:text-fog-100'}`}>Low stock only</button>
              )}
            </div>
          </div>
          {rows.length === 0 ? (
            <div className="px-5 py-12 text-center">
              <p className="text-sm text-fog-200">No products match</p>
              <button type="button" className="mt-1 text-sm text-glow-soft hover:underline" onClick={clear}>Clear filters</button>
            </div>
          ) : (
            <table className="w-full table-fixed text-left">
              <colgroup>
                <col />
                <col className="w-[6.5rem] sm:w-[7.5rem]" />
                <col className="w-0 sm:w-32" />
                <col className="w-0 md:w-[18.5rem]" />
              </colgroup>
              <thead>
                <tr className="k-label border-b border-white/[0.07]">
                  <th scope="col" className="py-2.5 pl-4 pr-3 font-medium sm:pl-5">Product</th>
                  <th scope="col" className="py-2.5 pr-4 text-right font-medium">Stock</th>
                  <th scope="col" className="hidden py-2.5 pr-4 text-right font-medium sm:table-cell">Price</th>
                  <th scope="col" className="hidden py-2.5 pr-3 font-medium md:table-cell"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="k-rows">{rows.map((p) => <Row key={p.id} p={p} owner={isOwner} onChanged={changed} />)}</tbody>
            </table>
          )}
        </section>
      )}
      <section className="k-panel" aria-labelledby="mv-h">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 pb-1 pt-4 sm:px-5">
          <h2 id="mv-h" className="text-sm font-semibold text-fog-200">Inventory movements</h2>
          {mv.length > 0 && <span className="text-xs text-fog-500">Latest <span className="k-num">{Math.min(shown, mv.length)}</span> of <span className="k-num">{mv.length}</span></span>}
        </div>
        <div className="px-4 pb-3 sm:px-5">
          {moves.loading && <div className="py-3"><SkeletonList rows={3} /></div>}
          {moves.error && <div className="py-3"><ErrorBox message={moves.message} onRetry={() => void moves.reload()} /></div>}
          {moves.data && mv.length === 0 && <p className="py-6 text-sm text-fog-500">No movements yet. Sales and restocks will be listed here.</p>}
          <ul className="k-rows">
            {mv.slice(0, shown).map((m) => (
              <li key={m.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 py-2.5 sm:grid-cols-[minmax(0,1fr)_7rem_8.5rem]">
                <span className="min-w-0">
                  <span className="block truncate text-sm text-fog-100">{m.name}</span>
                  <span className="block truncate text-xs text-fog-500">{reasonText(m.reason)}{m.actor ? ` · ${m.actor}` : ''}</span>
                </span>
                <span className="text-right">
                  <span className={`k-num block text-sm ${m.delta_milli > 0 ? 'text-okx' : 'text-fog-200'}`}>{m.delta_milli > 0 ? '+' : m.delta_milli < 0 ? '−' : ''}{m.unit ? formatQty(Math.abs(m.delta_milli), m.unit) : Math.abs(m.delta_milli) / 1000}</span>
                  <span className="k-num block text-xs text-fog-500 sm:hidden">{formatDateTime(m.at)}</span>
                </span>
                <span className="k-num hidden text-right text-xs text-fog-500 sm:block">{formatDateTime(m.at)}</span>
              </li>
            ))}
          </ul>
          {mv.length > shown && (
            <div className="flex justify-center border-t border-white/[0.07] pt-2.5">
              <Button variant="ghost" className="!min-h-[32px] text-xs" onClick={() => setShown((n) => n + MOVES_STEP)}>Show more</Button>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
