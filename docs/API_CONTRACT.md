# SecondSeat API contract (v1)

Base path: `/api`. JSON everywhere. The browser calls the API **same-origin** through a
Next.js rewrite (`/api/*` → `${API_ORIGIN}/api/*`), so the session cookie is first-party.

Auth: `POST /api/auth/login` sets an httpOnly, Secure, SameSite=Lax cookie `ss_session`
(a signed JWT, 12 h). Every other endpoint except `/api/health` requires it → `401`
`{"error":{"code":"unauthenticated","message":"..."}}`. Role failures → `403` with
`code: "forbidden"`. Validation failures → `422` with `code: "invalid_request"`.

Roles: `executive` > `manager` > `analyst` > `viewer`.
- viewer: read dashboards, memory, predictions.
- analyst: + chat/voice, scenarios.
- manager/executive: + decision room (create reviews, record final decisions).
- executive: + `POST /api/predictions/run` (issue live forecasts) and `/api/admin/*`.

Money is INR as a number (rupees, 2dp). Dates `YYYY-MM-DD`; timestamps ISO-8601 UTC.
"Today" in the business simulation is `sim_as_of` (returned by `/api/meta`).

Every analytic payload carries `evidence: Evidence[]`:
```ts
type Evidence = { table: string; id?: string|number; label: string; value?: string|number; query?: string }
```

## System
- `GET /api/health` → `{status:"ok", database:"ok"|"error", version}` (no auth)
- `GET /api/meta` → `{org:{name, tagline, synthetic:true, banner}, sim_start, sim_as_of, llm:{provider, model, configured:bool}, stt:{provider}, tts:{provider}}`

## Auth
- `POST /api/auth/login` `{email, password}` → `{user}`; sets cookie
- `POST /api/auth/logout` → `{ok:true}`
- `GET /api/auth/me` → `{user:{id,email,display_name,role}}`
- `GET /api/auth/demo-accounts` (no auth) → `[{email, role, display_name}]` (passwords are never returned; the shared demo password is shown on the login page from `NEXT_PUBLIC_DEMO_PASSWORD_HINT` only if configured)

## Overview
- `GET /api/overview` →
```ts
{ as_of, kpis: { revenue_30d, revenue_prev_30d, orders_30d, aov_30d, gross_margin_pct_30d, return_rate_30d,
                 late_delivery_rate_30d, stockout_skus, open_pos_delayed },
  revenue_series: {date, revenue, orders}[]            // last 90 days, daily
  risks: Risk[], supplier_risks: Risk[], recent_decisions: Decision[], forecast_alerts: ForecastAlert[],
  observations: {text, evidence: Evidence[]}[] }
type Risk = { id, severity:'high'|'medium'|'low', title, detail, entity:{type,id,name}, evidence: Evidence[] }
type ForecastAlert = { prediction_id, domain, entity:{type,id,name}, summary, target_start, target_end, predicted_value?, predicted_prob? }
```

## Operational intelligence  (`?days=30|60|90|180`, default 30)
- `GET /api/ops/sales` → `{series:{date,revenue,orders,units}[], by_category:{category,revenue,units,margin_pct}[], top_products:ProductPerf[], bottom_products:ProductPerf[], promotions:PromoPerf[], totals:{revenue, returns_adjusted_revenue, orders, aov, gross_margin_pct, growth_pct}}`
  - `ProductPerf = {product_id, sku, name, category, units, revenue, margin_pct, return_rate}`
  - `PromoPerf = {promotion_id, code, name, starts_on, ends_on, discount_pct, revenue, units, uplift_pct, margin_pct, outcome_summary}`
- `GET /api/ops/inventory?q=&category=&status=` → `{items: InventoryRow[], summary:{skus, stockout_skus, below_reorder, excess_skus, capital_tied_inr}}`
  - `InventoryRow = {product_id, sku, name, category, on_hand, reserved, available, inbound, avg_daily_demand_28d, days_of_cover, reorder_point, status:'stockout'|'at_risk'|'healthy'|'excess', next_receipt:{po_no, promised_on}|null}`
- `GET /api/ops/inventory/{product_id}` → `{product, history:{date,on_hand,available,inbound}[], demand:{date,units}[], open_pos:PO[], evidence}`
- `GET /api/ops/suppliers` → `{items: SupplierRow[]}`
  - `SupplierRow = {supplier_id, code, name, city, speciality, base_lead_days, pos_total, pos_open, pos_late_open, on_time_rate_90d, avg_delay_days_90d, avg_lead_days_90d, trend:'improving'|'stable'|'deteriorating', skus_supplied, revenue_dependency_pct}`
