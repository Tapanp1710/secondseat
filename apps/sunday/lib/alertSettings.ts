// Alert settings the API accepts (routers/sunday_ops.py AlertSettingsIn, sunday/proactive.py save_settings).
// Whole numbers within these ranges, except the reorder level multiplier: 1.0..10.0 with one decimal.
export const ALERT_RANGES: Record<string, [number, number]> = {
  low_stock_days_cover: [1, 60],
  sales_change_pct: [5, 500],
  decision_age_hours: [1, 720],
  price_deviation_pct: [1, 100],
  cooldown_hours: [1, 720],
  reorder_cover_days: [1, 90],
  reorder_level_multiplier: [1, 10],
};
export const ALERT_EDITABLE = Object.keys(ALERT_RANGES);
/** Settings that take one decimal place instead of a whole number. */
export const ALERT_DECIMAL = new Set(['reorder_level_multiplier']);
export const ALERT_LABEL: Record<string, string> = {
  reorder_cover_days: 'Reorder: days of demand to cover',
  reorder_level_multiplier: 'Reorder: multiple of the low-stock level',
};

const label = (k: string) => ALERT_LABEL[k] ?? k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
export const alertLabel = label;

/** Validates the editable settings. Returns either the body to send or the problems to show; never silently drops a value. */
export function validateAlertSettings(vals: Record<string, unknown>): { body: Record<string, number>; errors: string[] } {
  const body: Record<string, number> = {};
  const errors: string[] = [];
  for (const k of ALERT_EDITABLE) {
    if (!(k in vals)) continue;
    const v = vals[k];
    const [lo, hi] = ALERT_RANGES[k];
    if (v === null || v === undefined || v === '' || typeof v !== 'number' || !Number.isFinite(v)) { errors.push(`${label(k)}: enter a number.`); continue; }
    if (ALERT_DECIMAL.has(k)) {
      if (Math.abs(v * 10 - Math.round(v * 10)) > 1e-9) { errors.push(`${label(k)}: use at most one decimal place.`); continue; }
    } else if (!Number.isInteger(v)) { errors.push(`${label(k)}: use a whole number.`); continue; }
    if (v < lo || v > hi) { errors.push(`${label(k)}: must be between ${lo} and ${hi}.`); continue; }
    body[k] = ALERT_DECIMAL.has(k) ? Math.round(v * 10) / 10 : v;
  }
  return { body, errors };
}
