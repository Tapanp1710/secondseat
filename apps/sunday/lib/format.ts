import type { Unit } from './api';

/** Integer paise to "₹55.00" (Indian digit grouping). */
export function formatPaise(paise: number | null | undefined): string {
  if (paise === null || paise === undefined || Number.isNaN(paise)) return '—';
  const neg = paise < 0;
  const abs = Math.abs(Math.round(paise));
  const rupees = Math.floor(abs / 100);
  const p = String(abs % 100).padStart(2, '0');
  let s = String(rupees);
  if (s.length > 3) {
    const last3 = s.slice(-3);
    const rest = s.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
    s = `${rest},${last3}`;
  }
  return `${neg ? '-' : ''}₹${s}.${p}`;
}

/** Drops ".00" for whole rupees: "₹55". */
export function formatPaiseShort(paise: number | null | undefined): string {
  const f = formatPaise(paise);
  return f.endsWith('.00') ? f.slice(0, -3) : f;
}

/** qty_milli 1500 + kg gives "1.5 kg"; 2000 + piece gives "2 pcs". */
export function formatQty(milli: number, unit: Unit | string): string {
  const v = milli / 1000;
  const n = String(Number(v.toFixed(3)));
  const label = unit === 'piece' ? (v === 1 ? 'pc' : 'pcs') : unit;
  return `${n} ${label}`;
}

/** Cart step in milli-units: 0.5 for kg/l, 1 otherwise. */
export function qtyStepMilli(unit: Unit | string): number {
  return unit === 'kg' || unit === 'l' ? 500 : 1000;
}

export function lineTotalPaise(qtyMilli: number, unitPricePaise: number): number {
  return Math.round((qtyMilli * unitPricePaise) / 1000);
}

/** "Record sale: 1 kg Potatoes at ₹55/kg = ₹55" */
export function describeSale(p: { product_name: string; qty_milli: number; unit: Unit | string; unit_price_paise: number; total_paise: number }): string {
  return `Record sale: ${formatQty(p.qty_milli, p.unit)} ${p.product_name} at ${formatPaiseShort(p.unit_price_paise)}/${p.unit} = ${formatPaiseShort(p.total_paise)}`;
}

/** Milliseconds from the start of a conversation as "m:ss". Missing or invalid values give "" (never "NaN:NaN"). */
export function formatMs(ms: number | null | undefined): string {
  if (typeof ms !== 'number' || !Number.isFinite(ms)) return '';
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/** Every business is in India: times are shown in IST whatever the viewer's browser time zone is. */
export const BUSINESS_TZ = 'Asia/Kolkata';

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: BUSINESS_TZ });
}

/** Wall-clock time of an event in IST ("3:07:42 am"), for evidence lines that have no offset into a recording. */
export function formatClock(iso: string | null | undefined): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  return dt.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', second: '2-digit', timeZone: BUSINESS_TZ });
}

/** When a transcript line was said: its offset into the recording ("1:05") when known, else its IST clock time. */
export function evidenceTime(startMs: number | null | undefined, at: string | null | undefined): string {
  return formatMs(startMs) || formatClock(at);
}

export function parseQtyInput(s: string): number | null {
  const n = Number(s);
  if (!s.trim() || !Number.isFinite(n) || n <= 0) return null;
  return Math.round(n * 1000);
}
export function parseRupeesInput(s: string): number | null {
  const n = Number(s);
  if (!s.trim() || !Number.isFinite(n) || n < 0) return null;
  return Math.round(n * 100);
}

/** Parse "customer: I need ..." lines for the scripted demo. Lines without a known prefix are skipped. */
export function parseScript(text: string): { role: 'shopkeeper' | 'customer' | 'unknown'; text: string }[] {
  const out: { role: 'shopkeeper' | 'customer' | 'unknown'; text: string }[] = [];
  for (const line of text.split(/\r?\n/)) {
    const m = /^\s*(shopkeeper|customer|unknown)\s*:\s*(.+?)\s*$/i.exec(line);
    if (m) out.push({ role: m[1].toLowerCase() as 'shopkeeper' | 'customer' | 'unknown', text: m[2] });
  }
  return out;
}
