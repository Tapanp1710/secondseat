// Alert settings the API accepts (routers/sunday_ops.py AlertSettingsIn): whole numbers within these ranges.
export const ALERT_RANGES: Record<string, [number, number]> = {
  low_stock_days_cover: [1, 60],
  sales_change_pct: [5, 500],
  decision_age_hours: [1, 720],
  price_deviation_pct: [1, 100],
  cooldown_hours: [1, 720],
};
export const ALERT_EDITABLE = Object.keys(ALERT_RANGES);

const label = (k: string) => k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

/** Validates the editable settings. Returns either the body to send or the problems to show; never silently drops a value. */
export function validateAlertSettings(vals: Record<string, unknown>): { body: Record<string, number>; errors: string[] } {
  const body: Record<string, number> = {};
  const errors: string[] = [];
  for (const k of ALERT_EDITABLE) {
    if (!(k in vals)) continue;
    const v = vals[k];
    const [lo, hi] = ALERT_RANGES[k];
    if (v === null || v === undefined || v === '' || typeof v !== 'number' || !Number.isFinite(v)) { errors.push(`${label(k)}: enter a number.`); continue; }
    if (!Number.isInteger(v)) { errors.push(`${label(k)}: use a whole number.`); continue; }
    if (v < lo || v > hi) { errors.push(`${label(k)}: must be between ${lo} and ${hi}.`); continue; }
    body[k] = v;
  }
  return { body, errors };
}
