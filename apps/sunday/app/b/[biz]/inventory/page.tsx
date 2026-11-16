'use client';
import { useRef, useState } from 'react';
import { useBiz } from '@/components/BizContext';
import { Badge, Button, Card, Empty, ErrorBox, PageTitle, SkeletonList, inputCls, useAsync } from '@/components/ui';
import { api, errorText, newKey, type Product } from '@/lib/api';
import { formatDateTime, formatPaise, formatQty, parseQtyInput, parseRupeesInput } from '@/lib/format';

function Row({ p, owner, onChanged }: { p: Product; owner: boolean; onChanged: (p: Product) => void }) {
  const { id } = useBiz();
  const [mode, setMode] = useState<'none' | 'price' | 'restock'>('none');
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

  return (
    <tr className="border-t border-ink-700 align-top">
      <td className="py-3 pr-3"><span className="block text-sm">{p.name}</span><span className="text-xs text-fog-600">{p.sku} · {p.category}</span></td>
      <td className="py-3 pr-3 text-sm">
        {formatQty(p.stock_milli, p.unit)} {p.low_stock && <Badge tone="amber">Low stock</Badge>}
      </td>
      <td className="py-3 pr-3 text-sm">{formatPaise(p.price_paise)}/{p.unit}</td>
      <td className="py-3 text-sm">
        {!owner ? <span className="text-xs text-fog-600">Owner only</span> : mode === 'none' ? (
          <div className="flex gap-2">
            <Button onClick={() => { setMode('price'); setVal(String(p.price_paise / 100)); }}>Edit price</Button>
            <Button onClick={() => { setMode('restock'); setVal(''); }}>Restock</Button>
          </div>
        ) : (
          <div className="space-y-2">
            <label className="block text-xs text-fog-500">
              {mode === 'price' ? `New price per ${p.unit} (₹)` : `Add quantity (${p.unit})`}
              <input className={`${inputCls} mt-1 w-32`} inputMode="decimal" maxLength={12} value={val} onChange={(e) => setVal(e.target.value)} />
            </label>
            <div className="flex gap-2">
              <Button variant="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving…' : 'Save'}</Button>
              <Button variant="ghost" onClick={() => { setMode('none'); setErr(''); }}>Cancel</Button>
            </div>
            {err && <p role="alert" className="text-xs text-redx">{err}</p>}
          </div>
        )}
      </td>
    </tr>
  );
}

export default function Inventory() {
  const { id, isOwner } = useBiz();
  const prods = useAsync(() => api.products(id), [id]);
  const moves = useAsync(() => api.movements(id), [id]);

  function changed(p: Product) {
    prods.setData((d) => d && { items: d.items.map((x) => (x.id === p.id ? p : x)) });
    void moves.reload(true);
  }

  return (
    <div className="space-y-8">
      <PageTitle title="Inventory" sub={isOwner ? 'Edit prices and restock' : 'View only: staff cannot edit stock or prices'} />
      {prods.loading && <SkeletonList />}
      {prods.error && <ErrorBox message={prods.message} onRetry={() => void prods.reload()} />}
      {prods.data && prods.data.items.length === 0 && <Empty title="No products" hint="Products appear here once the catalogue is loaded." />}
      {prods.data && prods.data.items.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-ink-700 bg-ink-850 px-4">
          <table className="w-full min-w-[560px] text-left">
            <thead><tr className="text-xs uppercase tracking-wider text-fog-500"><th className="py-3 pr-3 font-normal">Product</th><th className="py-3 pr-3 font-normal">Stock</th><th className="py-3 pr-3 font-normal">Price</th><th className="py-3 font-normal">Actions</th></tr></thead>
            <tbody>{prods.data.items.map((p) => <Row key={p.id} p={p} owner={isOwner} onChanged={changed} />)}</tbody>
          </table>
        </div>
      )}
      <Card>
        <h2 className="mb-3 text-sm text-fog-300">Inventory movements</h2>
        {moves.loading && <SkeletonList rows={3} />}
        {moves.error && <ErrorBox message={moves.message} onRetry={() => void moves.reload()} />}
        {moves.data && moves.data.items.length === 0 && <p className="text-sm text-fog-500">No movements yet. Sales and restocks will be listed here.</p>}
        <ul className="divide-y divide-ink-700">
          {moves.data?.items.map((m) => (
            <li key={m.id} className="flex flex-wrap justify-between gap-2 py-2 text-sm">
              <span>{m.name} <span className="text-fog-500">· {m.reason}{m.actor ? ` · ${m.actor}` : ''}</span></span>
              <span className={m.delta_milli < 0 ? 'text-amberx' : 'text-okx'}>{m.delta_milli > 0 ? '+' : ''}{m.delta_milli / 1000} <span className="text-fog-600">{formatDateTime(m.at)}</span></span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
