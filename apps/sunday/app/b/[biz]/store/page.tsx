'use client';
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Minus, Plus, Search, ShoppingBasket, X } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Badge, Button, Card, Empty, ErrorBox, Field, PageTitle, SkeletonList, inputCls, useAsync } from '@/components/ui';
import { api, errorText, newKey, type Order, type Product } from '@/lib/api';
import { formatPaise, formatQty, lineTotalPaise, qtyStepMilli } from '@/lib/format';

export default function Store() {
  const { id } = useBiz();
  const [q, setQ] = useState('');
  const [dq, setDq] = useState('');
  const [cat, setCat] = useState('');
  const [detail, setDetail] = useState<Product | null>(null);
  const [cart, setCart] = useState<Record<string, number>>({});
  const [name, setName] = useState('');
  const [placing, setPlacing] = useState(false);
  const [err, setErr] = useState('');
  const [done, setDone] = useState<Order | null>(null);
  const key = useRef<string | null>(null);

  useEffect(() => { const t = setTimeout(() => setDq(q), 250); return () => clearTimeout(t); }, [q]);
  const cats = useAsync(() => api.categories(id), [id]);
  const prods = useAsync(() => api.products(id, dq || undefined, cat || undefined), [id, dq, cat]);
  const known = useRef(new Map<string, Product>());
  // The API sends numeric ids while cart keys (object keys) are always strings: key everything by String(id).
  for (const p of prods.data?.items ?? []) known.current.set(String(p.id), p);

  function setQty(p: Product, milli: number) {
    key.current = null; // cart changed: this is a new intent
    setCart((c) => {
      const n = { ...c };
      if (milli <= 0) delete n[p.id]; else n[p.id] = milli;
      return n;
    });
  }
  const lines = Object.entries(cart).map(([pid, milli]) => ({ p: known.current.get(pid)!, milli })).filter((l) => l.p);
  const total = lines.reduce((s, l) => s + lineTotalPaise(l.milli, l.p.price_paise), 0);

  async function checkout() {
    setPlacing(true); setErr('');
    key.current = key.current ?? newKey(); // reused if the request is retried
    try {
      const o = await api.createOrder(id, lines.map((l) => ({ product_id: l.p.id, qty_milli: l.milli })), key.current, name.trim() || undefined);
      setDone(o); setCart({}); key.current = null; setName('');
      void prods.reload(true);
    } catch (e) { setErr(errorText(e, 'Could not place the order.')); }
    finally { setPlacing(false); }
  }

  const stepper = (p: Product) => {
    const step = qtyStepMilli(p.unit);
    const cur = cart[p.id] ?? 0;
    return (
      <div className="flex items-center gap-2">
        <Button aria-label={`Remove ${step / 1000} ${p.unit} of ${p.name}`} disabled={cur === 0} onClick={() => setQty(p, cur - step)}><Minus size={14} aria-hidden /></Button>
        <span className="w-16 text-center text-sm" aria-live="polite">{cur ? formatQty(cur, p.unit) : '0'}</span>
        <Button aria-label={`Add ${step / 1000} ${p.unit} of ${p.name}`} disabled={cur + step > p.stock_milli} onClick={() => setQty(p, cur + step)}><Plus size={14} aria-hidden /></Button>
      </div>
    );
  };

  return (
    <div>
      <PageTitle title="Store" sub="Storefront for walk-in and online orders" />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div>
          <div className="mb-4 flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1">
              <Search size={14} className="absolute left-3 top-3 text-fog-600" aria-hidden />
              <input aria-label="Search products" className={`${inputCls} pl-8`} placeholder="Search products" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          </div>
          <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Categories">
            <button aria-pressed={cat === ''} onClick={() => setCat('')} className={`rounded-full border px-3 py-1 text-xs ${cat === '' ? 'border-glow text-glow-soft' : 'border-ink-600 text-fog-300'}`}>All</button>
            {cats.data?.items.map((c) => (
              <button key={c.name} aria-pressed={cat === c.name} onClick={() => setCat(c.name)} className={`rounded-full border px-3 py-1 text-xs ${cat === c.name ? 'border-glow text-glow-soft' : 'border-ink-600 text-fog-300'}`}>{c.name} <span className="text-fog-600">{c.count}</span></button>
            ))}
          </div>
          {prods.loading && <SkeletonList />}
          {prods.error && <ErrorBox message={prods.message} onRetry={() => void prods.reload()} />}
          {prods.data && prods.data.items.length === 0 && <Empty title="No products match" hint="Clear the search or pick another category." />}
          <ul className="space-y-2">
            {prods.data?.items.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-ink-700 bg-ink-850 px-4 py-3">
                <button className="min-w-0 flex-1 text-left" onClick={() => setDetail(p)} aria-label={`Details for ${p.name}`}>
                  <span className="block text-sm text-fog-100">{p.name}</span>
                  <span className="block text-xs text-fog-500">{formatPaise(p.price_paise)} per {p.unit} · {p.category}</span>
                </button>
                {p.stock_milli <= 0 ? <Badge tone="red">Out of stock</Badge> : <>{p.low_stock && <Badge tone="amber">Low stock</Badge>}{stepper(p)}</>}
              </li>
            ))}
          </ul>
        </div>

        <aside aria-label="Cart">
          <Card className="lg:sticky lg:top-6">
            <h2 className="mb-3 flex items-center gap-2 text-sm text-fog-300"><ShoppingBasket size={16} aria-hidden /> Cart</h2>
            {done && (
              <div role="status" className="mb-3 rounded-lg border border-okx/40 bg-okx/10 p-3 text-sm text-okx">
                <p className="flex items-center gap-2"><CheckCircle2 size={16} aria-hidden /> Order placed: {formatPaise(done.total_paise)}</p>
                <p className="mt-1 text-xs text-fog-500">Order {done.id}</p>
              </div>
            )}
            {lines.length === 0 ? <p className="text-sm text-fog-500">Your cart is empty. Add products from the list.</p> : (
              <ul className="space-y-3">
                {lines.map((l) => (
                  <li key={l.p.id} className="text-sm">
                    <div className="flex justify-between gap-2"><span>{l.p.name}</span><span>{formatPaise(lineTotalPaise(l.milli, l.p.price_paise))}</span></div>
                    <div className="mt-1 flex items-center justify-between">{stepper(l.p)}
                      <button className="text-fog-500 hover:text-fog-100" aria-label={`Remove ${l.p.name} from cart`} onClick={() => setQty(l.p, 0)}><X size={14} aria-hidden /></button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {lines.length > 0 && (
              <div className="mt-4 space-y-3 border-t border-ink-700 pt-3">
                <Field label="Customer name (optional)"><input className={inputCls} value={name} maxLength={120} onChange={(e) => { setName(e.target.value); key.current = null; }} /></Field>
                <div className="flex justify-between text-sm"><span>Total</span><span className="text-lg">{formatPaise(total)}</span></div>
                {err && <p role="alert" className="text-sm text-redx">{err}</p>}
                <Button variant="primary" className="w-full" disabled={placing} onClick={() => void checkout()}>{placing ? 'Placing…' : err ? 'Retry checkout' : 'Place order'}</Button>
              </div>
            )}
          </Card>
        </aside>
      </div>

      {detail && (
        <div className="fixed inset-0 z-30 flex justify-end bg-black/50" onClick={() => setDetail(null)}>
          <div role="dialog" aria-modal="true" aria-label={detail.name} className="h-full w-full max-w-sm overflow-y-auto border-l border-ink-700 bg-ink-900 p-6" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-lg">{detail.name}</h2>
              <button aria-label="Close" onClick={() => setDetail(null)} className="text-fog-500 hover:text-fog-100"><X size={18} aria-hidden /></button>
            </div>
            <p className="mt-1 text-sm text-fog-500">{detail.category} · {detail.sku}</p>
            <p className="mt-4 text-2xl">{formatPaise(detail.price_paise)}<span className="text-sm text-fog-500"> per {detail.unit}</span></p>
            <p className="mt-2 text-sm text-fog-300">{detail.description || 'No description.'}</p>
            <p className="mt-4 text-sm">In stock: {formatQty(detail.stock_milli, detail.unit)} {detail.low_stock && <Badge tone="amber">Low stock</Badge>}</p>
            {detail.aliases.length > 0 && <p className="mt-2 text-xs text-fog-500">Also known as: {detail.aliases.join(', ')}</p>}
            {detail.stock_milli > 0 && <div className="mt-6">{stepper(detail)}</div>}
          </div>
        </div>
      )}
    </div>
  );
}
