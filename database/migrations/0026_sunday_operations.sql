-- 0026: Sunday operations engine (docs/sunday/OPERATIONS_ENGINE.md). Additive only.
--  * a Postgres-backed job queue (sd.jobs) with leases, retries, dead letters and per-slot scheduling (no Redis);
--  * the autonomous action engine: proposals that execute only after an owner's approval bound to the exact terms shown,
--    with an append-only history, stored purchase-order DRAFTS (never sent), stored reports and synthetic suppliers;
--  * proactive notifications with per-business alert settings.
-- Every business row carries business_id; the API scopes every query to the caller's verified membership.

-- ───────────── job queue ─────────────
create table sd.jobs (
  id           bigint generated always as identity primary key,
  business_id  text references sd.businesses(id),          -- null = a global job (e.g. "scan every business")
  kind         text not null check (kind ~ '^[a-z][a-z0-9_.]{2,63}$'),
  payload      jsonb not null default '{}',
  status       text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed', 'dead')),
  attempts     int not null default 0 check (attempts >= 0),
  max_attempts int not null default 5 check (max_attempts between 1 and 25),
  run_after    timestamptz not null default now(),
  locked_by    text,
  locked_at    timestamptz,
  last_error   text check (last_error is null or length(last_error) <= 500),
  dedupe_key   text check (dedupe_key is null or length(dedupe_key) <= 300),
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  finished_at  timestamptz,
  check ((status = 'running') = (locked_at is not null))
);
-- at most one queued/running job per dedupe key (keys are prefixed with the business id by the application)
create unique index jobs_dedupe_open on sd.jobs (dedupe_key) where dedupe_key is not null and status in ('queued', 'running');
create index jobs_dedupe_any on sd.jobs (dedupe_key) where dedupe_key is not null;
create index jobs_due on sd.jobs (run_after, id) where status = 'queued';
create index jobs_running on sd.jobs (locked_at) where status = 'running';
create index on sd.jobs (business_id, created_at);

create table sd.worker_heartbeats (
  worker_id   text primary key check (length(worker_id) <= 120),
  mode        text not null check (mode in ('inline', 'external', 'cron')),
  started_at  timestamptz not null default now(),
  last_beat   timestamptz not null default now(),
  jobs_done   bigint not null default 0,
  jobs_failed bigint not null default 0
);

-- One row per periodic schedule; a slot is claimed with a conditional upsert, so restarts and several instances never
-- enqueue the same periodic run twice.
create table sd.scheduler_slots (
  name       text primary key check (length(name) <= 80),
  slot       text not null check (length(slot) <= 40),
  claimed_by text,
  claimed_at timestamptz not null default now()
);

-- ───────────── suppliers ─────────────
create table sd.suppliers (
  id          bigint generated always as identity primary key,
  business_id text not null references sd.businesses(id),
  name        text not null check (length(name) between 1 and 160),
  phone       text check (phone is null or length(phone) <= 40),
  email       text check (email is null or length(email) <= 200),
  notes       text check (notes is null or length(notes) <= 1000),
  synthetic   boolean not null default false,
  created_at  timestamptz not null default now(),
  unique (business_id, name),
  unique (business_id, id)
);
alter table sd.products add column supplier_id bigint;
alter table sd.products add constraint products_supplier_fk foreign key (business_id, supplier_id) references sd.suppliers(business_id, id);
create index on sd.products (business_id, supplier_id);

-- ───────────── actions ─────────────
create table sd.actions (
  id            bigint generated always as identity primary key,
  business_id   text not null references sd.businesses(id),
  kind          text not null check (kind in ('purchase_order_draft', 'inventory_adjustment', 'daily_report', 'price_flag',
                                              'supplier_message_draft', 'reminder', 'follow_up')),
  status        text not null default 'proposed' check (status in ('proposed', 'approved', 'executing', 'executed', 'failed',
                                                                    'rejected', 'expired', 'cancelled')),
  title         text not null check (length(title) between 1 and 200),
  rationale     text not null default '' check (length(rationale) <= 2000),
  evidence      jsonb not null default '[]',
  payload       jsonb not null,
  payload_hash  text not null check (payload_hash ~ '^[0-9a-f]{64}$'),
  version       int not null default 1 check (version >= 1),
  source        text not null check (source in ('detector', 'user', 'schedule')),
  detector      text,
  dedupe_key    text check (dedupe_key is null or length(dedupe_key) <= 200),
  created_by    text not null check (created_by = 'sunday' or created_by ~ '^[0-9a-f-]{36}$'),
  approved_by   uuid references ss.app_users(id),
  approved_at   timestamptz,
  result        jsonb,
  verified      boolean,
  error         text check (error is null or length(error) <= 500),
  due_at        timestamptz,
  expires_at    timestamptz,
  executed_at   timestamptz,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (business_id, id)
);
create unique index actions_open_dedupe on sd.actions (business_id, dedupe_key)
  where dedupe_key is not null and status in ('proposed', 'approved', 'executing');
