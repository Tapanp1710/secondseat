# WovenWhale (Simulated): data dictionary

All money is INR, `numeric(…,2)`, tax-inclusive. Timestamps are `timestamptz` generated in IST
(+05:30); "day" means the IST calendar day. Window: `sim_start` 2026-05-13 to `sim_as_of`
2026-11-10 (182 days). ALL DATA IS SYNTHETIC.

## Reference
| Table | Columns used | Notes |
|---|---|---|
| `org_settings` | key, value | org_name, org_tagline, sim_start, sim_as_of, synthetic_banner, generator_seed, generator_version, dataset_manifest (JSON: scale + rows/sha256 per table), web_events_sampling |
| `employees` | id, name, title, department, email | 50 rows; ids 26–27 are festive contract agents who join on 28 Sep / 5 Oct (salary from then) |
| `suppliers` | id, code, name, city, state, speciality, base_lead_days, onboarded_on | ids 1–11 garment units, 12–21 weavers, 22–25 dyers/processors, 26–29 packaging, 30–32 trims |
| `products` | id, sku, name, category, fabric, supplier_id, unit_cost, list_price, launched_on, reorder_point, reorder_qty, lifecycle, subcategory, audience, season, description, rating, review_count, status, lead_days, mrp | `supplier_id` = garment unit used for new POs at `as_of`; `list_price` = selling price at `as_of` (history is in `order_items.unit_price`); `reorder_point`/`reorder_qty` = planner policy at `as_of`; `lifecycle` core/seasonal/new/clearance (clearance = archived) |
| `product_variants` | id, product_id, variant_sku, size, colour, stock_on_hand, is_active | Σ stock_on_hand per product = latest snapshot on_hand |
| `customers` | id, code, name, city, state, segment, acquired_on, channel, email, loyalty_tier | see derivations |
| `promotions` | id, code, name, starts_on, ends_on, discount_pct, scope_category, owner_id, rationale, outcome_summary | scope_category NULL = sitewide/coupon; outcome_summary measured from orders |

## Commerce
| Table | Columns | Rules |
|---|---|---|
| `orders` | id, order_no, customer_id, placed_at, channel, status, promotion_id, gross_amount, discount_amount, net_amount, ship_city, ship_state, campaign_id, shipping_fee, payment_method | gross = Σ qty·unit_price; net = gross − discount (merchandise only); shipping_fee 99 if net < 999 (0 wholesale); ids follow placed_at |
| `order_items` | id, order_id, product_id, qty, unit_price, unit_cost, discount, line_total, variant_id | line_total = qty·unit_price − discount; Σ line_total = net exactly; order discount allocated by largest remainder in paise |
| `payments` | id, order_id, occurred_at, kind, method, status, amount, gateway_fee, return_id, failure_reason, reference | prepaid: 0–2 `failed` attempts then one `succeeded` charge = net + shipping; COD: `succeeded` charge at delivery only; `duplicate_reversed` = auto-reversed duplicate capture (never revenue); refunds: cancelled prepaid (full), RTO prepaid (full, when back at warehouse), returns (= refund_amount, `return_id`). gateway_fee ≈ 2% of web/app prepaid charges, 0 for COD, wallet (marketplace) and bank transfer |
| `shipments` | id, order_id, carrier, shipped_at, promised_by, delivered_at, status, cost, attempts, awb | promised_by = order day + 1 + zone SLA (local 2, metro 3, tier2 5, remote 7) (+3 if backordered); late = delivered IST date > promised_by; cost = carrier rate × zone × units (+28 COD, ×1.9 for RTO) |
| `shipment_events` | id, shipment_id, event_at, event_type, location, note | milestone feed: created (pending only), picked_up, in_transit (hub scan on remote or delayed parcels), delivery_attempt_failed, out_for_delivery (re-attempt), delivered, rto_initiated, rto_delivered |
| `returns` | id, order_id, order_item_id, product_id, requested_at, reason, status, refund_amount, refunded_at | requested 1–10 days after delivery; received 3–6 days later; refunded 1–3 days after receipt; rejected ≈4%; refund_amount = line_total (what was paid for the line, never shipping) |
| `inventory_snapshots` | snapshot_date, product_id, on_hand, reserved, available, inbound | end of day; available = on_hand − reserved; on_hand(d) − on_hand(d−1) = Σ movements on d |
| `inventory_movements` | id, product_id, moved_at, kind, qty, reference | sale (−, DISPATCH-yyyymmdd), receipt (+, PO-nnnn), return (+, RETURNS-…, includes RTO restock), adjustment (±, CYCLE-COUNT), write_off (−, DAMAGE or QC-QUARANTINE) |
| `purchase_orders` | id, po_no, supplier_id, product_id, qty, unit_cost, ordered_on, promised_on, received_on, status, notes | status open/in_transit/received/cancelled; in_transit = expected within 4 days of as_of; notes explain delays and alternate suppliers |

