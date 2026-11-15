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

## Employee workspace (organisational colleague, migration 0010)
- **Authorisation:** every endpoint resolves the principal from the session and calls `permissions.authorize` server-side.
  - An account not linked to an active employee gets **403** `{"error":{"code":"unmapped_account"}}`.
  - Access to someone else's work is **403**, except where noted.
  - No endpoint accepts an organisation, user or scope from the client.
- **The signed-in employee's own work** (`/me/*`):
  - `GET /api/me/profile` → `{employee, manager, teams[], direct_reports[]}`
  - `GET /api/me/projects` → `{items: [{id, code, name, status, starts_on, due_on, role, owner, my_open_tasks}]}`
  - `GET /api/me/tasks?status=open|done|all` → `{items: [{id, title, status, priority, due_on, completed_at, project, project_code, waiting_on[], evidence[]}]}`
  - `GET /api/me/commitments?status=open|done|missed|all` → `{items: [{id, description, due_on, status, overdue_days, evidence[]}]}`
  - `GET /api/me/journal?limit=` → `{items: [{id, event_type, occurred_at, summary, source_type, source_id, evidence[], epistemic_status, privacy, project_code, superseded_by}]}`
  - `POST /api/me/journal {summary, privacy, project_id?, client_key}` → `{id, created, epistemic_status: "stated", privacy}`. Idempotent per `client_key`; `project_id` must be a project you are a member of (else 403).
  - `GET /api/me/blockers` → `{items: [{task, reason, waiting_on[], evidence[]}]}`
  - `GET /api/me/decisions`, `GET /api/me/deadlines?days=`, `GET /api/me/client-requests` (`in_approved_scope` is true only for approved requests)
  - `GET /api/me/weekly-summary` → `{period, sections: {completed, in_progress, outstanding, commitments, blockers, decisions, upcoming_deadlines, notes: [{text, basis, evidence[]}]}, not_recorded[]}`
  - `GET /api/me/handover` → `{active_projects, open_tasks, commitments, blockers, others_waiting_on_this_work, decisions, client_requests, unverified_or_inferred_notes}`
  - **Memory answers:** `GET /api/me/responsibilities`, `/api/me/overdue-tasks`, `/api/me/project-decisions`, `/api/me/changes-since-last-meeting`, `/api/me/focus` → `{as_of, title, lines: [{text, basis, date, evidence[]}], note}`.
    - `basis` is one of `record` (a system record), `stated` (what someone wrote or said), `observed` (a journal entry from a system event), `inferred` or `unverified`.
    - `changes-since-last-meeting` adds `since: {meeting_id, held_at, title, evidence}`: the last meeting the employee attended in the organisation's meeting record.
    - `focus` adds `ordering: {basis: "rule", rule}`. The items are records; the order is a stated rule.
    - The assistant answers the same questions through `get_my_work` with sections `responsibilities`, `overdue_tasks`, `project_decisions`, `changes`, `focus` and `meeting_commitments`.
  - **Completing a commitment:** `POST /api/me/commitments/{id}/complete {note?}` → `{id, description, due_on, status: "done", resolved_at, evidence[]}`.
    - Owner only; anyone else gets 404, and an already-closed commitment gets 409.
    - `resolved_at` is on the simulated clock and never before `made_at`. Audited as `commitment.completed`.
    - At the database (migration 0013), `ss_api` may only move `open` → `done`.
- **Another employee's work:**
  - `GET /api/employees/{id}/weekly-summary` and `GET /api/employees/{id}/journal` require `read_work` on that employee (self, someone in your reporting line, or an executive).
  - Private journal entries are never returned to anyone but their owner.
  - Each access is audited as `workspace.read_other`.
- **Client view:** `GET /api/projects/{id}/client-view?client_id=` → `{disclosable[], withheld_count}`. It lists only current scope items with a recorded disclosure approval for that client. You must be able to read the project (otherwise 404).
- **Assistant tools:**
  - `get_my_work{section}` (weekly / handover / blockers / commitments / tasks / deadlines / journal / client_requests);
  - `get_colleague_work{person}`, which refuses without revealing anything when the permission engine denies access.

