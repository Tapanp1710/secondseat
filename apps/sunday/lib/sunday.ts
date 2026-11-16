// Pure helpers for the Ask / Memory / Operations / Notifications / Analytics screens. No React, no fetch.

export type Tone = 'slate' | 'amber' | 'red' | 'green' | 'blue';
export type Evidence = { type: string; id: string | number; label?: string };

// ---------- memory status ----------
export type StatusInfo = { label: string; tone: Tone; verified: boolean; hint: string };
const MEMORY_STATUS: Record<string, StatusInfo> = {
  verified: { label: 'Verified', tone: 'green', verified: true, hint: 'The owner confirmed this.' },
  user_provided: { label: 'User provided', tone: 'blue', verified: true, hint: 'Someone on your team told Sunday this.' },
  inferred: { label: 'Inferred, not verified', tone: 'amber', verified: false, hint: 'Sunday worked this out from records. It has not been verified.' },
  hypothesis: { label: 'Hypothesis, not verified', tone: 'amber', verified: false, hint: 'A guess to be checked. It has not been verified.' },
  outdated: { label: 'Outdated', tone: 'slate', verified: false, hint: 'Marked as no longer true.' },
};
export function memoryStatusInfo(status: string | null | undefined): StatusInfo {
  const k = (status ?? '').toLowerCase().replace(/[\s-]+/g, '_');
  return MEMORY_STATUS[k] ?? { label: status ? `Status: ${status}` : 'Status unknown', tone: 'slate', verified: false, hint: 'Status not recognised, so treat it as not verified.' };
}

// ---------- operation status ----------
const OP_STATUS: Record<string, StatusInfo> = {
  proposed: { label: 'Proposed', tone: 'amber', verified: false, hint: 'Waiting for your approval. Nothing has happened yet.' },
  approved: { label: 'Approved', tone: 'blue', verified: false, hint: 'Approved, waiting to run.' },
  executing: { label: 'Executing', tone: 'blue', verified: false, hint: 'Running now.' },
  executed: { label: 'Executed', tone: 'green', verified: true, hint: 'Finished.' },
  failed: { label: 'Failed', tone: 'red', verified: false, hint: 'It did not complete.' },
  rejected: { label: 'Rejected', tone: 'slate', verified: false, hint: 'You rejected this.' },
  expired: { label: 'Expired', tone: 'slate', verified: false, hint: 'It was not approved in time.' },
  cancelled: { label: 'Cancelled', tone: 'slate', verified: false, hint: 'Cancelled before it ran.' },
};
export function operationStatusInfo(status: string | null | undefined): StatusInfo {
  return OP_STATUS[(status ?? '').toLowerCase()] ?? { label: status || 'Unknown', tone: 'slate', verified: false, hint: 'Status not recognised.' };
}
export const OP_STATUSES = ['proposed', 'approved', 'executing', 'executed', 'failed', 'rejected', 'expired', 'cancelled'] as const;
export const canDecideOperation = (status: string) => status === 'proposed';
export const canCancelOperation = (status: string) => status === 'proposed' || status === 'approved';

const OP_KIND: Record<string, string> = { daily_report: 'Daily report', purchase_order_draft: 'Purchase order draft', reminder: 'Reminder', supplier_message_draft: 'Supplier message draft' };
export function operationKindLabel(kind: string): string { return OP_KIND[kind] ?? kind.replace(/_/g, ' '); }
/** Drafts are never sent by Sunday; they are labelled so nobody assumes otherwise. */
export function isDraftKind(kind: string): boolean { return /draft/.test(kind); }

/** Read the verified flag from an execution result of unknown shape. */
export function resultVerified(result: unknown): boolean | null {
  if (result && typeof result === 'object' && 'verified' in result) return !!(result as { verified: unknown }).verified;
  return null;
}

// ---------- evidence links ----------
export function evidenceHref(biz: string, ev: Pick<Evidence, 'type' | 'id'>, kind: 'kirana' | 'fashion' = 'kirana'): string | null {
  const base = `/b/${encodeURIComponent(biz)}`;
  switch ((ev.type ?? '').toLowerCase()) {
    case 'order': return `${base}/orders`;
    case 'product': return `${base}/inventory`;
    case 'decision': return `${base}/decisions`;
    case 'conversation': return `${base}/${kind === 'fashion' ? 'meetings' : 'counter'}`;
    case 'meeting': return `${base}/meetings`;
    case 'memory': return `${base}/memory`;
    case 'operation': return `${base}/operations`;
    case 'report': return `${base}/operations`;
    default: return null;
  }
}
export function evidenceText(ev: Evidence): string { return ev.label || `${ev.type} ${ev.id}`; }

