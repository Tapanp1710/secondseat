# WovenWhale environment: limitations and open items

## Blocked
- **Production WovenWhale database.** Creating a second (free) Supabase project was denied by the permission system and was not retried. WovenWhale therefore exists only in the isolated local database `wovenwhale` (docker Postgres, localhost:54330).
  - Production runs with `DATABASE_URL_WOVENWHALE` unset, so it serves only the default organisation, exactly as before.
  - To deploy WovenWhale you would need to:
    1. create an isolated database (needs your approval);
    2. apply migrations 0001–0009 as its owner;
    3. load it with the generator's remote-host guard (`--allow-remote-host <host>`; it refuses a database that holds the Saanjh organisation);
    4. create demo users (`create_demo_users.py --org wovenwhale`) and run `replay_predictions.py --live`;
    5. set `DATABASE_URL_WOVENWHALE` on the existing Render service.
- **Cleaning the local Saanjh copy.** A development probe by the API workstream committed synthetic 0008 rows into the **local** Saanjh database (`localhost:54330/postgres`). The cleanup script `revert_saanjh_probe.sql` (agent scratchpad) was denied by the permission classifier and was deliberately **not** run by any other route. Production Saanjh is not affected.

  **What the cleanup script would do** (inspected, never executed):

  | Statement | Effect |
  |---|---|
  | `delete from ss.payments` | removes all 14,443 probe payment rows |
  | `update ss.orders set campaign_id = null where campaign_id is not null` | clears 1,907 attributions |
  | `delete from ss.campaign_daily`, `delete from ss.marketing_campaigns` | 112 + 2 rows |
  | `delete from ss.expenses`, `ss.incidents`, `ss.discussions` | 102 + 1 + 2 rows |
  | `update ss.shipments set cost = null, attempts = null` | clears probe values |
  | `update ss.decisions set details = '{}' where details <> '{}'` | decision 68 |
  | `update ss.support_tickets set department/assigned_employee_id/first_response_at/csat/root_cause = null` | clears probe values |

  - **Dependencies:** `campaign_daily` and `orders.campaign_id` must go before `marketing_campaigns` (the script orders this correctly); `payments.return_id` references `returns` (unaffected).
  - **Risks:**
    - It deletes and updates whole tables without any marker identifying probe rows. That is only correct on a database where those tables were empty before the probe, which is true locally and would be destructive anywhere else.
    - It is incomplete: it doesn't reset `orders.payment_method`/`shipping_fee`, `shipments.awb`, or `support_tickets.resolution_note`/`carrier`.
    - Never run it against production.
  - **Consequence:** the local Saanjh copy no longer represents "empty 0008 tables". `test_business_api.py::test_empty_0008_sources_are_explicit_not_invented` skips (1 skip in the suite) until the copy is reseeded or cleaned with your approval. The same behaviour holds in CI (fresh database) and in production (empty tables).

## Implemented and tested, but limited
- **Forecasting on WovenWhale:** no production model beats its best simple baseline on this synthetic history (see the integration report). Demand would do better with the retired damped-ETS challenger here, the reverse of Saanjh. The stockout model is worse than climatology (Brier skill −0.42). This is reported, not hidden; no model was changed for WovenWhale.
- **Revenue horizon:** revenue forecasts cover 7 days. Four-week and 28-day questions get the 7-day ledger forecast plus an explicit "I won't extrapolate" sentence.
- **Deterministic planner:** routing is rule-based (regular expressions over intents). It passes the 110-question set, but unseen phrasings can still fall back to memory search. No LLM is used (`LLM_PROVIDER=none`), and no paid API was used.
- **Contribution margin per product:** this isn't recorded; product questions answer on gross margin and say so.
- **Synthetic-data simplifications:**
  - Browse-only web sessions are a 1-in-20 sample (orders, carts and checkouts are complete).
  - `shipment_events` is a milestone feed.
  - `products.supplier_id` is the supplier as of 10 Nov, so the validator warns on 52 POs placed with an earlier supplier.
  - The business makes an operating loss by design (growth-stage brand).
- **Memory provenance:** some narrative memory items (objectives, cohort events) have no single source row. The assistant now cites the memory item itself in that case, rather than a non-existent row.
- **Organisation registry:** a fixed config list (see `WOVENWHALE_TENANT_ISOLATION.md`), not a self-service tenant system.

## Not done
- Voice on a physical device (see `VOICE_DEVICE_TEST.md`).
- Production smoke checks for WovenWhale (no production WovenWhale database).

## Found in the readiness phase
- **Saanjh generator timestamp quirk (pre-existing; production data not touched).** 5,883 of Saanjh's same-day shipments have `shipped_at` up to about 13 h *before* `placed_at`: the ship day is right, but the hour is drawn independently. The production Saanjh dataset has the same property. It isn't fixed: this phase forbids touching production data, and changing the Saanjh generator would change CI data. It doesn't affect daily aggregates. The WovenWhale validator therefore isn't run on Saanjh data.
- **Stockout calibration needs history.** `stockout-mc-platt-1.2` refits on earlier forecasts whose windows have closed, and falls back to the raw Monte Carlo probability when there are fewer than 100 pairs.
  - In WovenWhale's replay, the early cutoffs (raw fallback) score badly: overall skill vs climatology is −11.5%, the earlier half −102%, the later half **+27%**.
  - On Saanjh it beats every baseline (+18% vs the raw model).
  - Production ledgers already hold 840 pairs, so live forecasts would be calibrated from the start.
- **Demand:** on WovenWhale, damped ETS beats the historical average on the test half (MAE 4.87 vs 5.49). A per-organisation model choice wasn't pre-registered, so it waits for the next block of cutoffs.
- **Revenue:** n = 20 per organisation. The UI now flags this as *insufficient evidence*. Neither direction is supported statistically.
- **Timeline advance is CLI-only:** `simulate_business_week.py`, always rolled back. There's no UI control for it.
- **Browser automation on this machine** timed out intermittently under memory pressure during the manual review. Playwright (29/29) covers the flows reliably.
