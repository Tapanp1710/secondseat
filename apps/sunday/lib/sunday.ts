// Pure helpers for the Ask / Memory / Operations / Notifications / Analytics screens. No React, no fetch.
import { PRODUCT_NAME } from './brand';
import { formatPaiseShort } from './format';

export type Tone = 'slate' | 'amber' | 'red' | 'green' | 'blue';
export type Evidence = { type: string; id: string | number; label?: string };

// ---------- memory status ----------
export type StatusInfo = { label: string; tone: Tone; verified: boolean; hint: string };
const MEMORY_STATUS: Record<string, StatusInfo> = {
  verified: { label: 'Verified', tone: 'green', verified: true, hint: 'The owner confirmed this.' },
  user_provided: { label: 'User provided', tone: 'blue', verified: true, hint: 'Someone on your team told Kaira this.' },
  inferred: { label: 'Inferred, not verified', tone: 'amber', verified: false, hint: 'Kaira worked this out from records. It has not been verified.' },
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
/** Who an operation event names. The API keeps the stored actor label 'sunday' (a database value, migration 0026) for
 *  events the assistant itself recorded; people see the product name. Other labels and display names pass through. */
export function operationActorText(e: { actor_label?: string | null; actor?: string | null }): string | null {
  const who = e.actor_label || e.actor;
  if (!who) return null;
  return who === 'sunday' ? PRODUCT_NAME : who;
}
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
/** An Ask figure for people: milli-unit values ("2500 milli-kg/day") become units ("2.5 kg/day"); others pass through. */
export function formatFigure(f: { value: string | number; unit?: string | null }): { value: string; unit: string } {
  const unit = (f.unit ?? '').trim();
  const m = /^milli-(.+)$/.exec(unit);
  if (m && typeof f.value === 'number' && Number.isFinite(f.value)) {
    return { value: (f.value / 1000).toLocaleString('en-IN', { maximumFractionDigits: 3 }), unit: m[1] };
  }
  // money is stored in paise: show rupees ("₹304"), never "30,400 paise"
  if (unit === 'paise' && typeof f.value === 'number' && Number.isFinite(f.value)) {
    return { value: formatPaiseShort(f.value), unit: '' };
  }
  if (typeof f.value === 'number' && Number.isFinite(f.value)) {
    return { value: f.value.toLocaleString('en-IN', { maximumFractionDigits: 2 }), unit };
  }
  return { value: String(f.value ?? ''), unit };
}

const LANGS: Record<string, string> = { en: 'English', hi: 'Hindi', te: 'Telugu' };
/** "Hindi (romanised)" for a question not in English; null for English (nothing worth saying). */
export function languageLabel(l: { language?: string | null; script?: string | null; confidence?: number | null } | null | undefined): string | null {
  if (!l || !l.language) return null;
  const fam = l.language.split('-')[0].toLowerCase();
  if (fam === 'en') return null;
  const name = LANGS[fam] ?? l.language;
  const script = l.script === 'latin' ? ' (romanised)' : l.script === 'mixed' ? ' (mixed script)' : '';
  const unsure = typeof l.confidence === 'number' && l.confidence < 0.6 ? ', not sure' : '';
  return `${name}${script}${unsure}`;
}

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
    'How much did I sell today?', 'aloo ka stock kitna hai?', 'ఏ సరుకులు తక్కువగా ఉన్నాయి?', 'What should I reorder?',
    'Show my pending sales', 'What needs my attention today?', 'Which products are requested but unavailable?',
    'How did sales change this week?',
  ],
  fashion: ['What are the open action items?', 'What decisions came from the last meeting?', 'What are the open questions?'],
};

