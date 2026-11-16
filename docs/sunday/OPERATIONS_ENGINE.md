# Sunday operations engine

Jobs, the autonomous action engine and proactive notifications. Migration `0026_sunday_operations.sql`; code in
`apps/api/secondseat/sunday/{jobs,worker,actions,proactive}.py`; routes in `apps/api/secondseat/routers/sunday_ops.py`.

Deployment shape: API on a Render free web service (sleeps when idle), Postgres on Supabase, a GitHub Actions cron to wake
it. So the queue lives in Postgres (no Redis) and the worker runs in the API process by default.

## 1. Job queue (`sd.jobs`)

| column | meaning |
|---|---|
| `business_id` | the business the job belongs to; `null` = global (e.g. "scan every business") |
| `kind`, `payload` | handler name and JSON arguments |
| `status` | `queued → running → done`; on error back to `queued` (retry) or `dead` |
| `attempts`, `max_attempts`, `run_after` | retries with exponential backoff: 30 s × 2^(attempt-1), capped at 1 h, ±10 % jitter |
| `locked_by`, `locked_at` | the lease of the worker running it |
| `last_error` | sanitised (URLs, `password=`/`token=`/`key=` values and JWTs removed, one line, ≤ 300 chars) |
| `dedupe_key` | unique while queued/running (partial unique index); always prefixed with the business id by `enqueue` |

* **Claim**: `update … from (select … for update skip locked limit n)`. Many workers never take the same job.
* **Done is atomic with the work**: the handler runs in a transaction that also sets `status = 'done'` *guarded by the lease*
  (`where locked_by = me and status = 'running'`). If the lease was lost, the handler's work is rolled back.
* **Stuck leases**: `locked_at` older than `SUNDAY_JOB_LOCK_TIMEOUT_MIN` → back to `queued` (or `dead` when attempts are used).
* **Leases within a batch**: `claim` leases up to `SUNDAY_WORKER_BATCH` jobs with one `locked_at` and they run one after
  another, so before each job `run_batch` renews its lease (`renew_lease`: `update … set locked_at = now() where id = …
  and locked_by = me and status = 'running'`). If that updates no row the lease was recovered meanwhile (possibly by
  another worker) and the job is skipped (`lost`), never run a second time (tested).
* **Dead letters**: after `max_attempts`, or at once for `PermanentJobError` (e.g. "action not found for this business").
* **Business context**: before a handler runs, `set_config('sunday.business_id', …, true)` pins the transaction and the
  handler receives `(conn, business_id, payload)`; every query is scoped by that id, so an id from another business in a
  payload is simply "not found" (tested).
* `enqueue(conn, kind, business_id, payload, *, dedupe_key=None, delay_s=0, max_attempts=5, once=False)` – no commit;
  `once=True` also suppresses a key whose job is queued, running or done (used for memory extraction, daily reports and
  scheduled slots). A **dead** job does not suppress its key: the hook or a sweep may queue that work again.

### Handlers

| kind | scope | does |
|---|---|---|
| `memory.extract_conversation / decision / meeting / order` | business | `memory_engine.extract_from_X(conn, business_id, id)` (imported lazily; a missing engine fails the job with a clear error) |
| `memory.sweep` | global | queues extraction (once per item; again if its job died) for the last 2 days of ended conversations, decided decisions (confirmed, rejected or stale), orders, and the latest analysis generation of recently analysed meetings; then `expire_stale(conn, None)` |
| `proactive.scan_all` → `proactive.scan` | global → business | runs the detectors (§3) |
| `report.daily_all` → `report.daily` | global → business | the scheduled daily report (§2) for each listed complete IST day (never today), once per business and day. The payload date is required (missing, today or future is dead-lettered at once). A failed report is retried in place with the queue's backoff, dead-lettered after `max_attempts` and recorded on the action (redacted error, `dead_lettered` event); retries, races, stale leases and re-runs still make exactly one report for that IST day |
| `actions.sweep` | global | expires stale proposals, queues execution of approved actions that are due (reminders) or were interrupted |
| `action.execute` | business | `actions.run` (idempotent) |

### Scheduler