- `GET /api/ops/suppliers/{supplier_id}` → `{supplier, monthly:{month,on_time_rate,avg_delay_days,pos}[], purchase_orders:PO[], memory: MemoryItem[], evidence}`
- `GET /api/ops/fulfilment` → `{series:{date,shipped,delivered,late,failed}[], awaiting_shipment, late_rate, delivery_success_rate, avg_fulfilment_days, by_carrier:{carrier,shipments,late_rate,failed_rate}[], returns:{reason,count,refund_inr}[], refunds_total_inr}`
- `GET /api/ops/risks` → `{items: Risk[]}` (margin pressure, refund exposure, capital tied up, supplier dependency, bottlenecks)

## Organisational memory
- `GET /api/memory?q=&kind=&department=&from=&to=&limit=50&offset=0` → `{items: MemoryItem[], total}`
  - `MemoryItem = {id, kind, occurred_at, department, title, description, entities, evidence, outcome, source_table, source_id}`
- `GET /api/memory/{id}` → `{item: MemoryItem, linked: MemoryItem[]}`
- `GET /api/memory/commitments?status=open|done|missed` → `{items:{id, made_at, owner:{id,name,title}, department, description, due_on, status, overdue_days, decision_id, meeting_id}[]}`
- `GET /api/memory/decisions` → `{items: Decision[]}` where `Decision = {id, decided_at, title, department, owner:{id,name,title}, rationale, alternatives, expected_outcome, actual_outcome, outcome_status, meeting_id}`

## Predictive accountability
- `GET /api/predictions/summary` → per domain:
```ts
{ domains: { domain, label, metric_names:string[], predictions, evaluated, awaiting_outcome,
             evaluation_period:{from,to}, model: Record<string,number>, baselines: Record<string, Record<string,number>>,
             calibration?: {bin_low, bin_high, mean_predicted, observed_rate, n}[],
             error_trend: {week, model, best_baseline}[] }[],
  ledger: { predictions, evaluations, chain_verified: boolean, verified_at, problems: number },
  disclaimer: string }
```
- `GET /api/predictions?domain=&status=evaluated|awaiting_outcome|awaiting_evaluation&entity_id=&limit=50&offset=0` → `{items: PredictionRow[], total}`
  - `PredictionRow = {id, seq, domain, entity:{type,id,name}, origin, issued_as_of, data_cutoff, target_start, target_end, model_version, predicted_value, predicted_prob, interval_low, interval_high, interval_level, baselines, evaluation_status, actual_value, actual_outcome, metrics, hash, prev_hash, recorded_at}`
- `GET /api/predictions/{id}` → `{prediction: PredictionRow, evidence: Evidence[], supersedes: PredictionRow|null, superseded_by: PredictionRow[]}`
- `GET /api/predictions/verify` → `{verified:boolean, problems:{ledger,seq,problem}[], predictions, evaluations}`
- `POST /api/predictions/run` (executive) `{domain}` → `{created: number}` issues live forecasts as of `sim_as_of`

## Decision room (manager+)
- `POST /api/decisions/review` `{proposal: string}` →
```ts
{ id, proposal, parsed:{intent, product?:{id,sku,name}, supplier?:{id,name}, quantity?, horizon_days?},
  verdict:'proceed'|'proceed_with_conditions'|'advise_against'|'insufficient_information',
  recommendation: string, risks:{severity,title,detail}[], alternatives:string[],
  facts:{label,value,evidence:Evidence}[], memory: MemoryItem[], uncertainty: string[], missing_information: string[],
  created_at }
```
- `GET /api/decisions/reviews` → `{items: Review[]}`  ·  `GET /api/decisions/reviews/{id}`
- `POST /api/decisions/reviews/{id}/final` `{final_decision:'accepted'|'modified'|'rejected', note?}` → Review
- `POST /api/decisions/reviews/{id}/outcome` `{outcome}` → Review

## Scenario simulator (analyst+) — HYPOTHETICAL, never written to ledger/memory
- `POST /api/scenarios/run` `{kind, inputs}` where
  - `order_quantity`: `{product_id, quantity, ship_within_days}`
  - `promotion`: `{category|null, discount_pct, days}`
  - `supplier_change`: `{product_id, new_supplier_id}`
  - `reorder_point`: `{product_id, reorder_point, reorder_qty}`
  - `delivery_commitment`: `{days, orders_per_day}`
  → `{id, kind, hypothetical:true, inputs, results:{summary, metrics:{label,baseline,scenario,unit}[], series?:{day,baseline,scenario}[], risks:string[], assumptions:string[]}}`