// ---------- ask ----------
export function methodLabel(method: string | null | undefined): string {
  if (!method || method === 'deterministic') return 'Computed from your records';
  return `Phrased by ${method}`;
}
export function dataLabelText(label: string | null | undefined): string | null {
  if (label === 'synthetic_demo') return 'Illustrative: synthetic demo data';
  return null;
}
export const SUGGESTED: Record<'kirana' | 'fashion', string[]> = {
  kirana: [
    'Why did sales decline this week?', 'What should I reorder?', 'Which products are requested but unavailable?',
    'Which customers negotiate most?', 'What decisions did I make last month?', 'What needs my attention today?',
  ],
  fashion: ['What are the open action items?', 'What decisions came from the last meeting?', 'What are the open questions?'],
};

// ---------- idempotency ----------
/** One key per user intent; the same key is returned on retry until the intent succeeds (then call release). */
export function createKeyStore(make: () => string) {
  const m = new Map<string, string>();
  return {
    keyFor(intent: string): string { let k = m.get(intent); if (!k) { k = make(); m.set(intent, k); } return k; },
    release(intent: string) { m.delete(intent); },
    size: () => m.size,
  };
}

// ---------- notification polling ----------
export const NOTIFY_POLL_MS = 60_000;
export function shouldPoll(visibility: string | undefined, enabled = true): boolean {
  return enabled && visibility !== 'hidden';
}
export function unreadLabel(n: number): string {
  return n <= 0 ? 'Notifications, none unread' : `Notifications, ${n} unread`;
}
export function unreadBadge(n: number): string { return n > 99 ? '99+' : String(n); }
const SEV: Record<string, Tone> = { critical: 'red', high: 'red', error: 'red', warning: 'amber', medium: 'amber', info: 'blue', low: 'slate' };
export function severityTone(s: string | null | undefined): Tone { return SEV[(s ?? '').toLowerCase()] ?? 'slate'; }
/** Only same-origin app links are followed. */
export function safeLink(link: string | null | undefined, biz?: string): string | null {
  if (!link) return null;
  if (!link.startsWith('/') || link.startsWith('//')) return null;
  if (!biz || link.startsWith('/b/')) return link;
  // server links are relative to the business: /decisions, /products/12, /operations/3, /meetings
  const base = `/b/${encodeURIComponent(biz)}`;
  const m = link.match(/^\/(products|orders|decisions|operations|meetings|counter|memory|inventory|reports|purchase-orders)(?:\/|$|\?)/);
  if (!m) return base + '/dashboard';
  const page = ({ products: 'inventory', reports: 'operations', 'purchase-orders': 'operations' } as Record<string, string>)[m[1]] ?? m[1];
  return `${base}/${page}`;
}

// ---------- analytics (defensive) ----------
export const ANALYTICS_ORDER = ['summary', 'sales_trend', 'period_comparison', 'historical_comparison', 'best_sellers', 'slow_movers', 'stockouts', 'stock_outs', 'reorder', 'pricing_anomalies', 'pricing', 'demand_patterns', 'negotiation_patterns', 'product_performance', 'bottlenecks'] as const;
export const SECTION_TITLE: Record<string, string> = {
  summary: 'Summary', sales_trend: 'Sales trend', period_comparison: 'Compared with the previous period', best_sellers: 'Best sellers',
  slow_movers: 'Slow movers', stockouts: 'Stockouts', stock_outs: 'Stock-outs and unavailable requests', reorder: 'Reorder', pricing_anomalies: 'Pricing anomalies',
  pricing: 'Pricing anomalies', historical_comparison: 'Compared with the previous period',
  demand_patterns: 'Demand patterns', negotiation_patterns: 'Negotiation patterns', product_performance: 'Product performance', bottlenecks: 'Bottlenecks',
};
export type Row = Record<string, unknown>;
export type NormSection = { key: string; title: string; rows: Row[]; lines: string[]; facts: [string, string][]; evidence: Evidence[]; rule: string | null };

const isObj = (v: unknown): v is Row => !!v && typeof v === 'object' && !Array.isArray(v);
const ROW_KEYS = ['items', 'rows', 'points', 'series', 'data', 'products', 'list'];
const LINE_KEYS = ['lines', 'headline', 'bullets', 'highlights'];

function toEvidence(v: unknown): Evidence[] {
  if (!Array.isArray(v)) return [];
  return v.filter((e): e is Row => isObj(e) && typeof e.type === 'string' && (typeof e.id === 'string' || typeof e.id === 'number'))
    .map((e) => ({ type: String(e.type), id: e.id as string | number, label: typeof e.label === 'string' ? e.label : undefined }));
}

