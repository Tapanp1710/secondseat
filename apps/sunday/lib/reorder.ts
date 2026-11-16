// Reorder explanation and settings (owner decision 3). The quantity always comes from the API's one shared calculation
// (analytics.reorder_calc); this file only explains its inputs and validates the settings exactly as the API does.
import type { ProductReorder, ProductReorderPatch, ReorderCalc, Unit } from './api';
import { formatQty } from './format';

const WHOLE_UNITS = new Set(['piece', 'pack']);

/** The inputs behind a suggested order, in the order a person reads them. Never adds an input the API did not send. */
export function reorderBreakdown(c: ReorderCalc): [string, string][] {
  const q = (m: number) => formatQty(m, c.unit);
  const rows: [string, string][] = [];
  rows.push(['Daily rate', c.basis === 'no_sales_history'
    ? `0 (no completed sales in the last ${c.window_days} days)`
    : `${q(c.daily_rate_milli)}/day = ${q(c.sold_milli)} sold ÷ ${c.history_days} day${c.history_days === 1 ? '' : 's'}`]);
  rows.push(['Sales history', `${c.history_days} of ${c.window_days} days${c.first_record ? ` (first record ${c.first_record})` : ''}`]);
  rows.push(['Demand', `${q(c.demand_milli)} for ${c.cover_days} days`]);
  rows.push(['Low-stock level', `${c.level_multiplier} × ${q(c.low_stock_milli)} = ${q(c.level_target_milli)}`]);
  rows.push(['Target', `${q(c.target_milli)} (the larger of the two)`]);
  rows.push(['Usable stock', c.reserved_milli ? `${q(c.usable_stock_milli)} (${q(c.stock_milli)} on hand − ${q(c.reserved_milli)} reserved)` : q(c.usable_stock_milli)]);
  rows.push(['Confirmed incoming', q(c.incoming_milli)]);
  if (c.draft_po_milli) rows.push(['Draft purchase orders', `${q(c.draft_po_milli)} in ${c.draft_po_count} draft${c.draft_po_count === 1 ? '' : 's'} (not subtracted: never sent)`]);
  rows.push(['Need', q(c.need_milli)]);
  rows.push(['Pack size', c.pack_size_milli ? q(c.pack_size_milli) : WHOLE_UNITS.has(c.unit) ? `none (whole ${c.unit}s)` : 'none (exact quantity)']);
  rows.push(['Order', q(c.suggested_qty_milli)]);
  return rows;
}

export type ReorderForm = { cover: string; mult: string; pack: string };

export function reorderFormFrom(p: ProductReorder): ReorderForm {
  return {
    cover: p.reorder_cover_days === null || p.reorder_cover_days === undefined ? '' : String(p.reorder_cover_days),
    mult: p.reorder_level_multiplier === null || p.reorder_level_multiplier === undefined ? '' : String(p.reorder_level_multiplier),
    pack: p.pack_size_milli === null || p.pack_size_milli === undefined ? '' : String(p.pack_size_milli / 1000),
  };
}

/** Product reorder overrides as the API validates them (routers/sunday.py ProductPatch, analytics.set_product_reorder_rule):
 * cover days a whole number 1..90, multiplier 1.0..10.0 with one decimal, pack size > 0 (whole units for piece/pack).
 * An empty box clears the override (null). Only changed fields are sent. */
export function validateProductReorder(f: ReorderForm, current: ProductReorder, unit: Unit | string): { body: ProductReorderPatch; errors: string[] } {
  const errors: string[] = [];
  const body: ProductReorderPatch = {};
  const cover = f.cover.trim();
  if (cover === '') { if (current.reorder_cover_days !== null) body.reorder_cover_days = null; }
  else if (!/^\d+$/.test(cover) || +cover < 1 || +cover > 90) errors.push('Cover days: a whole number from 1 to 90, or empty to use the business setting.');
  else if (+cover !== current.reorder_cover_days) body.reorder_cover_days = +cover;

  const mult = f.mult.trim();
  if (mult === '') { if (current.reorder_level_multiplier !== null) body.reorder_level_multiplier = null; }
  else if (!/^\d+(\.\d)?$/.test(mult) || +mult < 1 || +mult > 10) errors.push('Level multiplier: 1.0 to 10.0 with at most one decimal, or empty to use the business setting.');
  else if (+mult !== current.reorder_level_multiplier) body.reorder_level_multiplier = +mult;

  const pack = f.pack.trim();
  if (pack === '') { if (current.pack_size_milli !== null) body.pack_size_milli = null; }
  else {
    const n = Number(pack);
    const milli = Math.round(n * 1000);
    if (!/^\d+(\.\d{1,3})?$/.test(pack) || !Number.isFinite(n) || milli <= 0) errors.push(`Pack size: a quantity in ${unit} greater than 0, or empty for no pack.`);
    else if (milli > 10_000_000_000) errors.push('Pack size is too large.');
    else if (WHOLE_UNITS.has(String(unit)) && milli % 1000) errors.push(`Pack size: a whole number of ${unit}s.`);
    else if (milli !== current.pack_size_milli) body.pack_size_milli = milli;
  }
  return { body: errors.length ? {} : body, errors };
}