`sd.scheduler_slots(name, slot)`: a due slot is claimed with
`insert … on conflict (name) do update … where slot < excluded.slot returning name`, and its job is enqueued in the same
transaction with the key `sched:<name>:<slot>`. Restarts and several instances never double-schedule (tested with 5
concurrent instances). Slots: proactive scan every `SUNDAY_SCAN_INTERVAL_MIN`, memory sweep every `SUNDAY_MEMORY_SWEEP_MIN`,
actions sweep every 5 min, daily report once per IST run day at or after `SUNDAY_DAILY_REPORT_HOUR_IST` (default 7). The
report covers the **previous complete IST day** (00:00–24:00 Asia/Kolkata, so evening sales are included), and the same job
backfills the two days before it (`REPORT_BACKFILL_DAYS = 3`): an instance that slept through a morning, or a report job
that died, still gets that day reported, once (the `report.daily:<date>` once-key and the existing-report check).

### Worker

* `SUNDAY_WORKER_MODE=inline` (default): a daemon thread started in the API lifespan. Each iteration: recover stuck leases,
  claim due slots (at most every 30 s), run up to `SUNDAY_WORKER_BATCH` jobs, heartbeat (`sd.worker_heartbeats`).
* `external`: `python -m secondseat.sunday.worker` (same loop; SIGTERM/SIGINT finish the current job and exit).
* `off`: nothing in-process; the cron endpoint still works.

Inline and external workers can run together.

### Cron trigger and health

* `POST /api/sunday/internal/scheduled`, header `X-Sunday-Cron-Token`. 404 unless `SUNDAY_CRON_TOKEN` (≥ 24 chars) is set;
  compared with `hmac.compare_digest`; 12 calls/min per client. Claims due slots and runs ≤ 20 jobs within 20 s.
  Returns counts only: `{scheduled: ["name@slot"], recovered, done, retry, dead, lost}`.
* `GET /api/sunday/health/worker` (no auth, no business data):
  `{mode, queue: {queued, due, running, dead}, last_heartbeat_age_s, workers_alive}`.

GitHub Actions (wakes the free instance; store the token as a repository secret):

```yaml
on: { schedule: [ { cron: "*/15 * * * *" } ] }
jobs:
  tick:
    runs-on: ubuntu-latest
    steps:
      - run: curl -fsS -X POST -H "X-Sunday-Cron-Token: ${{ secrets.SUNDAY_CRON_TOKEN }}" "$API/api/sunday/internal/scheduled"
        env: { API: "${{ vars.API_BASE_URL }}" }
```

### Event hooks (for request paths)

`jobs.enqueue_after_event(conn, business_id, event, ref_id, *, commit=False)` (also `proactive.on_event`). Call it in the
same transaction as the event, before commit (or pass `commit=True` after). It never raises (runs in a savepoint; errors
are logged; the sweeps catch up).

| event | where to call | queues |
|---|---|---|
| `order_created` | `core.create_order` after the order insert | `memory.extract_order` (once), debounced `proactive.scan` |
| `decision_created` | `conversations._propose` / `decisions.propose` when a decision is created | debounced `proactive.scan` |
| `decision_confirmed` | `decisions.confirm` before its commit | `memory.extract_decision` (once), scan |
| `decision_closed` | `decisions.reject` (`_simple`) and `_mark_stale`, before their commit | `memory.extract_decision` (once), scan |
| `conversation_ended` | `conversations.end` | `memory.extract_conversation` (once), scan |
| `meeting_analysed` | `conversations.analyse_meeting` (with `version` = the analysis generation) | `memory.extract_meeting` (once per generation: key `memory.extract_meeting:<id>:g<n>`), scan |

## 2. Autonomous action engine (`sd.actions`, `sd.action_events`)

OBSERVE → UNDERSTAND → RECOMMEND → APPROVE → EXECUTE → VERIFY → RECORD.

* **Proposals** come only from deterministic detectors (§3), the scheduler (daily report) or an explicit user request
  (`POST /operations`). The LLM never proposes terms and never executes anything.
* **Exact terms**: `payload` holds everything that will happen (ids, names, quantities, list-price estimates);
  `payload_hash = sha256(canonical JSON of {kind, payload})`. A detector that sees new terms updates the open proposal
  (same dedupe key) with a new `version` and hash (event `updated`); identical terms do not bump it.
