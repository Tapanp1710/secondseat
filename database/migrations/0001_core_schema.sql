-- SecondSeat core schema.
-- Everything lives in the dedicated `ss` schema, which is NOT exposed through
-- Supabase's PostgREST API. Only the two application roles created in
-- 0002_roles_and_security.sql can read it.

create extension if not exists pgcrypto with schema extensions;

create schema if not exists ss;

-- ───────────────────────── Organisation settings ─────────────────────────
create table ss.org_settings (
  key   text primary key,
  value text not null
);

-- ───────────────────────── People ─────────────────────────
create table ss.employees (
  id          int primary key,
  name        text not null,
  title       text not null,
  department  text not null,
  email       text not null unique
);

create table ss.app_users (
  id             uuid primary key default gen_random_uuid(),
  email          text not null unique,
  display_name   text not null,
  role           text not null check (role in ('executive','manager','analyst','viewer')),
  employee_id    int references ss.employees(id),
  password_hash  text not null,
  created_at     timestamptz not null default now()
);

-- ───────────────────────── Commerce operations ─────────────────────────
create table ss.suppliers (
  id              int primary key,
  code            text not null unique,
  name            text not null,
  city            text not null,
  state           text not null,
  speciality      text not null,
  base_lead_days  int  not null check (base_lead_days > 0),
  onboarded_on    date not null
);

create table ss.products (
  id             int primary key,
  sku            text not null unique,
  name           text not null,
  category       text not null,
  fabric         text not null,
  supplier_id    int  not null references ss.suppliers(id),
  unit_cost      numeric(10,2) not null check (unit_cost > 0),
  list_price     numeric(10,2) not null check (list_price > unit_cost),
  launched_on    date not null,
  reorder_point  int  not null check (reorder_point >= 0),
  reorder_qty    int  not null check (reorder_qty > 0),
  lifecycle      text not null check (lifecycle in ('core','seasonal','new','clearance'))
);
create index on ss.products (category);
create index on ss.products (supplier_id);

create table ss.customers (
  id           int primary key,
  code         text not null unique,
  name         text not null,
  city         text not null,
  state        text not null,
  segment      text not null check (segment in ('new','repeat','loyal','wholesale')),
  acquired_on  date not null,
  channel      text not null
);

create table ss.promotions (
  id              int primary key,
  code            text not null unique,
  name            text not null,
  starts_on       date not null,
  ends_on         date not null check (ends_on >= starts_on),
  discount_pct    numeric(5,2) not null check (discount_pct > 0 and discount_pct < 80),
  scope_category  text,
  owner_id        int references ss.employees(id),
  rationale       text not null,
  outcome_summary text
);

create table ss.orders (
  id               bigint primary key,
  order_no         text not null unique,
  customer_id      int not null references ss.customers(id),
  placed_at        timestamptz not null,
  channel          text not null check (channel in ('web','app','marketplace','wholesale')),
  status           text not null check (status in ('placed','backordered','shipped','delivered','cancelled','returned','partially_returned','failed_delivery')),
  promotion_id     int references ss.promotions(id),
  gross_amount     numeric(12,2) not null,
  discount_amount  numeric(12,2) not null default 0,
  net_amount       numeric(12,2) not null,
  ship_city        text not null,
  ship_state       text not null
);
create index on ss.orders (placed_at);
create index on ss.orders (customer_id);
create index on ss.orders (status);
create index on ss.orders (promotion_id);

create table ss.order_items (
  id          bigint primary key,
  order_id    bigint not null references ss.orders(id),
  product_id  int not null references ss.products(id),
  qty         int not null check (qty > 0),
  unit_price  numeric(10,2) not null,
  unit_cost   numeric(10,2) not null,
  discount    numeric(10,2) not null default 0,
  line_total  numeric(12,2) not null
);
create index on ss.order_items (order_id);
create index on ss.order_items (product_id);

create table ss.inventory_snapshots (
  snapshot_date  date not null,
  product_id     int not null references ss.products(id),
  on_hand        int not null check (on_hand >= 0),
  reserved       int not null check (reserved >= 0),
  available      int not null,
  inbound        int not null default 0,
  primary key (snapshot_date, product_id)
);
create index on ss.inventory_snapshots (product_id, snapshot_date);