create index on sd.actions (business_id, status, created_at);
create index on sd.actions (approved_by);
create index actions_due on sd.actions (due_at) where status in ('approved', 'executing');

create table sd.action_events (
  id              bigint generated always as identity primary key,
  action_id       bigint not null,
  business_id     text not null,
  event           text not null check (event in ('proposed', 'updated', 'approved', 'executing', 'executed', 'verified', 'failed',
                                                 'rejected', 'cancelled', 'expired')),
  actor           uuid references ss.app_users(id),
  actor_label     text not null default 'sunday' check (actor_label in ('sunday', 'user', 'worker', 'policy')),
  idempotency_key text check (idempotency_key is null or length(idempotency_key) <= 120),
  detail          jsonb not null default '{}',
  at              timestamptz not null default now(),
  unique (business_id, idempotency_key),
  foreign key (business_id, action_id) references sd.actions(business_id, id)
);
create index on sd.action_events (action_id, id);
create index on sd.action_events (actor);

-- Purchase-order DRAFTS: documents only. Nothing here is ever sent to a supplier and nothing here changes stock.
create table sd.purchase_orders (
  id           bigint generated always as identity primary key,
  business_id  text not null references sd.businesses(id),
  action_id    bigint not null,
  supplier_id  bigint,
  status       text not null default 'draft' check (status = 'draft'),
  note         text not null default 'DRAFT: not sent to any supplier' check (length(note) <= 1000),
  total_paise  bigint not null check (total_paise >= 0),
  created_at   timestamptz not null default now(),
  unique (business_id, action_id),
  unique (business_id, id),
  foreign key (business_id, action_id) references sd.actions(business_id, id),
  foreign key (business_id, supplier_id) references sd.suppliers(business_id, id)
);
create table sd.purchase_order_lines (
  id                   bigint generated always as identity primary key,
  purchase_order_id    bigint not null,
  business_id          text not null,
  product_id           bigint not null,
  qty_milli            bigint not null check (qty_milli > 0),
  est_unit_price_paise int not null check (est_unit_price_paise > 0),
  line_paise           bigint not null check (line_paise >= 0),
  foreign key (business_id, purchase_order_id) references sd.purchase_orders(business_id, id),
  foreign key (business_id, product_id) references sd.products(business_id, id)
);
create index on sd.purchase_order_lines (business_id, purchase_order_id);
create index on sd.purchase_order_lines (business_id, product_id);
create index on sd.purchase_orders (business_id, supplier_id);

-- Stored reports, computed from SQL only.
create table sd.reports (
  id          bigint generated always as identity primary key,
  business_id text not null references sd.businesses(id),
  kind        text not null check (kind = 'daily'),
  report_date date not null,
  action_id   bigint not null,
  data        jsonb not null,
  created_at  timestamptz not null default now(),
  unique (business_id, action_id),
  foreign key (business_id, action_id) references sd.actions(business_id, id)
);
create index on sd.reports (business_id, kind, report_date);

-- ───────────── proactive notifications ─────────────
create table sd.notifications (
  id          bigint generated always as identity primary key,
  business_id text not null references sd.businesses(id),
  kind        text not null check (kind ~ '^[a-z][a-z0-9_]{2,40}$'),
  severity    text not null check (severity in ('info', 'warning', 'critical')),
  title       text not null check (length(title) between 1 and 200),
  body        text not null default '' check (length(body) <= 2000),
  link        text check (link is null or length(link) <= 300),
  dedupe_key  text check (dedupe_key is null or length(dedupe_key) <= 200),
  evidence    jsonb not null default '[]',
  action_id   bigint,
  created_at  timestamptz not null default now(),
  read_at     timestamptz,
  foreign key (business_id, action_id) references sd.actions(business_id, id)
);
create index on sd.notifications (business_id, created_at desc);
create index notifications_unread on sd.notifications (business_id) where read_at is null;
create index on sd.notifications (business_id, dedupe_key, created_at);
create unique index notifications_one_per_action on sd.notifications (action_id) where action_id is not null;