- `GET /api/scenarios` → `{items}`

## Assistant (analyst+) — text and voice share this pipeline
- `POST /api/assistant/chat` `{message, conversation_id?, channel:'text'|'voice'}` →
  `{conversation_id, reply, tool_calls:{tool, args, summary, duration_ms}[], evidence: Evidence[], provider}`
- `GET /api/assistant/conversations/{id}` → `{messages:{role,content,created_at,tool_trace}[]}`
- `POST /api/voice/transcribe` (multipart `audio`) → `{text}` or `501 {error:{code:'stt_unavailable'}}` (client then uses the browser Web Speech API)
- `POST /api/voice/speak` `{text}` → `audio/mpeg` or `501 {error:{code:'tts_unavailable'}}` (client then uses `speechSynthesis`)

## Admin (executive)
- `GET /api/admin/audit?limit=100` → `{items}`
- `GET /api/admin/tool-calls?limit=100` → `{items}`

## Additions (v1.1)
- `GET /api/insights/root-cause/{product_id}` (any role) → `{product, stockout_episodes_total, stockout_days_total,
  episodes:[{start,end,days,primary_cause,causes:[{type,title,detail,evidence}],consequences:[{title,detail,evidence}],memory}], method}`
- `POST /api/predictions/{id}/challenge` (manager+) `{predicted_value?|predicted_prob?, rationale}` → `{id, seq, hash, challenges}`.
  Only open live model forecasts can be challenged; one per person per target (409 on repeat). Human rows use
  `model_version = "human:<email>"`.
- `GET /api/predictions/summary` adds `tournament: [{forecaster, domain, metric, forecasts, evaluated_head_to_head, human, model, awaiting_outcome}]`.
  Human forecasts are excluded from each domain's model metrics.
- `/api/ops/sales` and `/api/ops/fulfilment`: `days` must be one of 7, 14, 30, 60, 90, 180 (422 otherwise).

## Additions (v1.2)
### Early warnings (`services/alerts.py`)
- `GET /api/alerts?status=active|open|acknowledged|resolved|all&min_severity=low|medium|high&domain=` (any role; default
  `active`, `medium`) → `{as_of, counts:{open,acknowledged,resolved}, items: Alert[]}`. Re-detects at most every 10 min
  or when `sim_as_of` changes.
  `Alert = {id, dedup_key, domain, severity, title, description, entity, evidence, impact, recommended_response, confidence,
  basis:'observed'|'forecast', status, first_detected_at, last_detected_at, data_as_of, occurrences, cooldown_until, stale,
  needs_escalation}`
- `GET /api/alerts/{id}` → `Alert & {history:{at, actor, action, note}[]}` (404 for unknown or malformed ids)
- `POST /api/alerts/{id}/acknowledge` (analyst+, open only), `/note` (analyst+, note required),
  `/resolve` (manager+, starts a 7-day cooldown), `/reopen` (manager+) — body `{note?}` → Alert. 409 on invalid transitions.
- `POST /api/alerts/scan` (manager+) → `{as_of, detected, new, reopened, escalated, suppressed, cleared}`

### Organisational memory
- `GET /api/memory` adds `category`, `epistemic_status=stated|observed|inferred|unverified`, `include_stale` and returns
  permission-filtered results (notes carry a `min_role`). Items gain `category, epistemic_status, confidence, author,
  valid_until, supersedes`. Seeded records are `epistemic_status: observed`; kind `note` = contributed memory.
