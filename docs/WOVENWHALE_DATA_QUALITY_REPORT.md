# WovenWhale (Simulated): data quality report

Run: `python -m database.seed.wovenwhale --reset` with seed 20261110, scale 1.0, generator
`ww-1.0.0`, loaded into the isolated local `wovenwhale` database on 2026-11-14. Generation 4.2 s,
load 15.5 s (20.1 s end to end); peak Python heap about 110 MB. ALL DATA IS SYNTHETIC.

## Counts
| Table | Rows | Table | Rows |
|---|---:|---|---:|
| employees | 50 | shipments | 9,653 |
| suppliers | 32 | shipment_events | 21,478 |
| products | 64 | returns | 1,175 |
| product_variants | 258 | payments | 11,682 |
| customers | 2,296 | support_tickets | 2,080 |
| promotions | 26 | web_events | 84,418 |
| marketing_campaigns | 95 | expenses | 2,038 |
| campaign_daily | 2,126 | meetings | 156 |
| orders | 10,214 | decisions | 175 |
| order_items | 16,842 | commitments | 342 |
| inventory_snapshots | 10,994 | incidents | 220 |
| inventory_movements | 8,398 | discussions | 3,115 |
| purchase_orders | 550 | memory_items | 749 |

Orders placed 2026-05-13 … 2026-11-10 (web 5,034, app 3,543, marketplace 1,623, wholesale 14;
prepaid 6,773, COD 3,441). Payments: 9,819 succeeded charges, 529 failed attempts, 44 duplicate
captures (auto-reversed), 1,290 refunds. Returns: 1,058 refunded, 28 received, 52 requested,
37 rejected.

## Reconciliation totals (from `ss.finance_daily`, each equal to its source table)
| Measure | INR |
|---|---:|
| Gross revenue (non-cancelled orders) | 2,22,95,929 |
| Discounts | 19,37,839 |
| Net sales | 2,03,58,090 |
| Refunds (succeeded) | 18,46,587 |
| Net revenue | 1,85,11,503 |
| COGS (net of refunded returns) | 92,56,815 |
| Gross profit | 92,54,688 |
| Marketing spend (`campaign_daily`) | 31,21,455 |
| Courier cost (`shipments.cost`) | 7,80,507 |
| Gateway fees | 2,15,443 |
| Operating expenses (`expenses`) | 1,72,24,975 |
| Shipping fees collected | 1,15,434 |

The simulated business is loss-making after opex (a growth-stage D2C brand); this is intended.

## Validator (`scripts/validate_dataset.py`)
108 PASS, 1 WARN, 0 FAIL, 0 SKIP. Groups: referential integrity, duplicates, date windows and
parent-before-child ordering, order state transitions, money (exact line sums, charges vs
net + shipping, refunds vs charges and returns, failed attempts before success), finance_daily
reconciliation, inventory (no negatives, daily snapshot = previous + movements, variants sum to
product on_hand, inbound = open POs), suppliers/POs, shipment-event chronology, campaigns
(clicks ≤ impressions, spend ≤ budget, attribution within campaign dates + 7 days), decision
details and outcome evidence, citation resolution (every `{table,id}` in memory, discussions,
incidents and decision details resolves), ledger (`verify_ledger()` = 0 rows, evaluations after
target_end), RLS on every `ss` table.

WARN: 52 purchase orders were placed with a supplier other than the product's current
`supplier_id` — expected: products record the unit used at `as_of`, and earlier POs went to the
previous unit (supplier switches are decisions in the record).

## Prediction ledger (`scripts/replay_predictions.py --live`)
2,795 predictions, 2,618 evaluations, chain verified (0 problems). Demand 1,364 (1,304 evaluated,
WAPE 0.42), stockout 880 (840 evaluated, Brier 0.089 vs climatology 0.056), supplier delay 530
(454 evaluated, Brier 0.136), revenue 21 (20 evaluated, WAPE 0.17). Replay took about 10 s.