## Manager console (`/api/team/*`) and authorised actions (migration 0011)
- **Team** = the caller's reporting line, transitive; executives see everyone. Without anyone reporting to them, the caller gets **403** `forbidden`. Private journal entries and private conversations are never read.
- `GET /api/team/overview` → `{as_of, scope, people: [{employee: {id, name, title, department, direct_report}, open_tasks, blocked_tasks, overdue_tasks, due_within_7_days, open_commitments, overdue_commitments, blocking_others[], bottleneck, evidence[]}], rules}`
- `GET /api/team/projects` → `{as_of, items: [{project, tasks: {total, done, open, overdue, blocked}, health: red|amber|green, blocked_tasks[], overdue_tasks[], waiting_on_blocked[], pending_client_requests[], evidence[]}], rules: {health}}`
- `GET /api/team/risks` → `{as_of, items: [{severity, title, detail, evidence[]}], rules}`
- `GET /api/team/approvals` → `{client_requests: [{…, you_can_decide, why, evidence}], decision_reviews_without_final_decision[]}` (the reviews list is for executives only)
- `GET /api/team/summary` → `{as_of, lines: [{text, basis: "verified"|"inference (stated rule)", evidence[]}], rules, not_included}`
- `POST /api/team/client-requests/{id}/approve|reject {reason}` → `{request_id, decision, scope_item_id, authority, note}`
  - **Authority:** a manager who owns the project, a manager above the owner in the reporting line, or an executive. Otherwise **403**; already decided **409**.
  - **Recording:** every attempt (executed / denied / conflict) is written to the append-only `ss.action_requests` and to `audit_events`.
  - **Effect:** approval appends a scope item and **does not** disclose anything to the client.
- **Assistant tool:** `get_team_status` (refuses when the caller has no team).

- **Reassigning a commitment (T7, migration 0018):** `POST /api/team/commitments/{id}/reassign {new_owner_id, reason}` → `{commitment_id, previous_owner_id, owner_id, authority, evidence}`.
  - **Authority:** the current owner and the new owner must both be in the caller's reporting line (directly or transitively), or the new owner is the caller.
  - **Responses:** 404 (one answer) for an unknown commitment, or when the current or new owner is outside the caller's reporting line; an inactive new owner is outside it, so it also gets 404. 403 `unmapped_account` if the caller has no employee record. 422 if the reason is missing or the new owner lacks project access. 409 if the commitment isn't open or its owner changed meanwhile.
  - **Records:** every attempt is an append-only `action_requests` row (executed / denied / conflict) plus an audit event.
  - **Database rule:** the API role may change only `owner_id` and `department`, and only on open commitments.
  - **Project access:** if the commitment came from a confirmed capture in a project meeting, the new owner must be able to read that project (else 422). No project association is invented for other commitments.
  - The update requires the owner it authorised against (else 409).
  - **History:** every executed reassignment is an append-only `commitment_reassignments` row (from, to, actor, reason, project).
  - **Follow-through** gains `reassigned_to_me` (with `acknowledged`) and `reassigned_from_me` as in-app notices; there is no other notification channel.
  - **Acknowledging:** `POST /api/me/commitments/{id}/acknowledge` lets the current owner mark the latest reassignment to them as seen, once. Seen is not agreement with the deadline or scope.

## Meeting companion (`/api/meetings/*`, migration 0012)
- **Access and identity:**
  - Requires an account linked to an active employee.
  - Visible to the organiser and, for internal meetings only, to verified internal participants.
  - Never visible to a manager by rank, or to anyone else (404).
- **Starting a meeting:** `POST /api/meetings {title, mode: internal|client|confidential|off, consent_confirmed, consent_note?, project_id?, client_id?, source?, participants: [{display_name?, employee_id?, external}]}`
  - Consent is required unless the mode is `off`; a client meeting requires `client_id`.
  - Participant identity is `verified` only when the organiser picks a directory employee; a typed name is `claimed`; guests are `claimed` or `unverified`.
- **Adding a turn:** `POST /api/meetings/{id}/utterances {text, participant_id?, speaker_label?, client_key}` → `{utterance_id, duplicate, insights[], captures[]}`
  - Organiser only; 409 if the mode is off or the meeting has ended; 422 for an unknown speaker.
  - Idempotent per `client_key`: a duplicate event returns `duplicate: true` and nothing is re-analysed.
