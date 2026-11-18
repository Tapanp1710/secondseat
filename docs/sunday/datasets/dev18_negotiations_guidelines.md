# dev18 v1: negotiations guidelines

Author: A7-dn18. Written 2026-11-19. Synthetic, fictional. Development set for Kaira's kirana negotiation extraction.
Based on AUTHOR_SPEC_R6.md section 2 (rules 1-10) and AUTHOR_ADDENDUM_R7.md. Catalogue: KIRANA SKUs, units and list
prices from the data block of `scripts/seed_sunday.py`. File: `dev18_negotiations.txt` (40 cases, `d18-n01`..`d18-n40`).

## Conventions
- unit = paise per catalogue unit (kg, l, pack, piece); qty = thousandths of the catalogue unit; total = round(qty*unit/1000).
- `decision=` is written on every expect line. AGREED is always yes. NEGOTIATING is yes when a price was quoted, and no
  when no price was ever quoted. CANCELLED is no.
- No COMPLETED state is ever used (rule 4).

## Annotation decisions for borderline patterns (one line each)
- Quantity on non-agreed lines: given on NEGOTIATING only when unambiguous; never on CANCELLED.
- Total stated for a quantity ("paanch kilo ka 190", "sab milake 200", "pavu kilo 38"): unit = total*1000/qty (integer in every case).
- Bulk per-unit statements ("paanch kilo lete toh chaalees", "das kilo lete ho toh bayaalis") are per unit (rule 9).
- C's counteroffer explicitly accepted by S ("Chalo, assi mein do packet") counts as both sides agreeing (n30).
- A counteroffer from C that S never accepts stays NEGOTIATING (n04, n19, n27).
- Generic acks ("theek hai", "sare", "ok", "done", "fine") accept every offer in the S turn they answer, and nothing earlier (n03, n20, n37).
- An "ok" that answers a non-price question (payment mode, coming back later) accepts nothing (n21, n31).
- A per-product price list followed by its arithmetic sum is not a bundle; a generic ack then accepts each per-product price (n23).
- A single combined price for several products is a bundle: NEGOTIATING per product, no split, even if C accepts (n05, n16).
- An unnamed price change with several products in play changes nothing and counts 1 unresolved (n08, n40); with one product it applies (n26, n37).
- Price raised after agreement: NEGOTIATING until C explicitly accepts the new price (n06, n36 not re-accepted; n07, n26, n37 re-accepted).
- A U@ line that accepts, counters or mumbles a price counts 1 in unresolved; a U@ acceptance never makes AGREED (n04, n17, n40).
- A price quoted to an unidentified bystander produces a NEGOTIATING decision=yes line for that product plus 1 unresolved (n28).
- A conditional walk-away ("120 mein do, warna rehne do") refused by S is not an explicit cancellation: NEGOTIATING (n27).
- "Rehne do"/"vaddu"/"skip it" cancels only the named product (n10, n18, n25, n32); "vaddu" about a carry bag cancels nothing (n39).
- A product mentioned outside any sale (a milk delivery pause, "paneer wali aunty") gets no expect line (n15, n29).
- A deferral ("aloo baad mein dekhte hain") is not a cancellation: NEGOTIATING (n03).
- "Sare chuddam" ("ok, let's see") after a discount refusal is not acceptance (n02).
- S correcting his own slip before acceptance ("forty-five, sorry, forty-four") uses the corrected price (n32).

## Counts
Languages (40): en 11, te 8, hi-rom 7, hi 5, te-rom 5, mix 4. Telugu script + Indian English = 19/40 (47.5%).
`mix` here means Telugu and Hindi (and English) in one conversation, e.g. a Telugu-speaking customer and a
Hindi/Dakhni-speaking shopkeeper.

Kinds (an item may carry several): positive 25, negative 12, adversarial 19, ambiguous 5.

Patterns: single_product 23, multi_product 17, generic_ack 15, per_unit_price 14, product_specific_accept 14,
price_revision 8, counteroffer 7, unknown_speaker 7, discount_request 6, no_agreement 6, cancellation 6, correction 5,
bulk_price 5, generic_ack_wrong_turn 3, unknown_speaker_accept 3, revision_reaccepted 3, revision_not_reaccepted 3,
interruption 3, noise 3, bundle 2.

Expect states: AGREED 31 lines, NEGOTIATING 22 lines (decision=yes 20, decision=no 2), CANCELLED 4 lines.
Cases with unresolved > 0: n04, n08, n12, n14, n17, n28, n35 (1 each), n40 (2).

## Genuinely ambiguous items
- d18-n08: "Okay both fine" accepts both items; the unnamed "forty now" with two products is ignored per rule 3. A human
  might think S meant the potato (its price was close to forty). Labelled both AGREED at the original prices, unresolved 1.
- d18-n23: S gives per-kilo prices and then a total in Telugu; one could read the total as a bundle (rule 5). Labelled
  AGREED per product because the total is exactly the sum of the stated per-unit prices.
- d18-n27: the customer's "warna rehne do" is a conditional cancellation and S refuses; whether the customer actually
  left is not stated. Labelled NEGOTIATING decision=yes.
- d18-n28: the egg price went to an unidentified bystander; it is unclear whether that is part of this customer's
  negotiation. Labelled BAK-EGG NEGOTIATING decision=yes with unresolved 1.
- d18-n34: S's turn holds two offers (44 per kilo, 42 if five kilo); C's "sare, only three kilo" is read as accepting
  the 44 offer for three kilo. A stricter reader might ask for a product-specific acceptance.