export function fmtScalar(key: string, v: unknown): string {
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  if (typeof v === 'number') {
    if (/paise/.test(key)) return `Rs ${(v / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
    if (/milli/.test(key)) return String(Math.round(v) / 1000);
    if (/pct|percent|ratio|share/.test(key)) return `${Math.round(v * (Math.abs(v) <= 1 ? 100 : 1))}%`;
    return Number.isInteger(v) ? String(v) : v.toFixed(2);
  }
  return v === null || v === undefined ? '' : String(v);
}

export function normalizeSection(key: string, raw: unknown): NormSection | null {
  if (raw === null || raw === undefined) return null;
  const base: NormSection = { key, title: SECTION_TITLE[key] ?? key.replace(/_/g, ' '), rows: [], lines: [], facts: [], evidence: [], rule: null };
  if (typeof raw === 'string') { base.lines = raw ? [raw] : []; return base.lines.length ? base : null; }
  if (Array.isArray(raw)) {
    if (raw.length && raw.every((x) => typeof x === 'string')) base.lines = raw as string[];
    else base.rows = raw.filter(isObj);
    return base.rows.length || base.lines.length ? base : null;
  }
  if (!isObj(raw)) return null;
  if (typeof raw.title === 'string' && raw.title) base.title = raw.title;
  if (typeof raw.rule === 'string') base.rule = raw.rule;
  base.evidence = toEvidence(raw.evidence);
  for (const k of ROW_KEYS) if (Array.isArray(raw[k])) { base.rows = (raw[k] as unknown[]).filter(isObj); break; }
  for (const k of LINE_KEYS) if (Array.isArray(raw[k])) { base.lines = (raw[k] as unknown[]).filter((x): x is string => typeof x === 'string'); break; }
  if (typeof raw.text === 'string' && raw.text) base.lines.push(raw.text);
  const skip = ['title', 'rule', 'evidence', 'text', ...ROW_KEYS, ...LINE_KEYS];
  for (const [k, v] of Object.entries(raw)) {
    if (skip.includes(k)) continue;
    if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean') base.facts.push([k.replace(/_/g, ' '), fmtScalar(k, v)]);
  }
  return base.rows.length || base.lines.length || base.facts.length ? base : null;
}

function isSectionLike(v: unknown) { return Array.isArray(v) || isObj(v); }

/** Ordered, defensive list of sections; unknown keys are kept after known ones, missing/empty ones skipped. */
export function normalizeAnalytics(raw: unknown): { sections: NormSection[]; dataLabel: string | null } {
  if (!isObj(raw)) return { sections: [], dataLabel: null };
  const src: Row = isObj(raw.sections) ? raw.sections : raw;
  const known = ANALYTICS_ORDER as readonly string[];
  const keys = [...known.filter((k) => k in src), ...Object.keys(src).filter((k) => !known.includes(k) && isSectionLike(src[k]) && src === raw.sections)];
  const sections = keys.map((k) => normalizeSection(k, src[k])).filter((s): s is NormSection => !!s);
  const dl = typeof raw.data_label === 'string' ? raw.data_label : null;
  return { sections, dataLabel: dl };
}

const LABEL_KEYS = ['day', 'date', 'name', 'product_name', 'label', 'product', 'customer', 'customer_name', 'title', 'period'];
const VALUE_KEYS = ['revenue_paise', 'revenue', 'sold_milli', 'qty_milli', 'quantity', 'orders', 'count', 'value', 'total_paise'];
export function rowLabel(r: Row): string {
  for (const k of LABEL_KEYS) { const v = r[k]; if (typeof v === 'string' || typeof v === 'number') return String(v); }
  return '';
}
export function valueKey(rows: Row[]): string | null {
  for (const k of VALUE_KEYS) if (rows.some((r) => typeof r[k] === 'number')) return k;
  for (const k of Object.keys(rows[0] ?? {})) if (!LABEL_KEYS.includes(k) && rows.some((r) => typeof r[k] === 'number')) return k;
  return null;
}
/** Bar heights as 0..100 percent; non-numeric or negative values become 0, empty input gives []. */
export function barHeights(values: unknown[]): number[] {
  const nums = values.map((v) => (typeof v === 'number' && isFinite(v) && v > 0 ? v : 0));
  const max = Math.max(0, ...nums);
  return nums.map((n) => (max > 0 ? Math.max(n > 0 ? 3 : 0, Math.round((n / max) * 100)) : 0));
}
/** Every scalar field except labels, as [key, text]. */
export function rowFacts(r: Row): [string, string][] {
  const out: [string, string][] = [];
  for (const [k, v] of Object.entries(r)) {
    if (LABEL_KEYS.includes(k) || k === 'id' || k === 'product_id') continue;
    if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean') out.push([k.replace(/_/g, ' '), fmtScalar(k, v)]);
  }
  return out;
}

// ---------- meetings ----------
/** How a meeting's transcript came to be, from utterance origins. Never invents a source. */
export function meetingSourceLabel(origins: (string | null | undefined)[]): string | null {
  if (!origins.length) return null;
  const live = origins.some((o) => o === 'sarvam' || o === 'live_stt');
  const up = origins.some((o) => o === 'upload');
  const typed = origins.some((o) => o === 'typed' || o === 'demo_script' || o === 'dev_fixture');
  if (up && live) return 'Analysed from an uploaded recording and live capture';
  if (up) return 'Analysed from an uploaded recording';
  if (live) return 'Captured live';
  if (typed) return 'Analysed from typed text';
  return null;
}
export function displaySpeaker(label: string | null | undefined): string {
  const t = (label ?? '').trim();
  return t && !/^(unknown|speaker\s*\d*|unidentified)$/i.test(t) ? t : 'Unknown speaker';
}
