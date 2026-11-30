// Groups repeated analytics rows so a product that shows up many times is one line with a count, not many identical lines.
// Pure functions over the API's rows; nothing is invented, only counted, ranged and sorted.

type Row = Record<string, unknown>;
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const text = (v: unknown) => (typeof v === 'string' ? v : typeof v === 'number' ? String(v) : '');
/** API stamps are 'YYYY-MM-DD HH24:MI', so the string maximum is the latest. */
const later = (a: string, b: string) => (b > a ? b : a);
const range = (xs: number[]) => (xs.length ? { min: Math.min(...xs), max: Math.max(...xs) } : null);

export type PriceGroup = {
  key: string; name: string; count: number;
  price: { min: number; max: number } | null; list: number | null; deviation: { min: number; max: number } | null;
  kinds: string[]; latestAt: string;
};

/** Pricing anomalies, one group per product: how many times, the price range seen, the list price, and the deviation range. */
export function groupPriceAnomalies(rows: Row[]): PriceGroup[] {
  const groups = new Map<string, { g: PriceGroup; prices: number[]; devs: number[]; listAt: string }>();
  for (const r of rows) {
    const name = text(r.name) || 'Unknown product';
    const key = text(r.product_id) || name;
    const at = text(r.at);
    let e = groups.get(key);
    if (!e) { e = { g: { key, name, count: 0, price: null, list: null, deviation: null, kinds: [], latestAt: '' }, prices: [], devs: [], listAt: '' }; groups.set(key, e); }
    e.g.count += 1;
    const p = num(r.unit_price_paise), d = num(r.deviation_pct), l = num(r.list_price_paise);
    if (p !== null) e.prices.push(p);
    if (d !== null) e.devs.push(d);
    if (l !== null && (e.g.list === null || at >= e.listAt)) { e.g.list = l; e.listAt = at; } // the most recent list price
    const k = text(r.kind);
    if (k && !e.g.kinds.includes(k)) e.g.kinds.push(k);
    e.g.latestAt = later(e.g.latestAt, at);
  }
  return [...groups.values()].map(({ g, prices, devs }) => ({ ...g, price: range(prices), deviation: range(devs) }))
    .sort((a, b) => b.count - a.count || Math.max(Math.abs(b.deviation?.min ?? 0), Math.abs(b.deviation?.max ?? 0)) - Math.max(Math.abs(a.deviation?.min ?? 0), Math.abs(a.deviation?.max ?? 0)) || a.name.localeCompare(b.name));
}

export type StuckGroup = {
  key: string; name: string; label: string; reason: string; count: number; decisionIds: string[];
  oldestHours: number | null; maxDeferrals: number | null; totalPaise: number | null; latestAt: string;
};

/** Bottleneck rows (already labelled by kind), one group per product, kind and reason. */
export function groupBottlenecks(rows: { r: Row; label: string }[]): StuckGroup[] {
  const groups = new Map<string, StuckGroup>();
  for (const { r, label } of rows) {
    const name = text(r.name) || 'Unknown product', reason = text(r.reason);
    const key = `${name}\u0000${label}\u0000${reason}`;
    let g = groups.get(key);
    if (!g) { g = { key, name, label, reason, count: 0, decisionIds: [], oldestHours: null, maxDeferrals: null, totalPaise: null, latestAt: '' }; groups.set(key, g); }
    g.count += 1;
    const id = text(r.decision_id);
    if (id) g.decisionIds.push(id);
    const age = num(r.age_hours), def = num(r.deferrals), tot = num(r.total_paise);
    if (age !== null) g.oldestHours = Math.max(g.oldestHours ?? 0, age);
    if (def !== null) g.maxDeferrals = Math.max(g.maxDeferrals ?? 0, def);
    if (tot !== null) g.totalPaise = (g.totalPaise ?? 0) + tot;
    g.latestAt = later(g.latestAt, text(r.at));
  }
  return [...groups.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
}

export type RequestGroup = { key: string; name: string; identified: boolean; count: number; latestAt: string };

/** Requested-but-unavailable: products with their request counts, then one line for requests with no product identified.
 * The API lists only a capped sample of unidentified requests, so their count comes from the total when it is given. */
export function groupUnavailable(byProduct: Row[], unidentified: Row[], totalRequests?: unknown): RequestGroup[] {
  const groups = new Map<string, RequestGroup>();
  for (const p of byProduct) {
    const name = text(p.name) || 'Unknown product';
    const key = text(p.product_id) || name;
    const g = groups.get(key) ?? { key, name, identified: true, count: 0, latestAt: '' };
    g.count += num(p.requests) ?? 1;
    groups.set(key, g);
  }
  const out = [...groups.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
  if (unidentified.length) {
    const known = out.reduce((a, g) => a + g.count, 0);
    const total = num(totalRequests);
    const count = total !== null && total - known >= unidentified.length ? total - known : unidentified.length;
    out.push({ key: 'unidentified', name: 'Product not identified', identified: false, count, latestAt: unidentified.reduce((a, u) => later(a, text(u.at)), '') });
  }
  return out;
}