## Marketing and web
| Table | Columns | Rules |
|---|---|---|
| `marketing_campaigns` | id, code, name, channel, objective, audience, starts_on, ends_on, budget, owner_id, promotion_id, notes | always-on families are monthly (`PS-SHIRTS-2609` = Sep 2026); budget ≥ total spend |
| `campaign_daily` | campaign_id, day, spend, impressions, clicks | clicks = spend / CPC, impressions = clicks / CTR; no stored conversions |
| `web_events` | id, occurred_at, session_id, customer_id, event_type, page, product_id, campaign_id, order_id, device, site_release | session prefixes: `S` order session, `A` checkout abandoned, `C` cart only, `R` checkout lost to a release defect, `O` out-of-stock product view, `B` browse-only (1-in-20 sample) |

Derived (views, never stored): `finance_daily`, `customer_metrics`, `campaign_performance`.
ROAS = attributed_net_sales / spend; CAC = spend / new_customers; checkout conversion =
sessions with `order_created` / sessions with `checkout_started`.

## Operations and memory
| Table | Notes |
|---|---|
| `support_tickets` | categories: order_tracking, late_delivery, returns, refunds, size_exchange, product_quality, payment_problem, website_issue, product_availability, complaint, positive_feedback. `department` = Customer Support unless escalated (Delivery, Finance, Website Operations, Inventory, Procurement, Warehouse); `first_response_at` depends on tickets per available agent; `csat` 1–5 for ~60% of resolved tickets; `carrier` on delivery tickets |
| `expenses` | opex only. Excludes COGS (`order_items.unit_cost`), ad spend (`campaign_daily`), courier (`shipments.cost`), gateway fees, refunds |
| `incidents` | opened/resolved, kind, severity, root_cause, impact, status, owner, entities, evidence |
| `meetings` | weekly business review (Mon), fortnightly department meetings, monthly leadership review, war-rooms |
| `decisions` | `details` keys: category, problem, evidence, alternatives, chosen_option, rejected_alternatives [{option, reason}], expected_outcome, expected_financial_impact_inr, expected_operational_impact, risks, assumptions, confidence, review_on, recommended_by (employee id), opposed_by [employee ids], outcome_class, outcome_evidence, variance {text, metric, expected, actual, unit, …}, lessons_learned. `actual_outcome` is computed from transactions after the decision |
| `commitments` | decision follow-ups and supplier delivery promises (PO due dates; done/missed from receipts) |
| `discussions` | `stance` proposes/supports/opposes/informs/questions/concludes; `verification`: verified = borne out by records, contradicted = records show otherwise (e.g. "NGU has always been on time" vs late PO rows), unverified = opinion or not yet observable |
| `memory_items` | ids `meeting:N`, `decision:N`, `commitment:N`, `supplier_commitment:N`, `event:incident-N`, `event:hv-lapse`, `escalation:N`, `objective:N` |

Evidence citations are `{table, id, label}`; composite ids: `inventory_snapshots` → `"<product_id>:<YYYY-MM-DD>"`, `campaign_daily` → `"<campaign_id>:<YYYY-MM-DD>"`.

## Customer derivations
- `segment` (stored, at `as_of`): `wholesale` for trade accounts; `loyal` ≥ 5 non-cancelled orders in the record; `repeat` 2–4 orders, or acquired before `sim_start` (earlier history is outside the record); else `new`.
- `loyalty_tier` (stored): non-cancelled net sales in the record < 4,000 none; < 10,000 silver; < 20,000 gold; else platinum.
- Derived from `ss.customer_metrics` (+ orders/returns) — not stored:
  - high-value: `net_sales >= 10000`
  - inactive: `last_order_at < sim_as_of - 60 days` (or no order in the record)
  - churn-risk: high-value and `last_order_at` 42–90 days before `sim_as_of`
  - discount-sensitive: ≥ 60% of the customer's non-cancelled orders have `discount_amount > 0`
  - high-returns: `refunds / net_sales >= 0.25` with ≥ 2 orders