- `GET /api/memory/note:{uuid}` → `{item, history: MemoryItem[], linked, current_id}` (404 if above the caller's role)
- `POST /api/memory/notes` (analyst+) `{category, epistemic_status='stated', confidence, title, body, department?, entities?,
  evidence?: {table,id,label?}[], valid_from?, valid_until?, min_role?}` → detail + `possible_conflicts`.
  422 if any evidence does not resolve to a real record, if `observed` has no evidence, or `min_role` exceeds the author's;
  409 for an identical current note.
- `POST /api/memory/notes/{uuid}/correct` (author or manager+) `{reason, title?, body?, epistemic_status?, confidence?,
  evidence?, valid_until?}` → the new version (the old one becomes `superseded`; 409 if it already was).
- `POST /api/memory/notes/{uuid}/retract` `{reason}` → a retraction row that removes the note from current results.

### Decision records
- Review payloads add `precedents` (earlier `ss.decisions` and reviews on the same product/supplier, from the record),
  `expected_outcome`, `follow_up_on` (frozen with the analysis) and `notes` (append-only timeline).
- `POST /api/decisions/reviews/{id}/outcome` may be called repeatedly; every outcome is kept in `notes`.
- `POST /api/decisions/reviews/{id}/notes` (manager+) `{kind:'lesson'|'follow_up'|'note', body, follow_up_on?}` → Review
- `GET /api/decisions/follow-ups` → accepted/modified reviews past their follow-up date with no outcome.

### Scenarios
- New kind `demand_supply_shock` `{product_id, demand_change_pct (-90..300), supplier_extra_delay_days (0..60), days (7..90)}`.
- Every result carries `reproducibility: {engine_version, data_as_of, fingerprint}`.
- `POST /api/scenarios/compare` (analyst+) `{kind, variants: {label?, inputs}[2..4]}` → `{variants, table, recommended_index,
  selection_rule, note, hypothetical:true}`. Each variant is stored as its own hypothetical run.
- `GET /api/scenarios` items include `results`.

### Predictions summary
Each domain adds `assessment {verdict: model_better|baseline_better|no_material_difference|insufficient_data, metric,
best_baseline, skill_vs_best_baseline}`, `drift {earlier, later, status}`, `sample_note`, and for probability domains
`model.log_loss`, `baselines.*.log_loss` and `calibration_error` (ECE); demand adds `model.mean_interval_width`.

### Meta
`llm.cooling_off` lists providers currently skipped by the circuit breaker (seconds remaining).

## Additions (v1.3)
### Decision reviews
Review payloads (create and `GET /api/decisions/reviews/{id}`, frozen in `evidence`) add:
- `assumptions: string[]` — what the analysis itself assumes.
- `challenges: {claim, verdict: supported|partly_supported|not_supported|contradicted|unverifiable, detail, evidence[]}[]` —
  premises stated in the proposal (supplier reliability, stock on hand, "we have N units", demand trend, promotion efficacy,
  claims of certainty) checked against the records. A contradicted premise adds a risk and turns `proceed` into
  `proceed_with_conditions`.
- `options: {label, recommended, ...metrics}[]` — order proposals: decline / accept / accept what can be promised / defer
  until the next receipt, each re-simulated (`units_committed, deliver_by_day, p_shortfall_pct, expected_unmet_units,
  extra_unmet_units, order_value_inr`); promotions: the proposed discount, half of it and none (`units, gross_profit_inr,
  skus_at_risk`); supplier switch: keep vs switch (`on_time_pct, p_shortfall_pct`).
- `parsed.switch_to` when a supplier switch names the new supplier.

### Scenarios (engine `scenarios-1.2.0`)
- `price_change` `{product_id? | category?, price_change_pct (-50..50, ≠0), days (7..90)}` — sensitivity fitted on past promotions.
- `order_cancellation` `{product_id, quantity (1..100000), days (7..90)}` — units return to stock on day 1.
- `supplier_outage` `{supplier_id, outage_days (1..75)}` — no PO from the supplier lands before day N+1; top 15 SKUs simulated.
- `compare` rules: price change → highest gross profit; cancellation/outage → lowest expected unmet units.

### Predictions
- Domain `revenue` (entity `organisation`/`company`, shown as "Whole company"): 7-day company revenue in INR with an 80%
  interval and three baselines; scored with MAE/RMSE/WAPE/coverage like demand. `GET /api/predictions?domain=revenue`,
  `POST /api/predictions/run {domain:'revenue'}`. Human challenges of a revenue forecast take `predicted_value` (INR).

### Assistant
- `GET /api/assistant/conversations?limit=20` → `{items: {id, channel, created_at, last_at, messages, title}[]}` — the
  caller's own conversations only (others' ids are 404 on the detail route).
