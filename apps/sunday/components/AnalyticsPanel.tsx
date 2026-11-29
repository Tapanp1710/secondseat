'use client';
import { useState } from 'react';
import { EvidenceChips } from '@/components/EvidenceChips';
import { Card, ErrorBox, Skeleton, useAsync } from '@/components/ui';
import { apiV2 } from '@/lib/api';
import {
  barPct, compactRupees, dayParts, daysText, hourText, niceMax, num, pct, plural, qty, rupees, sentenceCase, signedPct,
  signedRupees, stampText,
} from '@/lib/display';
import { normalizeAnalytics, rowFacts, rowLabel, type Evidence, type NormSection } from '@/lib/sunday';

// ---------- shared presentational pieces (also used by the dashboard and Ask) ----------

export type Bar = { key: string; label: string; sub?: string; value: number; valueText: string; srText: string };

/** A bar chart in plain HTML: zero baseline, one rounded axis maximum with labelled gridlines, optional value labels, and a
 * visually hidden table with the exact figures as the text alternative. */
export function BarChart({ bars, caption, axis = compactRupees, showValues = true, height = 'h-44' }: {
  bars: Bar[]; caption: string; axis?: (v: number) => string; showValues?: boolean; height?: string;
}) {
  const max = niceMax(Math.max(0, ...bars.map((b) => b.value)));
  const dense = bars.length > 8;
  const gap = dense ? 'gap-[3px] sm:gap-1.5' : 'gap-2 sm:gap-3';
  return (
    <figure className="min-w-0">
      <div className="flex gap-2" aria-hidden>
        <div className={`relative w-9 shrink-0 ${height}`}>
          {[1, 0.5, 0].map((f) => (
            <span key={f} className="k-num absolute right-0 -translate-y-1/2 text-[10px] leading-none text-fog-600" style={{ top: `${(1 - f) * 100}%` }}>{axis(max * f)}</span>
          ))}
        </div>
        <div className={`relative min-w-0 flex-1 ${height}`}>
          {[0, 0.5].map((f) => <div key={f} className="absolute inset-x-0 border-t border-dashed border-white/[0.06]" style={{ top: `${f * 100}%` }} />)}
          <div className="absolute inset-x-0 bottom-0 border-t border-white/[0.14]" />
          <div className={`absolute inset-0 flex items-end ${gap}`}>
            {bars.map((b) => {
              const h = barPct(b.value, max);
              return (
                <div key={b.key} className="relative h-full min-w-0 flex-1" title={b.srText}>
                  <div className="absolute inset-x-0 bottom-0 rounded-t-[3px] bg-gradient-to-t from-glow/50 to-glow/90" style={{ height: `${h}%` }} />
                  {showValues && b.value > 0 && (
                    <span className={`k-num absolute inset-x-0 whitespace-nowrap text-center text-[10px] leading-none text-fog-300 sm:text-[11px] ${dense ? 'hidden lg:block' : ''}`} style={{ bottom: `calc(${h}% + 4px)` }}>{b.valueText}</span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
      <div className={`ml-11 mt-2 flex ${gap}`} aria-hidden>
        {bars.map((b) => (
          <div key={b.key} className="min-w-0 flex-1 text-center leading-tight">
            <span className={`block whitespace-nowrap text-[10px] text-fog-300 sm:text-[11px] ${dense ? 'flex justify-center overflow-visible' : 'truncate'}`}>{b.label || ' '}</span>
            {b.sub && <span className="block truncate text-[10px] text-fog-600">{b.sub}</span>}
          </div>
        ))}
      </div>
      <table className="sr-only">
        <caption>{caption}</caption>
        <tbody>{bars.map((b) => <tr key={b.key}><td>{b.srText}</td></tr>)}</tbody>
      </table>
    </figure>
  );
}

export type Col = { header: string; right?: boolean };
/** A table with headers on wider screens; on phones each row becomes a stacked block (label left, value right). */
export function DataTable({ caption, cols, rows, footer }: { caption: string; cols: Col[]; rows: { key: string | number; cells: React.ReactNode[] }[]; footer?: React.ReactNode }) {
  return (
    <div className="min-w-0">
      {/* wide tables scroll inside their panel on tablets instead of widening the page; phones stack rows instead */}
      <div className="overflow-x-auto sm:[scrollbar-width:thin]">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="max-sm:sr-only">
          <tr className="border-b border-white/[0.08]">
            {cols.map((c, i) => <th key={c.header} scope="col" className={`k-label whitespace-nowrap pb-2 font-medium ${c.right ? 'text-right' : 'text-left'} ${i ? 'pl-3' : 'pr-3'}`}>{c.header}</th>)}
          </tr>
        </thead>
        <tbody className="k-rows">
          {rows.map((r) => (
            <tr key={r.key} className="max-sm:grid max-sm:grid-cols-2 max-sm:gap-x-5 max-sm:py-2.5">
              {r.cells.map((cell, i) => i === 0 ? (
                <th key={i} scope="row" className="py-2.5 pr-3 text-left align-top font-medium text-fog-100 max-sm:col-span-2 max-sm:py-0 max-sm:pb-1">{cell}</th>
              ) : (
                <td key={i} data-label={cols[i]?.header} className={`py-2.5 pl-3 align-top text-fog-200 max-sm:flex max-sm:min-w-0 max-sm:justify-between max-sm:gap-2 max-sm:py-0.5 max-sm:text-xs max-sm:pl-0 max-sm:text-right max-sm:before:text-left max-sm:before:text-fog-500 max-sm:before:content-[attr(data-label)] ${cols[i]?.right ? 'k-num whitespace-nowrap text-right' : 'text-left'}`}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      {footer}
    </div>
  );
}

/** A labelled figure inside a panel (no surface of its own). Use inside a <dl>. */
export function Figure({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: 'amber' | 'green' }) {
  return (
    <div className="min-w-0">
      <dt className="k-label">{label}</dt>
      <dd className={`k-num mt-1 text-lg font-semibold tracking-tight ${tone === 'amber' ? 'text-amberx' : tone === 'green' ? 'text-okx' : 'text-fog-100'}`}>{value}</dd>
      {hint && <dd className="k-num text-xs text-fog-500">{hint}</dd>}
    </div>
  );
}

function Block({ title, meta, children, className = '' }: { title: string; meta?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={`min-w-0 ${className}`}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h3 className="text-sm font-semibold text-fog-100">{title}</h3>
        {meta && <span className="text-xs text-fog-500">{meta}</span>}
      </div>
      {children}
    </div>
  );
}

const Quiet = ({ children }: { children: React.ReactNode }) => <p className="text-sm text-fog-500">{children}</p>;
const Dim = ({ children }: { children: React.ReactNode }) => <span className="text-fog-500">{children}</span>;

// ---------- the Kaira API's analytics shape ----------

type Row = Record<string, unknown>;
const isObj = (v: unknown): v is Row => !!v && typeof v === 'object' && !Array.isArray(v);
const obj = (v: unknown): Row => (isObj(v) ? v : {});
const arr = (v: unknown): Row[] => (Array.isArray(v) ? v.filter(isObj) : []);
const str = (v: unknown) => (typeof v === 'string' ? v : typeof v === 'number' ? String(v) : '');
const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : 0);
const toEv = (v: unknown): Evidence[] => arr(v).filter((e) => typeof e.type === 'string' && (typeof e.id === 'string' || typeof e.id === 'number'))
  .map((e) => ({ type: String(e.type), id: e.id as string | number, label: typeof e.label === 'string' ? e.label : undefined }));
/** First evidence reference of each row, at most `max` (rows carry their own lists). */
const rowsEv = (rows: Row[], max = 6): Evidence[] => rows.map((r) => toEv(r.evidence)[0]).filter(Boolean).slice(0, max);
const changeCell = (v: unknown, none = 'no earlier sales') => signedPct(v) ?? <Dim>{none}</Dim>;
const unitShort = (u: unknown) => (u === 'piece' ? 'pc' : str(u));

type Note = { title: string; rule?: string; evidence?: Evidence[] };
const BN_KINDS: [string, string][] = [['ageing', 'Ageing'], ['expired', 'Expired'], ['deferred_repeatedly', 'Deferred repeatedly'], ['needs_clarification', 'Needs clarification'], ['stale_last_30_days', 'Marked stale (30 days)']];

function KairaAnalytics({ raw, days }: { raw: Row; days: number }) {
  const [allProducts, setAllProducts] = useState(false);
  const sm = obj(raw.summary), st = obj(raw.sales_trend), pp = obj(raw.product_performance), so = obj(raw.stock_outs);
  const pr = obj(raw.pricing), dp = obj(raw.demand_patterns), np = obj(raw.negotiation_patterns), bn = obj(raw.bottlenecks);
  const hc = obj(raw.historical_comparison), ur = obj(so.unavailable_requests);
  const tw = obj(st.this_week), lw = obj(st.last_week), cur = obj(hc.current), prev = obj(hc.previous);
  const headline = Array.isArray(sm.headline) ? sm.headline.filter((x): x is string => typeof x === 'string') : typeof sm.headline === 'string' ? [sm.headline] : [];
  const daily = arr(st.daily), drivers = arr(st.drivers), best = arr(pp.best_sellers), slow = arr(pp.slow_moving), items = arr(pp.items);
  const outNow = arr(so.currently_out_of_stock), outLedger = arr(so.ledger_stock_outs), reqBy = arr(ur.by_product), reqUnknown = arr(ur.unidentified);
  const reorder = arr(raw.reorder), anomalies = arr(pr.anomalies), discounting = arr(pr.repeated_discounting);
  const weekday = arr(dp.by_weekday), byHour = arr(dp.by_hour), negByProduct = arr(np.by_product), outcomes = obj(np.outcomes);
  const bnRows = BN_KINDS.flatMap(([k, label]) => arr(bn[k]).map((r) => ({ r, label })));

  // the API lists only hours that had completed orders; hours between the first and last of them had none
  const hourNums = byHour.map((h) => n(h.hour));
  const h0 = hourNums.length ? Math.min(...hourNums) : 0;
  const hours = hourNums.length ? Array.from({ length: Math.max(...hourNums) - h0 + 1 }, (_, i) => h0 + i) : [];

  const notes: Note[] = [
    { title: 'Sales trend', rule: str(st.rule), evidence: drivers.length ? rowsEv(drivers) : toEv(st.evidence).slice(0, 6) },
    { title: 'Compared with the previous period', rule: str(hc.rule) },
    { title: 'Best sellers', rule: str(best[0]?.rule), evidence: rowsEv(best) },
    { title: 'Product performance', rule: str(pp.rule), evidence: rowsEv([...slow, ...items]) },
    { title: 'Stock-outs', rule: str(so.rule), evidence: rowsEv([...outNow, ...outLedger]) },
    { title: 'Requested but not available', rule: str(reqBy[0]?.rule || reqUnknown[0]?.rule), evidence: rowsEv([...reqBy, ...reqUnknown]) },
    { title: 'Reorder', rule: str(reorder[0]?.rule), evidence: rowsEv(reorder) },
    { title: 'Pricing anomalies', rule: str(pr.rule), evidence: rowsEv(anomalies) },
    { title: 'Repeated discounting', rule: str(discounting[0]?.rule), evidence: rowsEv(discounting) },
    { title: 'Demand patterns', rule: str(dp.rule) },
    { title: 'Negotiation patterns', rule: [str(np.rule), str(negByProduct[0]?.rule)].filter(Boolean).join('; '), evidence: rowsEv(negByProduct) },
    { title: 'Bottlenecks', rule: str(bn.rule), evidence: rowsEv(bnRows.map((b) => b.r)) },
  ].filter((x) => x.rule || x.evidence?.length);

  const shown = allProducts ? items : items.slice(0, 8);
  const ord = (k: string) => n(outcomes[k]);
  const dense = daily.length > 8;

  return (
    <div className="divide-y divide-white/[0.07] [&>*]:py-7 [&>*:first-child]:pt-0 [&>*:last-child]:pb-0">
      <Block title="Summary">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-5">
          <Figure label="Revenue" value={rupees(sm.revenue_paise)} />
          <Figure label="Orders" value={num(sm.orders)} />
          <Figure label="Open decisions" value={num(sm.open_decisions)} tone={n(sm.open_decisions) > 0 ? 'amber' : undefined} />
          <Figure label="To reorder" value={num(sm.reorder_count)} />
          <Figure label="Low stock" value={num(sm.low_stock_count)} hint="products" />
        </dl>
        {headline.length > 0 && (
          <ul className="mt-5 space-y-1.5 text-sm text-fog-200">
            {headline.map((h, i) => <li key={i} className="flex gap-2.5"><span aria-hidden className="mt-[0.6em] h-1 w-1 shrink-0 rounded-full bg-fog-500" /><span className="min-w-0">{h}</span></li>)}
          </ul>
        )}
      </Block>

      <Block title="Sales trend" meta="This week = the last 7 days, including today">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          <Figure label="This week" value={rupees(tw.revenue_paise)} hint={typeof tw.orders === 'number' ? plural(tw.orders, 'order') : undefined} />
          <Figure label="Last week" value={rupees(lw.revenue_paise)} hint={typeof lw.orders === 'number' ? plural(lw.orders, 'order') : undefined} />
          <Figure label="Change vs last week" value={signedPct(st.change_pct) ?? '—'} hint={signedRupees(st.change_paise) ?? undefined} />
          <Figure label="Days with sales" value={typeof st.days_with_sales_this_week === 'number' ? `${st.days_with_sales_this_week} of 7` : '—'} hint="this week" />
        </dl>
        {daily.length > 0 && (
          <div className="mt-7">
            <p className="mb-4 text-xs text-fog-500">Revenue by day, {dayParts(str(daily[0].day)).date} to {dayParts(str(daily[daily.length - 1].day)).date}</p>
            <BarChart caption="Revenue by day" bars={daily.map((d) => {
              const p = dayParts(str(d.day));
              return { key: str(d.day), label: dense ? p.date.split(' ')[0] : p.date, sub: dense ? p.weekday.slice(0, 2) : p.weekday, value: n(d.revenue_paise), valueText: compactRupees(n(d.revenue_paise)), srText: `${p.full}: ${rupees(d.revenue_paise)} from ${plural(n(d.orders), 'order')}` };
            })} />
          </div>
        )}
        {drivers.length > 0 && (
          <div className="mt-7">
            <p className="mb-2 text-xs text-fog-500">Largest product changes, this week vs last week</p>
            <DataTable caption="Largest product changes, this week vs last week" cols={[{ header: 'Product' }, { header: 'Last week', right: true }, { header: 'This week', right: true }, { header: 'Change', right: true }]}
              rows={drivers.map((d, i) => ({ key: str(d.product_id) || i, cells: [str(d.name), rupees(d.last_week_paise), rupees(d.this_week_paise), signedRupees(d.change_paise) ?? '—'] }))} />
          </div>
        )}
      </Block>

      {Object.keys(cur).length > 0 && (
        <Block title="Compared with the previous period" meta={`Last ${days} days vs the ${days} days before`}>
          <DataTable caption="This period compared with the previous period" cols={[{ header: 'Measure' }, { header: `Last ${days} days`, right: true }, { header: `Previous ${days} days`, right: true }, { header: 'Change', right: true }]}
            rows={[
              { key: 'rev', cells: ['Revenue', rupees(cur.revenue_paise), rupees(prev.revenue_paise), changeCell(hc.revenue_change_pct)] },
              { key: 'ord', cells: ['Orders', num(cur.orders), num(prev.orders), changeCell(hc.orders_change_pct)] },
              { key: 'avg', cells: ['Average order', rupees(cur.avg_order_paise), rupees(prev.avg_order_paise), <Dim key="x">—</Dim>] },
              { key: 'units', cells: ['Units sold (all units)', qty(cur.units_milli, ''), qty(prev.units_milli, ''), <Dim key="x">—</Dim>] },
            ]} />
        </Block>
      )}

      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Block title="Best sellers" meta="by revenue">
          {best.length === 0 ? <Quiet>No sales in this window.</Quiet> : (
            <DataTable caption="Best sellers" cols={[{ header: 'Product' }, { header: 'Sold', right: true }, { header: 'Orders', right: true }, { header: 'Revenue', right: true }]}
              rows={best.map((p, i) => ({ key: str(p.product_id) || i, cells: [
                <span key="n"><span className="k-num mr-2.5 text-fog-600">{i + 1}</span>{str(p.name)}</span>,
                qty(p.sold_milli, p.unit), num(p.orders), rupees(p.revenue_paise),
              ] }))} />
          )}
        </Block>
        <Block title="Slow movers" meta="in stock, few or no sales">
          {slow.length === 0 ? <Quiet>No slow movers in this window.</Quiet> : (
            <ul className="k-rows text-sm">
              {slow.map((p, i) => (
                <li key={str(p.product_id) || i} className="flex items-baseline justify-between gap-3 py-2.5">
                  <span className="min-w-0 text-fog-100">{str(p.name)}</span>
                  <span className="k-num shrink-0 text-fog-300">{qty(p.stock_milli, p.unit)} in stock{typeof p.sold_milli === 'number' ? ` · ${qty(p.sold_milli, p.unit)} sold` : ''}</span>
                </li>
              ))}
            </ul>
          )}
        </Block>
      </div>

      {items.length > 0 && (
        <Block title="Product performance" meta={`${plural(items.length, 'product')} · ${rupees(pp.total_revenue_paise)} in total`}>
          <DataTable caption="Product performance" cols={[{ header: 'Product' }, { header: 'Sold', right: true }, { header: 'Revenue', right: true }, { header: 'Share', right: true }, { header: 'vs previous', right: true }, { header: 'Stock', right: true }, { header: 'Cover', right: true }, { header: 'Last sale', right: true }]}
            rows={shown.map((p, i) => ({ key: str(p.product_id) || i, cells: [
              <span key="n" className="block min-w-0">
                <span className="block">{str(p.name)}</span>
                <span className="block text-xs font-normal text-fog-500">{[str(p.category), typeof p.price_paise === 'number' ? `${rupees(p.price_paise)}/${unitShort(p.unit)}` : '', typeof p.orders === 'number' ? plural(p.orders, 'order') : ''].filter(Boolean).join(' · ')}</span>
              </span>,
              qty(p.sold_milli, p.unit), rupees(p.revenue_paise), pct(p.share_pct) ?? '—', changeCell(p.change_pct, 'new'),
              qty(p.stock_milli, p.unit), daysText(p.days_of_cover) ?? '—', p.last_sale ? stampText(p.last_sale) : <Dim key="x">none</Dim>,
            ] }))}
            footer={items.length > 8 && (
              <button type="button" onClick={() => setAllProducts((v) => !v)} aria-expanded={allProducts}
                className="k-trans -ml-2 mt-3 rounded-k-sm px-2 py-1 text-xs text-glow-soft hover:bg-white/[0.05]">
                {allProducts ? 'Show the top 8' : `Show all ${items.length} products`}
              </button>
            )} />
        </Block>
      )}

      {(weekday.length > 0 || hours.length > 0) && (
        <Block title="Demand patterns" meta={[dp.peak_weekday ? `Busiest day: ${str(dp.peak_weekday)}` : '', typeof dp.peak_hour === 'number' ? `busiest hour: ${hourText(dp.peak_hour)}` : ''].filter(Boolean).join(' · ')}>
          <div className="grid gap-x-12 gap-y-8 lg:grid-cols-2">
            {weekday.length > 0 && (
              <div className="min-w-0">
                <p className="mb-4 text-xs text-fog-500">Revenue by weekday, with the number of orders below each day</p>
                <BarChart caption="Revenue by weekday" height="h-36" bars={weekday.map((w) => ({
                  key: str(w.weekday), label: str(w.label || w.weekday), sub: num(w.orders), value: n(w.revenue_paise), valueText: compactRupees(n(w.revenue_paise)),
                  srText: `${str(w.weekday)}: ${rupees(w.revenue_paise)} from ${plural(n(w.orders), 'order')}`,
                }))} />
              </div>
            )}
            {hours.length > 0 && (
              <div className="min-w-0">
                <p className="mb-4 text-xs text-fog-500">Orders by hour of day</p>
                <BarChart caption="Orders by hour of day" height="h-36" axis={(v) => String(Math.round(v))} bars={hours.map((h) => {
                  const r = byHour.find((x) => n(x.hour) === h);
                  const o = r ? n(r.orders) : 0;
                  return { key: String(h), label: h % 3 === 0 ? String(h).padStart(2, '0') : '', value: o, valueText: String(o), srText: `${hourText(h)}: ${plural(o, 'order')}${r ? `, ${rupees(r.revenue_paise)}` : ''}` };
                })} />
              </div>
            )}
          </div>
        </Block>
      )}

      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-2">
        <Block title="Negotiation patterns" meta={typeof np.total === 'number' ? plural(np.total, 'negotiation') : undefined}>
          <dl className="grid grid-cols-3 gap-x-6 gap-y-4">
            <Figure label="Agreed" value={pct(np.agreed_pct) ?? '—'} hint={`${ord('agreed')} of ${num(np.total)}`} />
            <Figure label="Walked away" value={pct(np.walked_away_pct) ?? '—'} hint={`${ord('walked_away')} of ${num(np.total)}`} />
            <Figure label="Still open" value={num(outcomes.open)} />
          </dl>
          {Object.keys(outcomes).length > 0 && (
            <p className="mt-3 text-xs leading-relaxed text-fog-500">
              All outcomes: {Object.entries(outcomes).map(([k, v]) => `${k.replace(/_/g, ' ')} ${num(v)}`).join(', ')}.
              {np.customers_identified === false ? ' Customers are not identified, so there is no per-customer view.' : ''}
            </p>
          )}
          {negByProduct.length > 0 && (
            <div className="mt-4">
              <DataTable caption="Negotiations by product" cols={[{ header: 'Product' }, { header: 'Talks', right: true }, { header: 'Agreed', right: true }, { header: 'Walked', right: true }, { header: 'Avg discount', right: true }]}
                rows={negByProduct.map((p, i) => ({ key: str(p.product_id) || i, cells: [str(p.name), num(p.negotiations), num(p.agreed), num(p.walked_away), pct(p.avg_discount_pct) ?? <Dim key="x">none agreed</Dim>] }))} />
            </div>
          )}
        </Block>
        <div className="space-y-8">
          <Block title="Pricing anomalies" meta={typeof pr.threshold_pct === 'number' ? `${pr.threshold_pct}% or more from the list price` : undefined}>
            {anomalies.length === 0 ? <Quiet>No price was outside the threshold.</Quiet> : (
              <DataTable caption="Pricing anomalies" cols={[{ header: 'Product' }, { header: 'Price', right: true }, { header: 'List', right: true }, { header: 'Difference', right: true }]}
                rows={anomalies.slice(0, 8).map((a, i) => ({ key: i, cells: [
                  <span key="n" className="block">{str(a.name)}<span className="block text-xs font-normal text-fog-500">{[sentenceCase(str(a.kind).replace(/_/g, ' ')), str(a.status), stampText(a.at)].filter((x) => x && x !== '—').join(' · ')}</span></span>,
                  rupees(a.unit_price_paise), rupees(a.list_price_paise), signedPct(a.deviation_pct) ?? '—',
                ] }))}
                footer={anomalies.length > 8 && <p className="mt-2 text-xs text-fog-500">Showing the latest 8 of {anomalies.length}.</p>} />
            )}
          </Block>
          <Block title="Repeated discounting">
            {discounting.length === 0 ? <Quiet>No product was sold below list price repeatedly.</Quiet> : (
              <ul className="k-rows text-sm">
                {discounting.map((d, i) => (
                  <li key={str(d.product_id) || i} className="flex items-baseline justify-between gap-3 py-2.5">
                    <span className="text-fog-100">{str(d.name)}</span><span className="k-num text-fog-300">below list price {plural(n(d.times), 'time')}</span>
                  </li>
                ))}
              </ul>
            )}
          </Block>
        </div>
      </div>

      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-2">
        <div className="space-y-8">
          <Block title="Stock-outs">
            {outNow.length + outLedger.length === 0 ? <Quiet>Nothing ran out in this window.</Quiet> : (
              <ul className="k-rows text-sm">
                {outNow.map((p, i) => <li key={`now-${i}`} className="flex justify-between gap-3 py-2.5"><span className="text-fog-100">{str(p.name)}</span><span className="text-redx">Out of stock now</span></li>)}
                {outLedger.map((p, i) => <li key={`l-${i}`} className="flex justify-between gap-3 py-2.5"><span className="text-fog-100">{str(p.name)}</span><span className="k-num text-fog-300">ran out {stampText(p.at)}</span></li>)}
              </ul>
            )}
          </Block>
          <Block title="Requested but not available" meta={typeof ur.total_requests === 'number' ? plural(ur.total_requests, 'request') : undefined}>
            {reqBy.length + reqUnknown.length === 0 ? <Quiet>No customer asked for something you did not have.</Quiet> : (
              <ul className="k-rows text-sm">
                {reqBy.map((p, i) => <li key={`p-${i}`} className="flex justify-between gap-3 py-2.5"><span className="text-fog-100">{str(p.name)}</span><span className="k-num text-fog-300">{plural(n(p.requests), 'request')}</span></li>)}
                {reqUnknown.map((u, i) => <li key={`u-${i}`} className="flex justify-between gap-3 py-2.5"><span className="text-fog-300">Product not identified</span><span className="k-num text-fog-300">{stampText(u.at)}</span></li>)}
              </ul>
            )}
          </Block>
        </div>
        <Block title="Reorder">
          {reorder.length === 0 ? <Quiet>Nothing needs reordering.</Quiet> : (
            <ul className="k-rows text-sm">
              {reorder.map((r, i) => (
                <li key={str(r.product_id) || i} className="py-2.5">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-fog-100">{str(r.name)}</span>
                    <span className="k-num text-amberx">order {qty(r.suggested_qty_milli, r.unit)}</span>
                  </div>
                  <p className="k-num mt-0.5 text-xs text-fog-500">
                    {qty(r.stock_milli, r.unit)} in stock · low-stock level {qty(r.low_stock_milli, r.unit)} · sells {qty(r.daily_rate_milli, r.unit)}/day{daysText(r.days_of_cover) ? ` · ${daysText(r.days_of_cover)} left` : ''}
                  </p>
                  {isObj(r.reorder) && typeof r.reorder.explanation === 'string' && (
                    <details className="mt-1 text-xs text-fog-500"><summary className="cursor-pointer text-fog-300 hover:text-fog-100">How this is calculated</summary><p className="mt-1.5 leading-relaxed">{r.reorder.explanation}</p></details>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Block>
      </div>

      <Block title="Bottlenecks" meta={typeof bn.open_decisions === 'number' ? plural(bn.open_decisions, 'open decision') : undefined}>
        {bnRows.length === 0 ? <Quiet>No decision is stuck.</Quiet> : (
          <ul className="k-rows text-sm">
            {bnRows.map(({ r, label }, i) => (
              <li key={`${label}-${str(r.decision_id)}-${i}`} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-2.5">
                <span className="min-w-0 text-fog-100">{str(r.name)} <span className="text-xs text-fog-500">decision {str(r.decision_id)}</span></span>
                <span className="k-num text-xs text-fog-300">
                  {[label, typeof r.age_hours === 'number' ? `${r.age_hours} h old` : '', typeof r.deferrals === 'number' && r.deferrals > 0 ? plural(r.deferrals, 'deferral') : '',
                    typeof r.total_paise === 'number' ? rupees(r.total_paise) : '', r.reason ? `reason: ${str(r.reason)}` : '', r.at ? stampText(r.at) : ''].filter(Boolean).join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Block>

      {notes.length > 0 && <HowCalculated notes={notes} />}
    </div>
  );
}

function HowCalculated({ notes }: { notes: Note[] }) {
  return (
    <details className="text-sm">
      <summary className="k-trans cursor-pointer select-none text-fog-300 hover:text-fog-100">How this is calculated, and the records behind it</summary>
      <dl className="mt-4 grid gap-x-10 gap-y-5 lg:grid-cols-2">
        {notes.map((x) => (
          <div key={x.title} className="min-w-0">
            <dt className="text-xs font-medium text-fog-200">{x.title}</dt>
            {x.rule && <dd className="mt-0.5 text-xs leading-relaxed text-fog-500">{sentenceCase(x.rule)}</dd>}
            {x.evidence && x.evidence.length > 0 && <dd className="mt-2"><EvidenceChips items={x.evidence} /></dd>}
          </div>
        ))}
      </dl>
    </details>
  );
}

// ---------- any other shape: generic, still labelled for people ----------

function GenericSection({ s }: { s: NormSection }) {
  return (
    <Block title={s.title}>
      {s.lines.length > 0 && <ul className="mb-3 space-y-1 text-sm text-fog-200">{s.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>}
      {s.facts.length > 0 && (
        <dl className="mb-3 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">{s.facts.map(([k, v]) => <Figure key={k} label={sentenceCase(k)} value={v} />)}</dl>
      )}
      {s.rows.length > 0 && (
        <ul className="k-rows text-sm">
          {s.rows.slice(0, 8).map((r, i) => (
            <li key={i} className="py-2">
              <span className="text-fog-100">{rowLabel(r) || `Item ${i + 1}`}</span>
              <span className="mt-0.5 block text-xs text-fog-500">{rowFacts(r).slice(0, 4).map(([k, v]) => `${sentenceCase(k)}: ${v}`).join(' · ')}</span>
            </li>
          ))}
        </ul>
      )}
      {s.evidence.length > 0 && <div className="mt-2"><EvidenceChips items={s.evidence} /></div>}
      {s.rule && <p className="mt-2 text-xs text-fog-500">{sentenceCase(s.rule)}</p>}
    </Block>
  );
}

export function AnalyticsPanel({ biz }: { biz: string }) {
  const [days, setDays] = useState<7 | 14 | 30>(14);
  const q = useAsync(() => apiV2.analytics(biz, days), [biz, days]);
  const raw = isObj(q.data) ? q.data : null;
  const kairaShape = !!raw && !isObj(raw.sections) && isObj(raw.product_performance) && isObj(raw.sales_trend);
  const generic = raw && !kairaShape ? normalizeAnalytics(raw) : null;
  const dataLabel = raw && typeof raw.data_label === 'string' ? raw.data_label : null;
  return (
    <Card className="sm:p-6">
      <section aria-labelledby="an-h">
        <div className="mb-7 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id="an-h" className="text-base font-semibold text-fog-100">Analytics</h2>
            <p className="mt-0.5 text-xs text-fog-500">
              Last {days} days
              {dataLabel === 'synthetic_demo' && <> · <span data-testid="analytics-label">Illustrative: synthetic demo data</span></>}
            </p>
          </div>
          <div role="group" aria-label="Time window" className="inline-flex rounded-k-sm border border-white/[0.08] bg-black/20 p-0.5">
            {([7, 14, 30] as const).map((d) => (
              <button key={d} type="button" aria-pressed={days === d} onClick={() => setDays(d)}
                className={`k-trans min-h-[32px] rounded-[8px] px-3 text-xs ${days === d ? 'bg-white/[0.09] font-medium text-fog-100 shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]' : 'text-fog-500 hover:text-fog-200'}`}>{d} days</button>
            ))}
          </div>
        </div>
        <div aria-live="polite" aria-busy={q.loading}>
          {q.loading && !raw && <div className="space-y-3"><Skeleton className="h-16" /><Skeleton className="h-40" /></div>}
          {q.error && <ErrorBox message={q.message} onRetry={() => void q.reload()} />}
          {raw && (
            <div className={`k-trans ${q.loading ? 'opacity-50' : ''}`}>
              {kairaShape ? <KairaAnalytics raw={raw} days={typeof raw.days === 'number' ? raw.days : days} />
                : !generic || generic.sections.length === 0 ? <Quiet>No analytics available for this window yet.</Quiet> : (
                  <div className="divide-y divide-white/[0.07] [&>*]:py-6 [&>*:first-child]:pt-0">{generic.sections.map((s) => <GenericSection key={s.key} s={s} />)}</div>
                )}
            </div>
          )}
        </div>
      </section>
    </Card>
  );
}