create table ss.inventory_movements (
  id          bigint primary key,
  product_id  int not null references ss.products(id),
  moved_at    timestamptz not null,
  kind        text not null check (kind in ('sale','receipt','return','adjustment','write_off')),
  qty         int not null,
  reference   text
);
create index on ss.inventory_movements (product_id, moved_at);

create table ss.purchase_orders (
  id            int primary key,
  po_no         text not null unique,
  supplier_id   int not null references ss.suppliers(id),
  product_id    int not null references ss.products(id),
  qty           int not null check (qty > 0),
  unit_cost     numeric(10,2) not null,
  ordered_on    date not null,
  promised_on   date not null,
  received_on   date,
  status        text not null check (status in ('open','in_transit','received','cancelled')),
  notes         text
);
create index on ss.purchase_orders (supplier_id, ordered_on);
create index on ss.purchase_orders (product_id);
create index on ss.purchase_orders (status);

create table ss.shipments (
  id            bigint primary key,
  order_id      bigint not null references ss.orders(id),
  carrier       text not null,
  shipped_at    timestamptz,
  promised_by   date not null,
  delivered_at  timestamptz,
  status        text not null check (status in ('pending','in_transit','delivered','failed','returned_to_origin'))
);
create index on ss.shipments (order_id);
create index on ss.shipments (status);

create table ss.shipment_events (
  id           bigint primary key,
  shipment_id  bigint not null references ss.shipments(id),
  event_at     timestamptz not null,
  event_type   text not null,
  location     text not null,
  note         text
);
create index on ss.shipment_events (shipment_id);

create table ss.returns (
  id             int primary key,
  order_id       bigint not null references ss.orders(id),
  order_item_id  bigint not null references ss.order_items(id),
  product_id     int not null references ss.products(id),
  requested_at   timestamptz not null,
  reason         text not null,
  status         text not null check (status in ('requested','received','refunded','rejected')),
  refund_amount  numeric(10,2) not null default 0,
  refunded_at    timestamptz
);
create index on ss.returns (product_id);
create index on ss.returns (requested_at);

create table ss.support_tickets (
  id           int primary key,
  customer_id  int not null references ss.customers(id),
  order_id     bigint references ss.orders(id),
  opened_at    timestamptz not null,
  channel      text not null,
  category     text not null,
  priority     text not null check (priority in ('low','normal','high','urgent')),
  status       text not null check (status in ('open','resolved','escalated')),
  resolved_at  timestamptz,
  summary      text not null
);
create index on ss.support_tickets (opened_at);
create index on ss.support_tickets (category);

-- ───────────────────────── Organisational memory ─────────────────────────
create table ss.meetings (
  id          int primary key,
  held_at     timestamptz not null,
  title       text not null,
  department  text not null,
  attendees   int[] not null,
  summary     text not null,
  source_ref  text not null
);

create table ss.decisions (
  id                   int primary key,
  decided_at           timestamptz not null,
  title                text not null,
  department           text not null,
  owner_id             int not null references ss.employees(id),
  meeting_id           int references ss.meetings(id),
  rationale            text not null,
  alternatives         text,
  entities             jsonb not null default '[]',
  expected_outcome     text,
  actual_outcome       text,
  outcome_status       text not null check (outcome_status in ('positive','negative','mixed','pending')),
  outcome_recorded_at  timestamptz,
  source_ref           text not null
);
create index on ss.decisions (decided_at);

create table ss.commitments (
  id           int primary key,
  made_at      timestamptz not null,
  owner_id     int not null references ss.employees(id),
  department   text not null,
  description  text not null,
  due_on       date not null,
  status       text not null check (status in ('open','done','missed')),
  resolved_at  timestamptz,
  decision_id  int references ss.decisions(id),
  meeting_id   int references ss.meetings(id),
  entities     jsonb not null default '[]'
);
create index on ss.commitments (status, due_on);

