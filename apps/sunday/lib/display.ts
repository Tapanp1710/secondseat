// Pure label and number formatting for the dashboard, analytics and Ask screens. No React, no fetch.
import { formatPaiseShort, formatQty } from './format';

/** "revenue last week" -> "Revenue last week". */
export function sentenceCase(s: string): string {
  const t = s.trim();
  return t ? t[0].toUpperCase() + t.slice(1) : t;
}

/** Short rupees for chart labels: ₹152, ₹4.1k, ₹1.2L, ₹3.4Cr. Exact values belong in text alternatives. */
export function compactRupees(paise: number): string {
  const r = paise / 100;
  const a = Math.abs(r);
  const sign = r < 0 ? '-' : '';
  const trim = (n: number) => String(Number(n.toFixed(1)));
  if (a < 1000) return `${sign}₹${Math.round(a)}`;
  if (a < 100000) return `${sign}₹${trim(a / 1000)}k`;
  if (a < 10000000) return `${sign}₹${trim(a / 100000)}L`;
  return `${sign}₹${trim(a / 10000000)}Cr`;
}

/** A signed percentage ("+271.8%", "-5%"); null or non-numbers give null so callers can say why there is none. */
export function signedPct(v: unknown): string | null {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  const n = Number(v.toFixed(1));
  return `${n > 0 ? '+' : ''}${n}%`;
}

/** A plain percentage ("66.6%"). */
export function pct(v: unknown): string | null {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  return `${Number(v.toFixed(1))}%`;
}

/** Signed rupees ("+₹7,129.50", "-₹120"). */
export function signedRupees(paise: unknown): string | null {
  if (typeof paise !== 'number' || !Number.isFinite(paise)) return null;
  return `${paise > 0 ? '+' : ''}${formatPaiseShort(paise)}`;
}

export function rupees(paise: unknown): string {
  return typeof paise === 'number' && Number.isFinite(paise) ? formatPaiseShort(paise) : '—';
}

export function qty(milli: unknown, unit: unknown): string {
  return typeof milli === 'number' && Number.isFinite(milli) ? formatQty(milli, typeof unit === 'string' ? unit : '').trim() : '—';
}

export function num(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '—';
}

/** "0.6 days", "1 day"; null when unknown. */
export function daysText(v: unknown): string | null {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null;
  const n = Number(v.toFixed(1));
  return `${n.toLocaleString('en-IN')} ${n === 1 ? 'day' : 'days'}`;
}

/** "N thing" / "N things". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString('en-IN')} ${n === 1 ? one : many}`;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** A calendar day ("2026-11-25", already a business-local date) as { weekday: "Wed", date: "25 Nov" }. Never shifts by time zone. */
export function dayParts(day: string): { weekday: string; date: string; full: string } {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  if (!m) return { weekday: '', date: day, full: day };
  const y = Number(m[1]), mo = Number(m[2]) - 1, d = Number(m[3]);
  const wd = WEEKDAYS[new Date(Date.UTC(y, mo, d)).getUTCDay()];
  const date = `${d} ${MONTHS[mo] ?? ''}`.trim();
  return { weekday: wd, date, full: `${wd} ${date} ${y}` };
}

/** "2026-11-27 20:01" -> "27 Nov, 20:01" (the API already gives business-local time). Unknown shapes pass through. */
export function stampText(s: unknown): string {
  if (typeof s !== 'string') return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/.exec(s);
  if (!m) return s;
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1] ?? ''}, ${m[4]}`;
}

/** Hours in a day: 10 -> "10:00". */
export function hourText(h: unknown): string {
  return typeof h === 'number' && Number.isFinite(h) ? `${String(h).padStart(2, '0')}:00` : '—';
}

/** A round axis maximum at or above `v` (1, 2, 2.5 or 5 × 10^n), so gridlines land on readable values. */
export function niceMax(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

/** Bar height as a percentage of the axis maximum; tiny non-zero values stay visible. */
export function barPct(v: number, max: number): number {
  if (!Number.isFinite(v) || v <= 0 || max <= 0) return 0;
  return Math.max(1.5, Math.min(100, (v / max) * 100));
}

export type Fig = { label: string; value: string | number; unit?: string | null };

/** Ask figures labelled "metric: Subject" (for example "revenue this week: Ghee") become a small table (rows = subjects,
 * columns = metrics, in first-seen order); every other figure stays a plain figure. Nothing is dropped or reordered
 * within its group. */
export function pivotFigures(figs: Fig[]): { plain: Fig[]; table: { metrics: string[]; rows: { subject: string; cells: (Fig | null)[] }[] } | null } {
  const plain: Fig[] = [];
  const grouped: { metric: string; subject: string; f: Fig }[] = [];
  for (const f of figs) {
    const m = /^([^:]+):\s+(.+)$/.exec(f.label ?? '');
    if (m) grouped.push({ metric: m[1].trim(), subject: m[2].trim(), f });
    else plain.push(f);
  }
  const subjects = [...new Set(grouped.map((g) => g.subject))];
  // a "table" of one subject or one figure reads better as plain figures
  if (grouped.length < 2 || subjects.length < 2) return { plain: figs, table: null };
  const metrics = [...new Set(grouped.map((g) => g.metric))];
  const rows = subjects.map((subject) => ({
    subject,
    cells: metrics.map((metric) => grouped.find((g) => g.subject === subject && g.metric === metric)?.f ?? null),
  }));
  return { plain, table: { metrics, rows } };
}

/** Split an answer into its first line (the headline) and the rest. */
export function answerLines(answer: string): { lead: string; rest: string[] } {
  const lines = (answer ?? '').split(/\n+/).map((l) => l.trim()).filter(Boolean);
  return { lead: lines[0] ?? '', rest: lines.slice(1) };
}