- `POST /api/memory/notes` accepts `conversation_id` (must be the caller's own, else 404): the note is stored with
  `source='conversation'` and `source_id` = that conversation.
- `GET /api/meta` → `llm.chain`: the provider fallback order, always ending in `deterministic`.

## Additions (v1.4)
- Decision reviews for order proposals add `sensitivity: {horizon_days, robust, note, cases: {case, p_shortfall_pct,
  extra_unmet_units}[]}` — the proposal re-simulated with demand −20% / as recorded / +20% and the supplier 7 days later
  (frozen with the review; `null` for other decision types).
- `GET /api/predictions/summary` domains add `by_model_version: {model_version, evaluated, metric, model, best_baseline,
  baseline, from, to}[]` so a model switch is scored per version.
- Model versions: demand `demand-hist-avg-1.2` (baselines now include `damped_ets_challenger`; `historical_average` is
  the model itself), revenue `revenue-ma28-aci-1.3`.

## Additions (v1.5) — organisations and business intelligence
### Organisations (one database each)
- Configured by env: `DATABASE_URL` = org `saanjh` (default); optional `DATABASE_URL_WOVENWHALE` = org `wovenwhale`.
  Without the second variable the API behaves exactly as v1.4 (only `saanjh`).
- `GET /api/auth/orgs` (no auth) → `{default: "saanjh", orgs: {key, name}[]}` — only configured orgs; `name` from that
  database's `ss.org_settings.org_name`.
- `POST /api/auth/login` `{email, password, org?}` → `{user, org}`; unknown/unconfigured `org` → `404 unknown_org`
  (no database is touched). The session JWT carries a signed `org` claim; tokens without it mean `saanjh`.
- `GET /api/auth/me` → `{user, org}`. `GET /api/auth/demo-accounts?org=` (no auth) → that org's demo accounts.
- `GET /api/meta` adds `org.key` and `orgs: {key, name}[]`. Authenticated routes take the org **only** from the session;
  `?org=` / headers are ignored. Logging into another org = log out, then log in with `org`.
- `POST /api/internal/alerts/scan` scans every org: top level = the default org's result (unchanged shape), plus
  `orgs: {[key]: result | {error}}`.

### Business (`services/business.py`; any role; read-only; windows end at the org's `sim_as_of`, IST days)
Revenue vocabulary: `gross_revenue` (order gross, non-cancelled) − `discounts` = `net_sales`; `net_sales` − `refunds` =
`net_revenue`. Cancelled orders and refunds are never revenue. Figures whose source table has no rows are `null` and the
table is listed in `missing_sources` (with a `notes` sentence) — never zero-filled.
- `GET /api/business/overview?days=30` (7|14|30|60|90|180) →
  `{as_of, days, current: Fin, previous: Fin, change_pct: {[metric]: number}, weekly: {week_start, week_end, net_revenue,
  gross_margin_pct, marketing_spend|null, orders}[] (≤26), missing_sources: string[], notes: string[], definitions, sources, evidence}`
  where `Fin = {start, end, gross_revenue, discounts, net_sales, refunds, refund_source: "payments"|"returns", net_revenue,
  shipping_fees_collected, cogs, gross_profit, gross_margin_pct, marketing_spend|null, courier_cost|null, gateway_fees|null,
  contribution_margin|null, contribution_margin_pct|null, operating_expenses|null, operating_profit|null, orders,
  cancelled_orders, aov, refund_rate_pct, return_rate_units_pct, new_customers, cac|null, repeat_customer_share_pct}`.
  Contribution margin = gross profit − marketing − courier − gateway fees; operating profit = contribution − `ss.expenses`.
- `GET /api/business/products?days=90&sort=profit|revenue|margin|returns` → `{as_of, days, start, end, sort, totals,
  items: {product_id, sku, name, category, supplier, lifecycle, status, season, rating, review_count, units, net_sales, cogs,
  gross_profit, margin_pct, returned_units, return_rate_pct, units_last_28d, units_prior_28d, available,
  variants: {variant_sku, size, colour, stock_on_hand, is_active}[], flags: string[]}[], flag_rules, sources, evidence}`.
  Flags: `bestseller` (top 10% units), `slow_mover`, `high_return` (≥10 units, ≥20% returned), `low_margin_high_sales`
  (top-quartile net sales and bottom-quartile margin), `seasonal_end` — exact rules in `flag_rules`.
- `GET /api/business/customers` → `{as_of, customers, customers_with_orders, segments: {new, repeat, high_value,
  discount_sensitive, inactive, churn_risk, high_returns}, inactivity_by_segment: {segment, customers, inactive_now,
  inactive_30d_ago, inactive_pct_now, inactive_pct_30d_ago, change_pts}[], monthly_repeat_rate: {month, ordering_customers,
  returning_customers, repeat_purchase_rate_pct}[] (12), high_value_at_risk: {code, segment, loyalty_tier, orders, net_sales,
  last_order, days_since_last_order, reasons[]}[] (≤10), rules, sources, evidence}`. Customer codes only — never emails.
- `GET /api/business/marketing` → `{as_of, campaigns: {campaign_id, code, name, channel, starts_on, ends_on, owner, budget,
  spend, impressions, clicks, ctr_pct, cpc, attributed_orders, conversion_rate_pct, attributed_net_sales, roas, new_customers,
  cac, cac_first_half, cac_second_half, flags}[], channels[], totals, attribution_note, flag_rules, sources, evidence}`.
  Attributed net sales are last-touch attribution (`orders.campaign_id`), **not accounting revenue**.
  Flags: `roas_below_1_5`, `high_traffic_low_conversion`, `rising_cac`.
- `GET /api/business/couriers?days=90` → `{as_of, days, start, end, overall_late_rate_pct, carriers: {carrier, shipments, late,
  late_rate_pct, failed_or_rto, failed_rto_rate_pct, avg_attempts|null, avg_cost|null, total_cost|null, late_delivery_tickets,
  refunds_on_affected_orders, underperforming}[], weekly: {week_end, carrier, shipments, late_rate_pct}[], missing_sources,
  definitions, sources, evidence}` (orders placed in the window).
- `GET /api/business/support?days=60` → `{as_of, days, start, end, totals: {tickets, previous_tickets, change_pct,
  median_first_response_hours|null, median_resolution_hours|null, csat_avg|null, csat_responses, escalated, open_backlog},
  by_category: {category, tickets, previous, change, change_pct}[], biggest_increases[], weekly: {week_end, category, tickets}[],
  backlog_by_department: {department, open, escalated, oldest_days}[], backlog_by_assignee: {assignee, department, open}[],
  root_causes: {root_cause, tickets}[], escalations[], sources, evidence}`.
- `GET /api/business/incidents?status=open|mitigated|resolved` → `{as_of, count, items: {id, opened_at, resolved_at, kind,
  severity, department, title, description, root_cause, impact, status, owner, duration_hours, entities, evidence}[],
  counts: {kind, severity, status, n}[], evidence}`.
- `GET /api/business/decisions?q=&outcome_class=&category=&limit=100` → `{as_of, count, items: Decision[], evidence}`;
  `Decision = {id, decided_at, date, title, department, category, owner: {id, name, title}, recommended_by: string[],
  opposed_by: string[], rationale, problem, alternatives, chosen, rejected, evidence, assumptions, risks, expected_outcome,
  actual_outcome, outcome_status, outcome_class, variance, lessons, confidence, review_date, meeting_id, source_ref, entities,
  discussion_posts}`. `outcome_class` = `decisions.details.outcome_class`, else positive→success, negative→failure,
  mixed, pending. `recommended_by`/`opposed_by` come from `details`, else from discussion stances on the decision.
- `GET /api/business/decisions/{id}` → `{decision: Decision, details (raw jsonb), discussions: Discussion[], meeting|null,
  memory: memory_items[], commitments[], evidence}`; unknown id → 404.
- `GET /api/memory/discussions?q=&decision_id=&verification=verified|unverified|contradicted&limit=50&offset=0` →
  `{total, items: Discussion[], note, evidence}`; `Discussion = {id, thread_id, posted_at, author: {id, name, title},
  department, channel, subject, body, stance, confidence, verification, entities, evidence, decision_id, meeting_id}`.
  Discussion posts are seeded organisational records (like `memory_items`), readable by every role; they are statements,
  not facts — `verification` says whether the records bore them out.

### Assistant
New read tools: `get_financials`, `get_product_performance`, `get_customer_retention`, `get_marketing_performance`,
`get_courier_performance`, `get_support_summary`, `get_incidents`, `get_decision_history`, `search_discussions`,
`get_revenue_forecast` (latest ledger revenue forecast issued on or before `sim_as_of`), `get_bestseller_supply`.
`get_forecasts` now only returns predictions issued on or before `sim_as_of`. `explain_stockout_root_cause.product` is
optional (omitted → the organisation's costliest recent stockout). Scenario kind `marketing_spend {spend_change_pct
(-90..200, ≠0), days (7..90)}` is available to the assistant's `run_hypothetical_scenario` (assumption-driven, labelled
hypothetical); until a migration adds it to `scenario_runs_kind_check` its runs are returned with `persisted:false` and not
stored. Replies to business questions label each statement: `Fact (records)`, `Inference`, `Forecast (ledger)`,
`Assumption`, `Hypothetical`. Question set and expected evidence: `docs/ASSISTANT_EVALUATION.md`.