-- Unified, searchable memory index. Every row points back at its source record.
create table ss.memory_items (
  id            text primary key,              -- e.g. 'decision:42'
  kind          text not null check (kind in ('decision','meeting','commitment','event','escalation','recommendation','supplier_commitment','objective')),
  occurred_at   timestamptz not null,
  department    text not null,
  title         text not null,
  description   text not null,
  entities      jsonb not null default '[]',   -- [{"type":"supplier","id":3,"name":"..."}]
  evidence      jsonb not null default '[]',   -- [{"table":"purchase_orders","id":17}]
  outcome       text,
  source_table  text not null,
  source_id     text not null,
  search        tsvector generated always as (
                  to_tsvector('english', coalesce(title,'') || ' ' || coalesce(description,'') || ' ' || coalesce(outcome,''))
                ) stored
);
create index on ss.memory_items using gin (search);
create index on ss.memory_items (kind, occurred_at);

-- ───────────────────────── Prediction ledger (append-only) ─────────────────────────
create table ss.predictions (
  seq              bigint not null unique,           -- assigned by trigger, gap-free
  id               uuid primary key default gen_random_uuid(),
  domain           text not null check (domain in ('demand','stockout','supplier_delay')),
  entity_type      text not null check (entity_type in ('product','purchase_order','supplier')),
  entity_id        text not null,
  origin           text not null check (origin in ('historical_replay','live')),
  issued_as_of     timestamptz not null,             -- business time the forecast is made "as of"
  data_cutoff      timestamptz not null,             -- latest data the model was allowed to see
  target_start     date not null,
  target_end       date not null,
  model_version    text not null,
  predicted_value  numeric,                          -- quantity forecasts
  predicted_prob   numeric check (predicted_prob is null or (predicted_prob >= 0 and predicted_prob <= 1)),
  interval_low     numeric,
  interval_high    numeric,
  interval_level   numeric check (interval_level is null or (interval_level > 0 and interval_level < 1)),
  baselines        jsonb not null default '{}',
  evidence         jsonb not null default '[]',
  supersedes       uuid references ss.predictions(id),
  recorded_at      timestamptz not null,             -- real wall-clock insertion time (server)
  prev_hash        text not null,
  hash             text not null unique,
  check (data_cutoff <= issued_as_of),
  check (target_start > data_cutoff::date),          -- no forecasting the already-observed past
  check (target_end >= target_start),
  check (predicted_value is not null or predicted_prob is not null)
);
create index on ss.predictions (domain, target_end);
create index on ss.predictions (entity_type, entity_id);

create table ss.prediction_evaluations (
  seq                bigint not null unique,
  id                 uuid primary key default gen_random_uuid(),
  prediction_id      uuid not null unique references ss.predictions(id),
  evaluator_version  text not null,
  actual_value       numeric,
  actual_outcome     boolean,
  metrics            jsonb not null,
  observed_through   date not null,
  recorded_at        timestamptz not null,
  prev_hash          text not null,
  hash               text not null unique
);