/** Today's briefing for a shop: what was sold, what needs attention, what to reorder (each an ordinary Ask answer). */
export const BRIEFING_QUESTIONS = ['How much did I sell today?', 'What needs my attention today?', 'What should I reorder?'];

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
export const ANALYTICS_ORDER = ['summary', 'sales_trend', 'period_comparison', 'historical_comparison', 'best_sellers', 'slow_movers', 'stockouts', 'stock_outs', 'unavailable_requests', 'reorder', 'pricing_anomalies', 'pricing', 'repeated_discounting', 'demand_patterns', 'negotiation_patterns', 'product_performance', 'bottlenecks'] as const;
export const SECTION_TITLE: Record<string, string> = {
  summary: 'Summary', sales_trend: 'Sales trend', period_comparison: 'Compared with the previous period', best_sellers: 'Best sellers',
  slow_movers: 'Slow movers', stockouts: 'Stockouts', stock_outs: 'Stock-outs', reorder: 'Reorder', pricing_anomalies: 'Pricing anomalies',
  pricing: 'Pricing anomalies', historical_comparison: 'Compared with the previous period',
  unavailable_requests: 'Requested but not available', repeated_discounting: 'Repeated discounting',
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

/** A field name for people: units that the value formatting already applies ("paise" -> ₹, "milli" -> units) are dropped. */
export function factLabel(key: string): string {
  return key.replace(/_?(paise|milli)(?=_|$)/g, '').replace(/_/g, ' ').replace(/\s+/g, ' ').trim() || key;
}

export function fmtScalar(key: string, v: unknown): string {
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  if (typeof v === 'number') {
    if (/paise/.test(key)) return formatPaiseShort(v);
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
    if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean') base.facts.push([factLabel(k), fmtScalar(k, v)]);
  }
  return base.rows.length || base.lines.length || base.facts.length ? base : null;
}

function isSectionLike(v: unknown) { return Array.isArray(v) || isObj(v); }

const arr = (v: unknown): Row[] => (Array.isArray(v) ? v.filter(isObj) : []);
/** Section evidence: the first reference of each row (rows carry their own evidence lists), at most `max`. */
function rowEvidence(rows: Row[], max = 6): Row[] {
  const out: Row[] = [];
  for (const r of rows) { const e = arr(r.evidence)[0]; if (e) out.push(e); if (out.length >= max) break; }
  return out;
}
/** The Sunday API's /analytics shape (sections with nested lists) → flat display sections. Unknown shapes pass through. */
export function flattenSundayAnalytics(raw: Row): Row {
  const g = (k: string): Row => (isObj(raw[k]) ? (raw[k] as Row) : {});
  const st = g('sales_trend'), pp = g('product_performance'), so = g('stock_outs'), pr = g('pricing'), dp = g('demand_patterns');
  const np = g('negotiation_patterns'), bn = g('bottlenecks'), hc = g('historical_comparison'), sm = g('summary');
  const ur = isObj(so.unavailable_requests) ? (so.unavailable_requests as Row) : {};
  const tw = isObj(st.this_week) ? (st.this_week as Row) : {}, lw = isObj(st.last_week) ? (st.last_week as Row) : {};
  const cur = isObj(hc.current) ? (hc.current as Row) : {}, prev = isObj(hc.previous) ? (hc.previous as Row) : {};
  const bnRows = ['ageing', 'expired', 'deferred_repeatedly', 'needs_clarification', 'stale_last_30_days'].flatMap((k) => arr(bn[k]));
  const out: Row = {
    summary: { lines: typeof sm.headline === 'string' ? [sm.headline] : Array.isArray(sm.headline) ? sm.headline : [], revenue_paise: sm.revenue_paise,
      orders: sm.orders, open_decisions: sm.open_decisions, reorder_count: sm.reorder_count, low_stock_count: sm.low_stock_count },
    sales_trend: { items: arr(st.daily), this_week_revenue_paise: tw.revenue_paise, last_week_revenue_paise: lw.revenue_paise,
      change_pct: st.change_pct, rule: st.rule, evidence: arr(st.drivers).length ? rowEvidence(arr(st.drivers)) : arr(st.evidence).slice(0, 6) },
    period_comparison: { current_revenue_paise: cur.revenue_paise, previous_revenue_paise: prev.revenue_paise, current_orders: cur.orders,
      previous_orders: prev.orders, revenue_change_pct: hc.revenue_change_pct, orders_change_pct: hc.orders_change_pct },
    best_sellers: { items: arr(pp.best_sellers), evidence: rowEvidence(arr(pp.best_sellers)) },
    slow_movers: { items: arr(pp.slow_moving), evidence: rowEvidence(arr(pp.slow_moving)) },
    stock_outs: { items: [...arr(so.currently_out_of_stock), ...arr(so.ledger_stock_outs)], rule: so.rule,
      evidence: rowEvidence([...arr(so.currently_out_of_stock), ...arr(so.ledger_stock_outs)]) },
    unavailable_requests: { items: arr(ur.by_product), total_requests: ur.total_requests, evidence: rowEvidence(arr(ur.by_product)) },
    reorder: raw.reorder,
    pricing_anomalies: { items: arr(pr.anomalies), threshold_pct: pr.threshold_pct, rule: pr.rule, evidence: rowEvidence(arr(pr.anomalies)) },
    repeated_discounting: { items: arr(pr.repeated_discounting), evidence: rowEvidence(arr(pr.repeated_discounting)) },
    demand_patterns: { items: arr(dp.by_weekday), peak_weekday: dp.peak_weekday, peak_hour: dp.peak_hour, rule: dp.rule },
    negotiation_patterns: { items: arr(np.by_product), total: np.total, agreed_pct: np.agreed_pct, walked_away_pct: np.walked_away_pct, rule: np.rule,
      evidence: rowEvidence(arr(np.by_product)) },
    bottlenecks: { items: bnRows, open_decisions: bn.open_decisions, evidence: rowEvidence(bnRows) },
    product_performance: { items: arr(pp.items), rule: pp.rule },
  };
  // drop undefined scalars so they are not shown as blank facts
  for (const s of Object.values(out)) if (isObj(s)) for (const [k, v] of Object.entries(s)) if (v === undefined || v === null) delete s[k];
  return out;
}

/** Ordered, defensive list of sections; unknown keys are kept after known ones, missing/empty ones skipped. */
export function normalizeAnalytics(raw: unknown): { sections: NormSection[]; dataLabel: string | null } {
  if (!isObj(raw)) return { sections: [], dataLabel: null };
  const sunday = !isObj(raw.sections) && isObj(raw.product_performance) && isObj(raw.sales_trend);
  if (sunday) raw = { sections: flattenSundayAnalytics(raw as Row), data_label: (raw as Row).data_label };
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
    if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean') out.push([factLabel(k), fmtScalar(k, v)]);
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
/** Meeting decision lifecycle (migration 0034). Only "accepted" is current; everything else is history, never a fact. */
const MEETING_STATUS: Record<string, StatusInfo> = {
  accepted: { label: 'Current', tone: 'green', verified: true, hint: 'Agreed in the meeting and not withdrawn or replaced since.' },
  proposed: { label: 'Proposed, not agreed', tone: 'amber', verified: false, hint: 'Suggested but never agreed. Not a decision.' },
  rejected: { label: 'Rejected', tone: 'slate', verified: false, hint: 'Suggested and turned down.' },
  withdrawn: { label: 'Withdrawn', tone: 'slate', verified: false, hint: 'Decided, then withdrawn. No longer current.' },
  superseded: { label: 'Replaced', tone: 'slate', verified: false, hint: 'Replaced by a later decision. No longer current.' },
  needs_clarification: { label: 'Needs clarification', tone: 'amber', verified: false, hint: 'Corrected and not confirmed. Not current.' },
  conditional: { label: 'Conditional', tone: 'amber', verified: false, hint: 'Decided only if the condition holds. Not in force until someone confirms it.' },
  condition_failed: { label: 'Condition not met', tone: 'slate', verified: false, hint: 'The condition was reported not met, so this was not decided.' },
  blocked: { label: 'Blocked', tone: 'amber', verified: false, hint: 'Waits on a conditional decision. Not open or overdue until its condition is confirmed.' },
};
/** "Conditional: <condition>" as shown on decision cards (the condition is verbatim from the transcript). */
export function conditionLabel(condition: string | null | undefined): string {
  const c = (condition ?? '').trim();
  return c ? `Conditional: ${c}` : 'Conditional';
}
/** The deadline as stated: an exact date, a vague expression kept verbatim ("Due: next week", never a made-up date), or none. */
export function dueLabel(a: { due: string | null; due_text?: string | null }): string {
  if (a.due) return `Due: ${a.due}`;
  const t = (a.due_text ?? '').trim();
  return t ? `Due: ${t}` : 'Due: no date';
}
/** "Blocked: waits on <what>" for a task a blocker / dependency line holds (not open or overdue). */
export function blockedByLabel(waitsOn: string | null | undefined): string {
  const w = (waitsOn ?? '').trim();
  return w ? `Blocked: waits on ${w}` : 'Blocked: waits on a dependency';
}
export function meetingStatusInfo(status: string | null | undefined): StatusInfo {
  return MEETING_STATUS[status ?? 'accepted'] ?? { label: status || 'Unknown', tone: 'slate', verified: false, hint: 'Status not recognised, so not treated as current.' };
}

/** Long transcripts: render only the latest `limit` lines unless expanded. Returns the first index shown and how many are hidden. */
export function transcriptWindow(total: number, limit: number, expanded: boolean): { start: number; hidden: number } {
  if (expanded || total <= limit) return { start: 0, hidden: 0 };
  return { start: total - limit, hidden: total - limit };
}

export function displaySpeaker(label: string | null | undefined): string {
  const t = (label ?? '').trim();
  return t && !/^(unknown|speaker\s*\d*|unidentified)$/i.test(t) ? t : 'Unknown speaker';
}
