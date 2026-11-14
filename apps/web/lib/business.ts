// Pure helpers for the Business pages. Null means "not recorded for this organisation" and is never shown as 0.

export const NOT_RECORDED = 'Not recorded for this organisation';

/** Coverage keys the API lists in `missing_sources`, mapped to the source table/column a user can look for. */
const SOURCE_LABELS: Record<string, string> = {
  payments: 'ss.payments',
  payment_refunds: 'ss.payments (refunds)',
  campaign_daily: 'ss.campaign_daily',
  campaigns: 'ss.marketing_campaigns',
  expenses: 'ss.expenses',
  shipment_costs: 'ss.shipments.cost',
  shipment_attempts: 'ss.shipments.attempts',
  incidents: 'ss.incidents',
  discussions: 'ss.discussions',
  variants: 'ss.product_variants',
  decision_details: 'ss.decisions.details',
  ticket_response_times: 'ss.support_tickets.first_response_at',
  ticket_csat: 'ss.support_tickets.csat',
};

export function sourceLabel(key: string): string {
  if (SOURCE_LABELS[key]) return SOURCE_LABELS[key];
  return key.includes('.') ? key : `ss.${key}`;
}

/** Formats a value with `fmt`, or returns null when the figure is missing (so the caller can render the not-recorded state). */
export function maybe<T>(v: number | null | undefined, fmt: (n: number) => T): T | null {
  return v == null || Number.isNaN(v) ? null : fmt(v);
}

/** Change between two figures in percent; null when either is missing or the base is 0. */
export function changePct(cur: number | null | undefined, prev: number | null | undefined): number | null {
  if (cur == null || prev == null || prev === 0 || Number.isNaN(cur) || Number.isNaN(prev)) return null;
  return ((cur - prev) / Math.abs(prev)) * 100;
}

/** Signed delta label, e.g. "+12.3%" / "−4%" / null. */
export function formatDelta(pct: number | null | undefined, unit: '%' | 'pts' = '%'): string | null {
  if (pct == null || !Number.isFinite(pct)) return null;
  const r = Math.round(pct * 10) / 10;
  const sign = r > 0 ? '+' : r < 0 ? '−' : '±';
  const body = `${Math.abs(r)}`;
  return unit === '%' ? `${sign}${body}%` : `${sign}${body} pts`;
}

/** Ratio (e.g. ROAS) as "2.35×". */
export function formatMultiple(v: number | null | undefined): string {
  return v == null || Number.isNaN(v) ? '—' : `${(Math.round(v * 100) / 100).toFixed(2)}×`;
}

export type SortDir = 'asc' | 'desc';

/** Stable sort by a key; null/undefined values always sort last regardless of direction. */
export function sortRows<T>(rows: T[], key: keyof T, dir: SortDir): T[] {
  return rows
    .map((r, i) => ({ r, i }))
    .sort((a, b) => {
      const x = a.r[key] as unknown;
      const y = b.r[key] as unknown;
      const xn = x == null;
      const yn = y == null;
      if (xn || yn) return xn === yn ? a.i - b.i : xn ? 1 : -1;
      let c: number;
      if (typeof x === 'number' && typeof y === 'number') c = x - y;
      else c = String(x).localeCompare(String(y));
      if (c === 0) return a.i - b.i;
      return dir === 'asc' ? c : -c;
    })
    .map((w) => w.r);
}

/** Human label for a flag key such as `low_margin_high_sales` or `roas_below_1_5`. */
export function flagLabel(flag: string): string {
  const special: Record<string, string> = {
    roas_below_1_5: 'ROAS < 1.5',
    low_margin_high_sales: 'Low margin, high sales',
    high_traffic_low_conversion: 'High traffic, low conversion',
    rising_cac: 'Rising CAC',
  };
  return special[flag] ?? flag.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}

/** Tone for an outcome class / verification badge. */
export function outcomeTone(v: string | null | undefined): 'emerald' | 'red' | 'amber' | 'slate' {
  switch ((v ?? '').toLowerCase()) {
    case 'success': case 'verified': case 'positive': return 'emerald';
    case 'failure': case 'failed': case 'contradicted': case 'negative': return 'red';
    case 'mixed': case 'partial': return 'amber';
    default: return 'slate';
  }
}

/** Normalise decision fields that may be a string, a list or objects into display strings. */
export function asList(v: unknown): string[] {
  if (v == null || v === '') return [];
  if (Array.isArray(v)) return v.flatMap(asList);
  if (typeof v === 'string') return [v];
  if (typeof v === 'number' || typeof v === 'boolean') return [String(v)];
  if (typeof v === 'object') {
    const o = v as Record<string, unknown>;
    const main = o.label ?? o.title ?? o.name ?? o.option ?? o.text ?? o.description;
    const why = o.reason ?? o.why ?? o.detail ?? o.note;
    if (typeof main === 'string') return [typeof why === 'string' ? `${main} — ${why}` : main];
    try { return [JSON.stringify(v)]; } catch { return [String(v)]; }
  }
  return [String(v)];
}

/** In-app page where an evidence row's source table can be inspected (null when there is none). */
export function evidenceHref(table: string | undefined, id?: string | number | null): string | null {
  const t = (table ?? '').replace(/^ss\./, '');
  switch (t) {
    case 'decisions': return id != null ? `/business/decisions/${encodeURIComponent(String(id))}` : '/business/decisions';
    case 'predictions': return id != null ? `/predictions/${encodeURIComponent(String(id))}` : '/predictions';
    case 'incidents': return '/business/incidents';
    case 'products': case 'order_items': case 'product_variants': return '/business/products';
    case 'marketing_campaigns': case 'campaign_daily': case 'campaign_performance': return '/business/marketing';
    case 'shipments': case 'support_tickets': return '/business/logistics';
    case 'customers': case 'customer_metrics': return '/business/customers';
    case 'finance_daily': case 'payments': case 'expenses': return '/business';
    case 'memory_items': case 'meetings': case 'commitments': case 'discussions': return '/memory';
    case 'alerts': return '/alerts';
    default: return null;
  }
}

/** Coerce a free-form evidence value (object, string or list) into {table, id, label} rows. */
export function toEvidenceRows(v: unknown): { table: string; id?: string | number; label: string; value?: string | number }[] {
  if (v == null || v === '') return [];
  if (Array.isArray(v)) return v.flatMap(toEvidenceRows);
  if (typeof v === 'string') {
    const m = /^(?:ss\.)?([a-z_]+)[:#](\S+)$/.exec(v.trim());
    return m ? [{ table: m[1], id: m[2], label: `${m[1]} ${m[2]}` }] : [{ table: 'note', label: v }];
  }
  if (typeof v === 'object') {
    const o = v as Record<string, unknown>;
    const table = typeof o.table === 'string' ? o.table : typeof o.source === 'string' ? o.source : 'record';
    const id = typeof o.id === 'string' || typeof o.id === 'number' ? o.id : undefined;
    const label = typeof o.label === 'string' ? o.label : typeof o.title === 'string' ? o.title : typeof o.text === 'string' ? o.text
      : id != null ? `${table} ${id}` : table;
    const value = typeof o.value === 'string' || typeof o.value === 'number' ? o.value : undefined;
    return [{ table, id, label, value }];
  }
  return [{ table: 'record', label: String(v) }];
}