* **Approve** (owner only): `expected_version`, `idempotency_key` (unique per business on `sd.action_events`) and
  `expected_payload_hash`. The action row is locked; the key is re-checked after the lock (a racing retry returns the
  original outcome, `replayed: true`); version → `409 version_mismatch`, hash → `409 terms_mismatch`, not proposed →
  `409 not_open`, past `expires_at` → becomes `expired`, `409 expired`. The same key for another action → `409 key_reused`.
* **Execute** (deterministic code per kind; effects keyed by the action id, so a retry never applies twice):

| kind | effect | verify |
|---|---|---|
| `purchase_order_draft` | `sd.purchase_orders` + lines, status `draft`. **Never sent, never a stock change.** | PO and lines exist, no ledger row |
| `inventory_adjustment` | ledger row (`reason='adjustment'`, `ref='action:<id>'`, actor = approver) + conditional update `stock + delta >= 0` | ledger row exists, stock = before + delta |
| `daily_report` | `sd.reports` row computed from SQL (orders, ledger, decisions, IST day) | row exists |
| `price_flag` | notification + `memory_record` in the result | notification exists |
| `supplier_message_draft` | text draft in the result, labelled "DRAFT: not sent" | `sent = false` |
| `reminder`, `follow_up` | notification, executed when `due_at` has passed (delayed job + actions sweep) | notification exists |

  Status goes `approved → executing` (committed) `→ executed` with `verified = true`, or `failed` with `verified = false`
  and a sanitised `error` (the effect is rolled back; e.g. "stock cannot go below zero"). An interrupted `executing`
  action is re-run by the sweep; the effect check makes that safe.
* **Scheduled daily report**: the one exception to owner approval: a read-only computation stored as a report. Its history
  records `approved` by actor `policy`. One per business per IST date, for complete days only (see Scheduler).
* **Dates and times are IST** (`Asia/Kolkata`): a reminder `due_at` without an offset (`2026-11-20T09:00:00`) is IST wall-clock
  time and is stored as UTC; day boundaries everywhere are Asia/Kolkata calendar days.
* **Expiry**: proposals expire after `SUNDAY_PROPOSAL_TTL_HOURS` (event `expired`).
* **No nagging**: a detector does not re-propose a subject the owner rejected/cancelled within the cooldown (price flags and
  follow-ups: never again for the same subject).

## 3. Proactive intelligence (`sd.notifications`, `sd.alert_settings`)