## Causal chains present in the records
| Chain | Key records |
|---|---|
| (a) creator campaign → stockout → late supplier → switch | campaign `IG-INF-IKAT-JUL` (6–26 Jul, ROAS 2.87); SKU `SH-IKT-001` at zero availability 13 Jul–9 Aug (26 days); planner run missed 1–12 Jul; POs `PO-0133`, `PO-0151`, `PO-0158` from `NGU` 14 days late; decisions #56 (expedite, failed), #84 (move to `SAW`, +9% cost, success) |
| (b) linen overstock → discount debate | category `Linen Shirts`; promotion `LINEN15` (1–14 Sep); decision #98 (15% not 25%, partial: units +, small working-capital release); thread with proposes/opposes/supports/concludes and a measured outcome post |
| (c) courier degradation | `Ekart` late rate 6–12% May–Jul, 21% Aug (degrades from 15 Aug), 34–41% Sep–Nov; decision #130 shifts volume from 24 Sep (partial) |
| (d) bad release | `r2026.09.08` (8–17 Sep): payment_failed spike, checkout conversion drop, critical website incident; decisions #112 (ship, reversed) and #127 (rollback, success) |
| (e) XL batch defect | `SH-KLM-004` XL from supplier `KSC`; returns size_issue/quality; quarantine write-off `QC-QUARANTINE`; decision #114 (success) |
| (f) revenue softness / margin | net sales fall three weeks running (weeks of 13, 20, 27 Jul: INR 8.02 → 7.13 → 7.09 → 5.43 lakh) while July (30.4 lakh) beats June (29.8 lakh); sitewide `RAINY30` and `FESTIVE20` erode margin |
| (g) marketing efficiency | `PS-SHIRTS-*` CPC rising, ROAS 1.52 (Jun) → 0.50 (Oct); `IG-REELS-FESTIVE-TEASER` 41,685 clicks, 26 orders (ROAS 0.59); `EM-JAMDANI-HERITAGE` 679 clicks, 16 premium orders (ROAS 84); decision #147 |
| (h) high-value customers lapse | 48 top spenders stop ordering 11–24 Sep; `customer_metrics` shows 96 customers with net_sales ≥ 8,000 and no order since 25 Sep; win-back decision #161 pending |
| (i) seasonality and misleading signals | monsoon dip, Navratri/Diwali peak, post-Diwali lull; wholesale order `WW260818-04583` (linen) misread as recovery in a contradicted discussion |

Decision outcomes (175): success 72, partial 29, failed 26, unevaluable 12, reversed 7,
obsolete 4, pending 25. Discussions: 2,204 verified, 762 unverified, 165 contradicted.

## Known simplifications
- One colour per product; size-level stock but product-level snapshots and movements (as the forecasting engine expects).
- The release defect removes some web/app orders before they are created; those sessions exist only in `web_events`.
- Ticket first-response times are modelled from load per agent; agents are not scheduled by shift.
- Salaries are flat monthly amounts; no taxes, GST input credit or payouts are modelled.
- Fixed 2026 calendar anchors (festivals, releases, campaigns): changing `--start/--as-of` moves the window, not those dates.
- Decision outcome classes come from measured windows with fixed targets; small samples are marked `unevaluable`. The outcome-class mix (48/19/17/8/5/3% of non-pending) differs somewhat from the 40/25/15/8/7/5 aim because it is measured, not assigned.

## Machine-readable report and integration re-check (14 Nov 2026)
- `docs/wovenwhale_data_quality.json` (from `scripts/wovenwhale_quality_report.py`) records:
  - generator seed and configuration;
  - per-table rows and SHA-256;
  - dataset fingerprint `f8334f1b488b4919937bfb76d6422fb8d9e131e73d68a3b3ae2da60b2c49f83a` over 189,242 rows;
  - order date range 2026-05-13..2026-11-10;
  - live-versus-manifest differences (none);
  - the full validator result list;
  - unresolved items (one WARN: 52 POs placed with an earlier supplier, expected).
- **Reproducibility:** a fresh `--dry-run` with the same seed produced identical SHA-256 for all 26 tables.
- **Independent reconciliations** (SQL written separately from the validator), all with 0 differences:
  - lines sum to order gross and net;
  - prepaid charges equal net plus shipping;
  - refunds never exceed charges;
  - refunded returns match their refund payments;
  - variant stock sums to product stock;
  - no delivery before dispatch;
  - `finance_daily` equals its sources (net sales ₹2,03,58,090.04; refunds ₹18,46,586.60; marketing ₹31,21,454.66).
- **Validation was re-run after the integration tests and rehearsal wrote application records** (conversations, a decision review, scenario runs): still 0 failures.

## Readiness-phase regeneration (15 Nov 2026)
Manual review found two generator consistency defects. Both are fixed, and each now has a validator check:
1. Commitments of decisions with a **measured** outcome were still `open`/`missed` (74). They are now `done` when a decision was implemented and measured, and `missed` for obsolete decisions.
2. Escalated support tickets stayed open for up to 166 days (16 older than 30 days). Escalations now close within a month.

The random draws are unchanged, so every other row is identical except the dependent discussions (3,131 → 3,115) and memory items (749 → 750).
- **New totals:** 189,227 rows, fingerprint `ff62d50382f7c9a7178d4c4a27dd6247ab93be0ce5dc5dbb3894845fd865712e`.
- **Validator:** **110 pass, 1 warn, 0 fail** (`docs/wovenwhale_data_quality.json`).
- The finance reconciliation is unchanged.