create table sd.alert_settings (
  business_id          text primary key references sd.businesses(id),
  enabled_kinds        text[] not null,
  low_stock_days_cover int not null check (low_stock_days_cover between 1 and 60),
  sales_change_pct     int not null check (sales_change_pct between 5 and 500),
  decision_age_hours   int not null check (decision_age_hours between 1 and 720),
  price_deviation_pct  int not null check (price_deviation_pct between 1 and 100),
  cooldown_hours       int not null check (cooldown_hours between 1 and 720),
  updated_by           uuid references ss.app_users(id),
  updated_at           timestamptz not null default now()
);
create index on sd.alert_settings (updated_by);

-- ───────────── immutability ─────────────
create trigger sd_action_events_immutable before update or delete on sd.action_events for each row execute function ss.tg_reject_mutation();
create trigger sd_purchase_orders_immutable before update or delete on sd.purchase_orders for each row execute function ss.tg_reject_mutation();
create trigger sd_purchase_order_lines_immutable before update or delete on sd.purchase_order_lines for each row execute function ss.tg_reject_mutation();
create trigger sd_reports_immutable before update or delete on sd.reports for each row execute function ss.tg_reject_mutation();

-- ───────────── grants and RLS ─────────────
revoke all on sd.jobs, sd.worker_heartbeats, sd.scheduler_slots, sd.suppliers, sd.actions, sd.action_events, sd.purchase_orders,
              sd.purchase_order_lines, sd.reports, sd.notifications, sd.alert_settings from public, anon, authenticated;
grant select, insert on sd.jobs, sd.worker_heartbeats, sd.scheduler_slots, sd.actions, sd.action_events, sd.purchase_orders,
                        sd.purchase_order_lines, sd.reports, sd.notifications, sd.alert_settings to ss_api;
grant select on sd.suppliers to ss_api;
grant select, insert on sd.suppliers to ss_seeder;
grant update (supplier_id) on sd.products to ss_seeder;
grant usage on all sequences in schema sd to ss_api, ss_seeder;
grant update (status, attempts, run_after, locked_by, locked_at, last_error, updated_at, finished_at) on sd.jobs to ss_api;
grant update (mode, last_beat, jobs_done, jobs_failed) on sd.worker_heartbeats to ss_api;
grant update (slot, claimed_by, claimed_at) on sd.scheduler_slots to ss_api;
grant update (status, version, title, rationale, evidence, payload, payload_hash, approved_by, approved_at, result, verified, error,
              executed_at, expires_at, updated_at) on sd.actions to ss_api;
grant update (read_at) on sd.notifications to ss_api;
grant update (enabled_kinds, low_stock_days_cover, sales_change_pct, decision_age_hours, price_deviation_pct, cooldown_hours,
              updated_by, updated_at) on sd.alert_settings to ss_api;

do $$
declare t text;
begin
  foreach t in array array['jobs','worker_heartbeats','scheduler_slots','actions','action_events','purchase_orders',
                           'purchase_order_lines','reports','notifications','alert_settings'] loop
    execute format('alter table sd.%I enable row level security', t);
    execute format('create policy app_read on sd.%I for select to ss_api using (true)', t);
    execute format('create policy app_insert on sd.%I for insert to ss_api with check (true)', t);
  end loop;
  foreach t in array array['jobs','worker_heartbeats','scheduler_slots','actions','notifications','alert_settings'] loop
    execute format('create policy app_update on sd.%I for update to ss_api using (true) with check (true)', t);
  end loop;
end $$;
alter table sd.suppliers enable row level security;
create policy app_read on sd.suppliers for select to ss_api, ss_seeder using (true);
create policy seeder_insert on sd.suppliers for insert to ss_seeder with check (true);
