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
      <div className={`k-trans flex items-center rounded-k-sm border ${cur ? 'border-glow/30 bg-glow/[0.06]' : 'border-white/10 bg-white/[0.03]'}`}>
        <Button variant="ghost" className="!min-h-[34px] !rounded-r-none !px-2.5" aria-label={`Remove ${step / 1000} ${p.unit} of ${p.name}`} disabled={cur === 0} onClick={() => setQty(p, cur - step)}><Minus size={14} aria-hidden /></Button>
        <span className={`k-num w-16 text-center text-sm ${cur ? 'text-fog-100' : 'text-fog-500'}`} aria-live="polite">{cur ? formatQty(cur, p.unit) : '0'}</span>
        <Button variant="ghost" className="!min-h-[34px] !rounded-l-none !px-2.5" aria-label={`Add ${step / 1000} ${p.unit} of ${p.name}`} disabled={cur + step > p.stock_milli} onClick={() => setQty(p, cur + step)}><Plus size={14} aria-hidden /></Button>
      </div>
    );
  };

  const chips: { name: string; count: number | null }[] = [{ name: '', count: null }, ...(cats.data?.items ?? [])];

  return (
    <div>
      <PageTitle title="Store" sub="Storefront for walk-in and online orders" />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <section className="k-panel min-w-0 overflow-hidden" aria-label="Catalogue">
          <div className="space-y-3 border-b border-white/[0.07] px-4 py-4 sm:px-5">
            <div className="relative">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fog-600" aria-hidden />
              <input aria-label="Search products" className={`${inputCls} pl-8`} placeholder="Search products" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Categories">
              {chips.map((c) => {
                const on = cat === c.name;
                return (
                  <button key={c.name || 'all'} aria-pressed={on} onClick={() => setCat(c.name)}
                    className={`k-trans rounded-full border px-3 py-1 text-xs ${on ? 'border-glow/50 bg-glow/10 text-glow-soft' : 'border-white/10 text-fog-300 hover:border-white/20 hover:text-fog-100'}`}>
                    {c.name || 'All'}{c.count != null && <span className={`k-num ml-1.5 ${on ? 'text-glow-soft/70' : 'text-fog-600'}`}>{c.count}</span>}
                  </button>
                );
              })}
            </div>
          </div>
          {prods.loading && <div className="p-4 sm:p-5"><SkeletonList /></div>}
          {prods.error && <div className="p-4 sm:p-5"><ErrorBox message={prods.message} onRetry={() => void prods.reload()} /></div>}
          {prods.data && prods.data.items.length === 0 && <div className="p-4 sm:p-5"><Empty title="No products match" hint="Clear the search or pick another category." /></div>}
          <ul className="k-rows">
            {prods.data?.items.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-4 py-3 sm:px-5">
                <button className="k-trans group min-w-0 flex-1 rounded text-left" onClick={() => setDetail(p)} aria-label={`Details for ${p.name}`}>
                  <span className="block text-sm text-fog-100 group-hover:text-glow-soft">{p.name}</span>
                  <span className="block text-xs text-fog-500"><span className="k-num text-fog-300">{formatPaise(p.price_paise)}</span> per {p.unit} · {p.category}</span>
                </button>
                <span className="flex items-center gap-2.5">
                  {p.stock_milli <= 0 ? <Badge tone="red">Out of stock</Badge> : <>{p.low_stock && <Badge tone="amber">Low stock</Badge>}{stepper(p)}</>}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <aside aria-label="Cart">
          <Card className="lg:sticky lg:top-6">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-fog-200"><ShoppingBasket size={16} aria-hidden className="text-fog-500" /> Cart{lines.length > 0 && <span className="k-num font-normal text-fog-500">{lines.length}</span>}</h2>
            {done && (
              <div role="status" className="mb-3 rounded-k-sm border border-okx/30 bg-okx/[0.08] p-3 text-sm text-okx">
                <p className="flex items-center gap-2"><CheckCircle2 size={16} aria-hidden /> Order placed: {formatPaise(done.total_paise)}</p>
                <p className="mt-1 text-xs text-fog-500">Order {done.id}</p>
              </div>
            )}
            {lines.length === 0 ? <p className="k-inset px-4 py-6 text-center text-sm text-fog-500">Your cart is empty. Add products from the list.</p> : (
              <ul className="k-rows">
                {lines.map((l) => (
                  <li key={l.p.id} className="py-2.5 text-sm first:pt-0">
                    <div className="flex justify-between gap-2"><span className="min-w-0 text-fog-100">{l.p.name}</span><span className="k-num text-fog-100">{formatPaise(lineTotalPaise(l.milli, l.p.price_paise))}</span></div>
                    <div className="mt-1.5 flex items-center justify-between">{stepper(l.p)}
                      <button className="k-trans rounded p-1.5 text-fog-500 hover:bg-white/[0.05] hover:text-fog-100" aria-label={`Remove ${l.p.name} from cart`} onClick={() => setQty(l.p, 0)}><X size={14} aria-hidden /></button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {lines.length > 0 && (
              <div className="mt-3 space-y-3 border-t border-white/[0.07] pt-3">
                <Field label="Customer name (optional)"><input className={inputCls} value={name} maxLength={120} onChange={(e) => { setName(e.target.value); key.current = null; }} /></Field>
                <div className="flex items-baseline justify-between text-sm"><span className="k-label">Total</span><span className="k-num text-xl font-semibold text-fog-100">{formatPaise(total)}</span></div>
                {err && <p role="alert" className="text-sm text-redx">{err}</p>}
                <Button variant="primary" className="w-full" disabled={placing} onClick={() => void checkout()}>{placing ? 'Placing…' : err ? 'Retry checkout' : 'Place order'}</Button>
              </div>
            )}
          </Card>
        </aside>
      </div>

      {detail && (
        <div className="fixed inset-0 z-30 flex justify-end bg-black/50" onClick={() => setDetail(null)}>
          <div role="dialog" aria-modal="true" aria-label={detail.name} className="k-pop h-full w-full max-w-sm overflow-y-auto !rounded-none p-6" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-lg font-semibold text-fog-100">{detail.name}</h2>
              <button aria-label="Close" onClick={() => setDetail(null)} className="k-trans rounded p-1 text-fog-500 hover:text-fog-100"><X size={18} aria-hidden /></button>
            </div>
            <p className="mt-1 text-sm text-fog-500">{detail.category} · {detail.sku}</p>
            <p className="k-num mt-5 text-2xl font-semibold text-fog-100">{formatPaise(detail.price_paise)}<span className="text-sm font-normal text-fog-500"> per {detail.unit}</span></p>
            <p className="mt-3 text-sm leading-relaxed text-fog-300">{detail.description || 'No description.'}</p>
            <p className="mt-5 flex items-center gap-2 border-t border-white/[0.07] pt-4 text-sm text-fog-300">In stock: <span className="k-num text-fog-100">{formatQty(detail.stock_milli, detail.unit)}</span> {detail.low_stock && <Badge tone="amber">Low stock</Badge>}</p>
            {detail.aliases.length > 0 && <p className="mt-2 text-xs text-fog-500">Also known as: {detail.aliases.join(', ')}</p>}
            {detail.stock_milli > 0 && <div className="mt-6 inline-block">{stepper(detail)}</div>}
          </div>
        </div>
      )}
    </div>
  );
}
