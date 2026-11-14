# Database schema (`ss`)

Source of truth: `database/migrations/0001`–`0007` (0003 pins function search_path, 0004 indexes FKs, 0005 adds alerts/notes, 0006 widens the scenario kind check, 0007 adds the `revenue` prediction domain, the `organisation` entity type and three scenario kinds — CHECK constraints only).

| Group | Tables | Notes |
|---|---|---|
| Settings & people | `org_settings`, `employees`, `app_users` | `org_settings` holds `sim_start`, `sim_as_of`, banner, generator seed/version |
| Commerce | `suppliers`, `products`, `customers`, `promotions`, `orders`, `order_items` | money in INR `numeric`; order lines keep unit cost for margin |
| Inventory & supply | `inventory_snapshots` (PK date+product), `inventory_movements`, `purchase_orders` | `available = on_hand − reserved`; PO `promised_on` vs `received_on` drives reliability |
| Fulfilment & service | `shipments`, `shipment_events`, `returns`, `support_tickets` | lateness = delivered (IST date) after `promised_by` |
| Memory | `meetings`, `decisions`, `commitments`, `memory_items` | `memory_items` is the searchable index (`tsvector` + GIN), each row points to `source_table/source_id` with `entities` and `evidence` JSON |
| Ledger | `predictions`, `prediction_evaluations`, view `prediction_status` | append-only, hash-chained; status derived, never stored |
| Product activity | `decision_reviews`, `scenario_runs`, `conversations`, `messages`, `audit_events` | reviews: analysis frozen by trigger; scenarios: `is_hypothetical` CHECK true; audit: append-only |
| Early warning (0005) | `alerts`, `alert_events` | one row per `dedup_key`; identity columns frozen by trigger, no DELETE; `ss_api` may update only status/snapshot columns; every change also in append-only `alert_events` |
| Decision follow-up (0005) | `decision_review_notes` | append-only outcomes, lessons, follow-up dates |
| Contributed memory (0005) | `memory_notes` | append-only; corrections are new rows with `supersedes` (UNIQUE → a single chain) or `retracted`; `epistemic_status` (observed requires evidence, CHECK); `min_role`; `valid_from/valid_until`; `content_hash` for dedup; tsvector search |

## Ledger mechanics
- `tg_predictions_chain` / `tg_evaluations_chain` (BEFORE INSERT, SECURITY DEFINER): take `pg_advisory_xact_lock`,
  set `seq = last+1`, `prev_hash = last.hash` (genesis = 64 zeros), `recorded_at = clock_timestamp()`,
  `hash = sha256(prediction_payload(row))`. Client-supplied values for these columns are overwritten.
- Payload = `concat_ws('|', …)` of every column in a fixed order with UTC timestamps (`prediction_payload`,
  `evaluation_payload`).
- CHECKs: `data_cutoff ≤ issued_as_of`, `target_start > data_cutoff::date`, probabilities in [0,1].
- Evaluations rejected if `observed_through < target_end` or the prediction already has one (UNIQUE).
- `tg_reject_mutation` blocks UPDATE/DELETE (row) and TRUNCATE (statement); grants also withhold them.
- `ss.verify_ledger()` returns rows only for hash mismatches, broken links or sequence gaps.

## Roles
`ss_api` (deployed), `ss_seeder` (local seeding), owner (migrations). RLS enabled on all tables with policies only for
the two app roles; `anon`/`authenticated` revoked. Details in docs/SECURITY.md.