- **Reading a meeting:** `GET /api/meetings`, `/{id}`, `/{id}/insights` (meeting-audience items plus the caller's private ones), `/{id}/shared-view` (what the meeting is told; always empty for client and confidential meetings), `/{id}/transcript` (confidential: organiser only), `/{id}/captures` (organiser).
- **Captures:** `POST /api/meetings/{id}/captures/{cid}/confirm|discard` (organiser only).
  - A confirmed commitment becomes a row in `ss.commitments`; it needs a verified internal owner (else 422).
  - A confirmed client request becomes an **unapproved** `ss.client_requests` row.
  - Already decided: 409.
- **Other:** `POST /api/meetings/{id}/end`; `POST /api/meetings/{id}/import-meet-transcript {transcript}` (offline Google Meet REST v2 export, organiser only). A Meet display name is never proof of identity: imported speakers are never attached to a verified participant. They become `claimed` (signed-in Meet user) or `unverified` (anonymous or phone) participants, reused by name only across re-imports, so imported turns cannot own commitments or make the room look all-verified.
- **Organiser-only actions** (end, add or import turns, confirm or discard a capture): 403 for a participant who can see the meeting but is not its organiser; 404, the same as an unknown id, for anyone who cannot see it.
- **Insights:** kinds are ANSWER, CORRECTION, WARNING, INSIGHT, EVIDENCE (hidden by default; see below), SUGGESTED_RESPONSE, CLARIFY and INJECTION_IGNORED. Each has `audience` (meeting | private), `evidence[]`, `confidence`, `basis` (verified | inferred), `suggested_action` and `policy_rule`.
- **Intervention policy:**
  - Internal: an answer, or a verified correction from a confidently attributed speaker, goes to the meeting only if everyone in the room could see it themselves:
    - every participant is a verified internal employee;
    - no personal or team work data is involved (`get_my_work`, `get_colleague_work`, `get_team_status`);
    - each tool's role requirement is met by the least-privileged participant;
    - every participant may read the meeting's project.
  - Otherwise it is private to the organiser, and `policy_rule` says why (e.g. *"answer kept private: the answer contains personal or team work data"*). Everything else is private to the organiser.
  - Client and confidential: always private.
  - Instruction-like transcript text is INJECTION_IGNORED: it never changes modes, approvals or permissions.
- **Cross-meeting memory:** compares a statement's date with the most recent earlier statement on the same project about the same topic (at least two shared topic words).
  - **Unresolved:** the dates differ and no approved scope explains it. A private INSIGHT titled `Unresolved: …`, with `basis: inferred` and confidence 0.6. SecondSeat never decides which date is correct. Evidence holds both utterances (labels give speaker, date and text) and the earlier session.
  - **Superseded:** the new date is in the current approved scope. A private INSIGHT, `basis: verified`, citing the scope item. It is not called a discrepancy.
  - Statements with several dates are ambiguous and never paired; repeating the same date reports nothing.
  - Access is checked when the utterance is analysed: if the organiser can no longer read the meeting's project, no project data (scope, tasks, requests or earlier meetings) is used.
  - History is drawn only from meetings the current organiser ran (organised), never from meetings they merely attended.
  - Confidential and off meetings never feed other meetings.
- **Follow-through:** `GET /api/meetings/follow-through` → `{as_of, pending_captures[], commitments[], overdue[], closed[]}`. Ownership follows the commitment's current owner, so a reassigned commitment moves with it; a fellow attendee never receives it.
  - `pending_captures`: proposed captures in meetings the caller organised.
  - `commitments`: open commitments the caller made in meetings (confirmed captures), with `overdue_days` against the simulated clock. The source meeting's title and id are shown only if the caller may view that meeting.
- **Preparation:** `GET /api/meetings/prep?project_id=&mode=internal|client` → `{as_of, project, mode, talking_points[], scope[], open_client_requests[], attention_tasks[], open_commitments[], my_earlier_notes[]}`.
  - 404 if the caller cannot read the project. Every item carries evidence.
  - `talking_points` are `{text, basis: record|policy, evidence[]}`.
  - `open_client_requests` include `open` and `in_review` requests, with `in_approved_scope`.
  - `attention_tasks` are tasks that are blocked, overdue or waiting on an unfinished `blocks` dependency: `{…, overdue, waiting_on[], reason}`.
  - `my_earlier_notes` are only the caller's own private insights. Meetings the caller cannot view are not named.
- **EVIDENCE insights:** "consistent with an earlier meeting" notes are history, not notifications. They're hidden unless `GET /api/meetings/{id}/insights?include_evidence=true`, and excluded from prep notes. Cross-meeting history uses only meetings the current organiser ran.
- **Room decisions (ADR-006, T3):** every insight has `room_decision` and `room_explanation`.
  - `room_decision` is one of `room`, `client_mode`, `confidential_mode`, `unverified_participant`, `personal_data`, `role`,
    `project_access`, `low_confidence` or `private_by_policy`.
  - The explanation names a reason class only, never which participant caused it.
  - A deactivated employee or account counts as not verified. An employee without an account counts as the lowest role.
- **Lifecycle audit (S13):** `audit_events` records each meeting event with organisation, outcome and reason, but never transcript or consent-note text. The actions are:
  - `meeting.created`;
  - `meeting.create_rejected` and `meeting.create_denied`;
  - `meeting.capture_rejected` (not_organiser / capture_off / meeting_ended);
  - `meeting.ended` and `meeting.end_denied`;
  - plus the existing `meeting.capture_confirmed` and `meeting.capture_discarded`.

  Mode and consent cannot be changed after creation; there is no endpoint for it.
- **Event time vs recorded time (ADR-008):**
  - Sessions, list items and transcript turns carry `occurred_at`, `recorded_at`, `time_basis: event|recorded` and (sessions) `timezone`.
  - `POST /api/meetings` and `POST /api/meetings/{id}/utterances` accept an optional `occurred_at` (RFC 3339 with offset) for late ingestion.
  - A time in the organisation's future, before the meeting, or without an offset → 422 (`future_event` / `invalid_time`).
  - The Meet import maps `startTime` the same way, and imports nothing if any entry is invalid.
  - Transcripts and cross-meeting comparisons are ordered by event time.
- **Dates:** every organisational-history row the app writes is dated `least(now, end of the sim_as_of day)` (`workspace.SIM_NOW`), so history never runs ahead of the simulated clock. This covers commitments (`made_at`, `resolved_at`), client requests (`requested_at`, `approved_at`), scope items (`approved_at`) and journal notes (`occurred_at`). The real time stays in system columns (`meeting_captures.decided_at`, session and utterance timestamps) and in the audit log.

## Live meeting audio (`/api/meetings/live/*`, `/api/meetings/{id}/live/streams/*`, migration 0020)
Branch `feat/live-meeting-intelligence`; depends on the meeting companion above (PR #7). Architecture and limits:
`docs/LIVE_MEETING_ARCHITECTURE.md`.
- **Transport:** plain HTTP through the same-origin `/api` rewrite (the session cookie stays first-party). WebSockets are not
  used: the Vercel/Next rewrite does not proxy WebSocket upgrades.
- **Capabilities:** `GET /api/meetings/live/capabilities` (linked employee) → `{server_transcription: {provider, kind: local_stt|development|null,
  origin, ready, detail}, audio_format: {encoding: pcm_s16le, sample_rate: 16000, channels: 1}, chunk_ms, max_chunk_bytes, sources[], retention, max_streams}`.
  `LIVE_STT_PROVIDER` defaults to `none`: `ready: false` and every start is refused.
- **Start:** `POST /api/meetings/{id}/live/streams {source_kind: microphone|tab_audio, speaker_policy: organiser_only|unknown, capture_consent, language?}`
  → stream status. Organiser only (403 participant / 404 anyone else). Refusals are audited (`meeting.live_rejected`) and nothing starts:
  - 409 `capture_off` (mode off), 409 `meeting_ended`, 422 `consent_required` (meeting has no consent);
  - 422 `capture_consent_required` (the per-capture consent box was not ticked);
  - 422 `invalid_speaker_policy` (tab audio must be `unknown`);
  - 503 `stt_unavailable` (no provider, provider not ready, or the development adapter in production), 503 `capacity`;
  - Starting again from a source the organiser is already capturing in this meeting (a closed tab, a crashed browser, a
    paused stream) stops and replaces their earlier stream (audited as `meeting.live_stopped`, reason `replaced`).
  - Capacity counts active streams that received audio in the last 10 s (a closed tab stops holding a slot quickly; the page
    also sends `stop` with `navigator.sendBeacon` on `pagehide`); it is checked atomically with registration.
- **Chunks:** `POST /api/meetings/{id}/live/streams/{sid}/chunks?seq=&offset_ms=&after=`, body `application/octet-stream`
  (16 kHz mono PCM16, ≤ 64,000 bytes, even length; 415 for any other content type; 413 `chunk_too_large` from the declared
  length or a capped read). → `{ack: {seq, status: accepted|duplicate|held},
  expected_seq, state, events[]}` (events newer than `after`). `offset_ms` is the chunk's start on the stream's wall-clock
  timeline (paused time included). Own rate-limit bucket `LIVE_CHUNKS_PER_MINUTE` (default 360; 500 ms chunks need 120).
  - A chunk below `expected_seq` or already held → `duplicate` (never reprocessed). A chunk ahead → `held` until the gap fills;
    after 16 held chunks or 3 s the missing ones are declared lost (`gap` event; no audio is invented). A chunk more than 64
    ahead (e.g. after a long outage in which the browser dropped its oldest audio) is accepted and everything before it is
    reported lost; nothing is buffered towards it.
  - 409 `stream_paused`, 409 `stream_stopped`, 409 `stream_lost` (the API process restarted; the row is closed as `server_restart`).
  - Someone else's stream, another meeting's stream, or an unknown id → 404.
- **Events:** `GET .../streams/{sid}/events?after=&wait_ms=` (long-poll ≤ 10 s) → `{events[], ...status}`. Event types:
  `state`, `partial` (not stored), `final` (`utterance_id`, `speaker`, `attribution_source`, `attribution_confidence`, `start_ms`,
  `end_ms`, `stt_confidence` (null when the provider gives none), `language`, `origin`, `latency_ms`), `no_speech`, `insight`,
  `capture`, `gap`, `error`. Events live in process memory (last 500 per stream) and are readable only by the organiser.
  The long-poll releases its database connection before waiting.
- **Control:** `POST .../streams/{sid}/pause|resume|stop` → status. Pause and stop transcribe speech already heard, then drop the
  audio. Resume after the meeting ended → 409 `not_active`. Ending the meeting stops every stream (`meeting_ended`).
  A stream with no audio for 60 s is paused (`idle`); one left paused for 10 minutes is stopped and its audio dropped
  (`idle_timeout`). Stops the organiser did not ask for are synced to the row and audited with their reason.
  Transcription work is bounded per stream (≤ 6 queued finals; partials are skipped while work is waiting). Beyond that,
  speech is discarded untranscribed and an `error` event `transcription_backlog` says so.
- **Streams list:** `GET /api/meetings/{id}/live/streams` (organiser) → rows of `ss.meeting_audio_streams` (state, counters,
  provider, consent, retention; never content) with `running`.
- **Speaker mapping:** `POST /api/meetings/{id}/utterances/{uid}/speaker {participant_id}` → the transcript row. Organiser only
  (403 participant / 404 others; denial audited). Appends to `ss.meeting_speaker_mappings` (latest wins). It never changes the
  participant's identity status. Only a mapping to a verified internal participant sets the owner of a still-proposed
  commitment capture from that statement. Audited as `meeting.speaker_mapped` (ids and identity status only).
- **Transcript rows** gain `transcript_origin` (typed | meet_import | live_stt | dev_fixture), `attribution_source`
  (organiser_selected | device_owner_declared | unknown | meet_import | organiser_confirmed), `stream_id`, `audio_start_ms`,
  `audio_end_ms`, `stt_confidence`, `language`, `participant_id`, and `original_speaker_label` when mapped.
- **Insights** gain `epistemic_status` (verified | inferred | unresolved | ignored), `surface` (room | private_alert | private_quiet),
  `transcript_origin` of the source statement, and `room_decision` may be `cooldown`.
- **Captures** gain kinds `blocker`, `follow_up`, `commitment_change` (with `related_commitment_id`), and `transcript_origin` of
  their statement (captures from the development adapter are labelled in the UI). A capture's owner can change only while
  it is proposed and only to a verified internal participant of the meeting (database trigger). Confirming a blocker or
  follow-up links it to the statement; confirming a commitment change records it against the commitment and does not alter it.
  The same capture is never proposed twice in one meeting (same kind, ≥ 80 % word overlap, same due date for commitments).
  A commitment matching an open commitment of the same owner and due date gets a private note instead of being dropped.
- **Audit:** `meeting.live_started`, `meeting.live_rejected`, `meeting.live_paused|resumed|stopped` (counters only),
  `meeting.speaker_mapped`, `meeting.speaker_map_denied`. Never transcript text.
