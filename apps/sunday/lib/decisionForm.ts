// Validation for the decision "Edit" form. The API requires qty_milli in 1..1,000,000 and unit_price_paise in 1..10,000,000.
export const MAX_QTY_MILLI = 1_000_000;
export const MAX_PRICE_PAISE = 10_000_000;

/** A zero price is not a sale price: the API refuses it, so the form does too. */
export function positivePaise(p: number | null): number | null {
  return p !== null && p > 0 ? p : null;
}

/** Why the edited values cannot be saved, or '' when they can. Shown next to the disabled Save button. */
export function editError(qtyText: string, priceText: string, qtyMilli: number | null, pricePaise: number | null): string {
  if (!qtyText.trim()) return 'Enter a quantity.';
  if (qtyMilli === null) return 'Quantity must be a number greater than 0.';
  if (qtyMilli > MAX_QTY_MILLI) return 'Quantity is too large (at most 1000).';
  if (!priceText.trim()) return 'Enter a price.';
  if (pricePaise === null) return 'Price must be a number greater than 0.';
  if (pricePaise > MAX_PRICE_PAISE) return 'Price is too large (at most ₹1,00,000).';
  return '';
}