-- Canonical text payloads hashed into the chain. Both the insert trigger and the
-- verifier use these functions, so the representation can never drift.
create or replace function ss.prediction_payload(p ss.predictions) returns text
language sql stable as $$
  select concat_ws('|',
    p.seq, p.id, p.domain, p.entity_type, p.entity_id, p.origin,
    to_char(p.issued_as_of at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
    to_char(p.data_cutoff  at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
    p.target_start, p.target_end, p.model_version,
    coalesce(p.predicted_value::text,'∅'), coalesce(p.predicted_prob::text,'∅'),
    coalesce(p.interval_low::text,'∅'), coalesce(p.interval_high::text,'∅'), coalesce(p.interval_level::text,'∅'),
    p.baselines::text, p.evidence::text, coalesce(p.supersedes::text,'∅'),
    to_char(p.recorded_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
    p.prev_hash)
$$;

create or replace function ss.evaluation_payload(e ss.prediction_evaluations) returns text
language sql stable as $$
  select concat_ws('|',
    e.seq, e.id, e.prediction_id, e.evaluator_version,
    coalesce(e.actual_value::text,'∅'), coalesce(e.actual_outcome::text,'∅'),
    e.metrics::text, e.observed_through,
    to_char(e.recorded_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
    e.prev_hash)
$$;

-- Sequencing + hashing happen inside the database under a transaction-scoped
-- advisory lock, so concurrent writers cannot fork the chain and clients cannot
-- choose their own seq, timestamp or hash.
create or replace function ss.tg_predictions_chain() returns trigger
language plpgsql security definer set search_path = ss, extensions, pg_temp as $$
declare last_seq bigint; last_hash text;
begin
  perform pg_advisory_xact_lock(hashtext('ss.predictions.chain'));
  select seq, hash into last_seq, last_hash from ss.predictions order by seq desc limit 1;
  new.seq         := coalesce(last_seq, 0) + 1;
  new.prev_hash   := coalesce(last_hash, repeat('0', 64));
  new.recorded_at := clock_timestamp();
  if new.id is null then new.id := gen_random_uuid(); end if;
  if new.supersedes is not null and not exists (select 1 from ss.predictions where id = new.supersedes) then
    raise exception 'supersedes references unknown prediction %', new.supersedes;
  end if;
  new.hash := encode(extensions.digest(ss.prediction_payload(new), 'sha256'), 'hex');
  return new;
end $$;

create or replace function ss.tg_evaluations_chain() returns trigger
language plpgsql security definer set search_path = ss, extensions, pg_temp as $$
declare last_seq bigint; last_hash text; p ss.predictions;
begin
  perform pg_advisory_xact_lock(hashtext('ss.prediction_evaluations.chain'));
  select * into p from ss.predictions where id = new.prediction_id;
  if p.id is null then raise exception 'unknown prediction %', new.prediction_id; end if;
  -- An outcome can only be scored once its whole target window has been observed.
  if new.observed_through < p.target_end then
    raise exception 'cannot evaluate prediction % before its target period ends (% < %)', p.id, new.observed_through, p.target_end;
  end if;
  select seq, hash into last_seq, last_hash from ss.prediction_evaluations order by seq desc limit 1;
  new.seq         := coalesce(last_seq, 0) + 1;
  new.prev_hash   := coalesce(last_hash, repeat('0', 64));
  new.recorded_at := clock_timestamp();
  if new.id is null then new.id := gen_random_uuid(); end if;
  new.hash := encode(extensions.digest(ss.evaluation_payload(new), 'sha256'), 'hex');
  return new;
end $$;

create or replace function ss.tg_reject_mutation() returns trigger
language plpgsql as $$
begin
  raise exception '% is append-only: % is not permitted', tg_table_name, tg_op
    using errcode = 'insufficient_privilege';
end $$;

create trigger predictions_chain before insert on ss.predictions
  for each row execute function ss.tg_predictions_chain();
create trigger predictions_immutable before update or delete on ss.predictions
  for each row execute function ss.tg_reject_mutation();
create trigger predictions_no_truncate before truncate on ss.predictions
  for each statement execute function ss.tg_reject_mutation();

create trigger evaluations_chain before insert on ss.prediction_evaluations
  for each row execute function ss.tg_evaluations_chain();
create trigger evaluations_immutable before update or delete on ss.prediction_evaluations
  for each row execute function ss.tg_reject_mutation();
create trigger evaluations_no_truncate before truncate on ss.prediction_evaluations
  for each statement execute function ss.tg_reject_mutation();

-- Recomputes every hash and link. Returns zero rows when the chain is intact.
create or replace function ss.verify_ledger()
returns table (ledger text, seq bigint, problem text)
language sql stable security definer set search_path = ss, extensions, pg_temp as $$
  with p as (
    select x.seq, x.hash, x.prev_hash,
           encode(extensions.digest(ss.prediction_payload(x), 'sha256'), 'hex') as recomputed,
           lag(x.hash) over (order by x.seq) as expected_prev,
           lag(x.seq)  over (order by x.seq) as prior_seq
    from ss.predictions x
  ), e as (
    select y.seq, y.hash, y.prev_hash,
           encode(extensions.digest(ss.evaluation_payload(y), 'sha256'), 'hex') as recomputed,
           lag(y.hash) over (order by y.seq) as expected_prev,
           lag(y.seq)  over (order by y.seq) as prior_seq
    from ss.prediction_evaluations y
  ), checks as (
    select 'predictions'::text as ledger, * from p
    union all
    select 'prediction_evaluations', * from e
  )
  select c.ledger, c.seq,
         case when c.hash <> c.recomputed then 'hash mismatch'
              when c.prev_hash <> coalesce(c.expected_prev, repeat('0',64)) then 'broken link'
              else 'sequence gap' end
  from checks c
  where c.hash <> c.recomputed
     or c.prev_hash <> coalesce(c.expected_prev, repeat('0',64))
     or c.seq <> coalesce(c.prior_seq, 0) + 1
$$;

-- ───────────────────────── Decision room, scenarios, conversations, audit ─────────────────────────
create table ss.decision_reviews (
  id                 uuid primary key default gen_random_uuid(),
  created_at         timestamptz not null default now(),
  created_by         uuid not null references ss.app_users(id),
  proposal           text not null check (length(proposal) between 5 and 2000),
  parsed             jsonb not null,
  evidence           jsonb not null,
  risks              jsonb not null,
  recommendation     text not null,
  verdict            text not null check (verdict in ('proceed','proceed_with_conditions','advise_against','insufficient_information')),
  final_decision     text check (final_decision in ('accepted','modified','rejected')),
  final_note         text,
  final_decided_by   uuid references ss.app_users(id),
  final_decided_at   timestamptz,
  outcome            text,
  outcome_recorded_at timestamptz
);

-- SecondSeat's analysis is frozen once written; management may only append its
-- own decision and, later, the observed outcome.
create or replace function ss.tg_decision_review_guard() returns trigger
language plpgsql as $$
begin
  if (new.proposal, new.parsed, new.evidence, new.risks, new.recommendation, new.verdict, new.created_at, new.created_by)
     is distinct from
     (old.proposal, old.parsed, old.evidence, old.risks, old.recommendation, old.verdict, old.created_at, old.created_by) then
    raise exception 'SecondSeat analysis on a decision review is immutable';
  end if;
  if old.final_decision is not null and new.final_decision is distinct from old.final_decision then
    raise exception 'final decision already recorded';
  end if;
  return new;
end $$;
create trigger decision_reviews_guard before update on ss.decision_reviews
  for each row execute function ss.tg_decision_review_guard();

-- Hypothetical scenarios are physically separate from the ledger and memory.
create table ss.scenario_runs (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  created_by    uuid not null references ss.app_users(id),
  kind          text not null check (kind in ('order_quantity','promotion','supplier_change','reorder_point','delivery_commitment')),
  inputs        jsonb not null,
  results       jsonb not null,
  is_hypothetical boolean not null default true check (is_hypothetical)
);

create table ss.conversations (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references ss.app_users(id),
  created_at  timestamptz not null default now(),
  channel     text not null check (channel in ('text','voice'))
);

create table ss.messages (
  id               bigint generated always as identity primary key,
  conversation_id  uuid not null references ss.conversations(id),
  role             text not null check (role in ('user','assistant')),
  content          text not null,
  created_at       timestamptz not null default now(),
  tool_trace       jsonb not null default '[]',
  provider         text
);
create index on ss.messages (conversation_id, id);

create table ss.audit_events (
  id         bigint generated always as identity primary key,
  at         timestamptz not null default clock_timestamp(),
  actor      text not null,
  action     text not null,
  target     text,
  detail     jsonb not null default '{}'
);
create trigger audit_immutable before update or delete on ss.audit_events
  for each row execute function ss.tg_reject_mutation();

-- Evaluation status is derived, never stored on the immutable prediction row.
create view ss.prediction_status with (security_invoker = true) as
select p.*, e.id as evaluation_id, e.actual_value, e.actual_outcome, e.metrics, e.recorded_at as evaluated_at,
       case when e.id is not null then 'evaluated'
            when p.target_end <= (select value::date from ss.org_settings where key = 'sim_as_of') then 'awaiting_evaluation'
            else 'awaiting_outcome' end as evaluation_status
from ss.predictions p
left join ss.prediction_evaluations e on e.prediction_id = p.id;