Detectors (SQL over this business's rows only; each finding has evidence `[{type, id, label}]`):

| detector | rule | output |
|---|---|---|
| `low_stock` | stock ≤ low-stock level, or days of cover (14-day sales rate) < `low_stock_days_cover` | notification (critical at 0) + `purchase_order_draft` proposal (the shared reorder rule, `analytics.reorder_plan`: up to 14 IST days of demand, at least twice the low-stock level, whole pieces and packs; the same quantity as Insights and Ask; product's supplier) |
| `sales_change` | yesterday's revenue vs the 7 days before, `abs(change) ≥ sales_change_pct` (needs ≥ 3 prior orders) | notification |
| `decision_ageing` | open decisions older than `decision_age_hours`, or deferred ≥ 2 times | one notification with the decisions |
| `price_anomaly` | decision price vs the list price snapshotted with it, deviation ≥ `price_deviation_pct` (last 7 days) | notification + `price_flag` proposal |
| `unavailable_demand` | ≥ 2 customer lines (14 days) naming an out-of-stock/inactive product or its aliases | notification |
| `follow_up` | meeting action items past their due date (`conversations.open_actions`, read-only) | notification + `follow_up` proposal |
| `reminder` | approved reminders/follow-ups due | queues their execution |

`notify()` takes a per-key advisory lock and writes at most one notification per `dedupe_key` per `cooldown_hours`.
Settings defaults: all kinds enabled, `low_stock_days_cover 3`, `sales_change_pct 40`, `decision_age_hours 24`,
`price_deviation_pct 15`, `cooldown_hours 12`.

## 4. Routes (all `/api/sunday`)

Every `/b/{biz}` route checks membership first (non-member = the same 404 as an unknown business), then the owner role
where marked, then looks objects up within that business (another business's id = 404).

| route | who | shape |
|---|---|---|
| `GET /b/{biz}/operations?status=open\|all\|proposed\|…` | member | `{items: [action]}` |
| `GET /b/{biz}/operations/{aid}` | member | `action` + `events: [{event, actor_label, actor, detail, at}]` |
| `POST /b/{biz}/operations` | owner | body `{kind, idempotency_key, …}` – `daily_report {date?}`, `purchase_order_draft {lines:[{product_id, qty_milli}], supplier_id?, note?}`, `reminder {text, due_at?}`, `inventory_adjustment {product_id, delta_milli, reason}`, `supplier_message_draft {supplier_id, lines}` → `{action, replayed}` |
| `POST /b/{biz}/operations/{aid}/approve` | owner | `{expected_version, idempotency_key, expected_payload_hash}` → `{action, replayed}` |
| `POST /b/{biz}/operations/{aid}/reject` / `cancel` | owner | `{idempotency_key, reason?}` → `{action, replayed}` |
| `GET /b/{biz}/reports?kind=daily` | member | `{items: [{id, kind, report_date, action_id, revenue_paise, orders, created_at}]}` |
| `GET /b/{biz}/reports/{rid}` | member | `{id, kind, report_date, action_id, data, created_at}` |
| `GET /b/{biz}/purchase-orders` | member | `{items: [{id, action_id, status:'draft', sent:false, label, supplier_id, supplier_name, total_paise, lines}]}` |
| `GET /b/{biz}/notifications?unread=1` | member | `{items: [{id, kind, severity, title, body, link, evidence, action_id, created_at, read_at}], unread_count}` |
| `POST /b/{biz}/notifications/{nid}/read` | member | `{id, read_at}` |
| `POST /b/{biz}/notifications/read-all` | member | `{marked}` |
| `GET /b/{biz}/alert-settings` | member | settings + `defaults: bool` |
| `POST /b/{biz}/alert-settings` | owner | any subset of the settings fields |
| `GET /health/worker` | anyone | see §1 |
| `POST /internal/scheduled` | cron token | see §1 |

`action` = `{id, kind, status, title, rationale, evidence, payload, payload_hash, version, source, detector, created_by
('sunday'|'user'), approved_by, approved_at, result, verified, error, due_at, expires_at, executed_at, created_at, updated_at}`.

## 5. Tables, grants, immutability

New: `sd.jobs`, `sd.worker_heartbeats`, `sd.scheduler_slots`, `sd.suppliers` (+ nullable `sd.products.supplier_id`),
`sd.actions`, `sd.action_events`, `sd.purchase_orders`, `sd.purchase_order_lines`, `sd.reports`, `sd.notifications`,
`sd.alert_settings`. RLS enabled on all.

`ss_api`: select/insert on the new tables except suppliers (select only); column-level update only on job state,
heartbeats, slots, action state, `notifications.read_at` and alert settings. No DELETE anywhere. Append-only (trigger
`ss.tg_reject_mutation`): `action_events`, `purchase_orders`, `purchase_order_lines`, `reports`. `ss_seeder`: insert
suppliers, update `products.supplier_id`. Suppliers in the seed are synthetic (`synthetic = true`, fake `+91 00000 …`
numbers, `.invalid` e-mail domains); Sunday never contacts anyone.

## 6. Settings

| env | default | |
|---|---|---|
| `SUNDAY_WORKER_MODE` | `inline` | `inline` \| `external` \| `off` |
| `SUNDAY_WORKER_POLL_S` | 5 | idle poll interval |
| `SUNDAY_WORKER_BATCH` | 5 | jobs per iteration |
| `SUNDAY_JOB_LOCK_TIMEOUT_MIN` | 10 | lease expiry |
| `SUNDAY_CRON_TOKEN` | unset | ≥ 24 chars; unset disables the cron route |
| `SUNDAY_SCAN_INTERVAL_MIN` | 15 | proactive scan period |
| `SUNDAY_MEMORY_SWEEP_MIN` | 60 | memory sweep period |
| `SUNDAY_DAILY_REPORT_HOUR_IST` | 7 | IST hour from which the previous complete IST day is reported (plus a 2-day backfill) |
| `SUNDAY_PROPOSAL_TTL_HOURS` | 72 | proposal expiry |

Tests: `apps/api/tests/test_sunday_jobs.py`, `test_sunday_actions.py`, `test_sunday_proactive.py`, and the generated
isolation matrix in `test_sunday_isolation.py`.
