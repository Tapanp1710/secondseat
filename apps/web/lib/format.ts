const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 });

export function formatInr(v: number | null | undefined): string {
  return v == null || Number.isNaN(v) ? '—' : inr.format(v);
}
/** Compact INR using lakh / crore. */
export function formatInrCompact(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return '—';
  const a = Math.abs(v);
  const s = v < 0 ? '-' : '';
  if (a >= 1e7) return `${s}₹${num.format(a / 1e7)} Cr`;
  if (a >= 1e5) return `${s}₹${num.format(a / 1e5)} L`;
  return inr.format(v);
}
export function formatNum(v: number | null | undefined): string {
  return v == null || Number.isNaN(v) ? '—' : num.format(v);
}
/** For *_pct fields, which the contract defines as percentages (0-100). */
export function formatPct(v: number | null | undefined): string {
  return v == null || Number.isNaN(v) ? '—' : `${num.format(v)}%`;
}
/** For *_rate fields: values <= 1 are treated as fractions, otherwise as percentages. */
export function formatRate(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return '—';
  return `${num.format(Math.abs(v) <= 1 ? v * 100 : v)}%`;
}
/** Every date and time is shown on the organisation's clock (IST), whatever the viewer's browser timezone is. */
export const ORG_TIME_ZONE = 'Asia/Kolkata';
/** A bare YYYY-MM-DD is a calendar date in IST, not local midnight. */
function parseDate(s: string): Date {
  return new Date(/^\d{4}-\d{2}-\d{2}$/.test(s) ? `${s}T00:00:00+05:30` : s);
}
export function formatDate(s: string | null | undefined): string {
  if (!s) return '—';
  const d = parseDate(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', timeZone: ORG_TIME_ZONE });
}
export function formatDateTime(s: string | null | undefined): string {
  if (!s) return '—';
  const d = parseDate(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: ORG_TIME_ZONE });
}
export function shortDate(s: string): string {
  const d = parseDate(s);
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', timeZone: ORG_TIME_ZONE });
}
export function titleCase(s: string): string {
  return s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}
export function unitValue(v: number | string, unit: string): string {
  if (typeof v === 'string') return v;
  if (unit.toLowerCase() === 'inr' || unit === '₹') return formatInrCompact(v);
  if (unit === '%') return `${formatNum(v)}%`;
  return `${formatNum(v)}${unit ? ` ${unit}` : ''}`;
}
export function toText(v: unknown): string {
  if (v == null) return '';
  if (typeof v === 'string') return v;
  if (Array.isArray(v)) return v.map(toText).join('; ');
  try { return JSON.stringify(v); } catch { return String(v); }
}
