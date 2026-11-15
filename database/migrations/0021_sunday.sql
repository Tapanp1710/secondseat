-- 0021: Sunday (hackathon/sunday-autonomous-build). A shared business platform for several businesses (Kirana, WovenWhale)
-- in a separate schema `sd`. Every row carries business_id; the API resolves the caller's membership server-side and
-- scopes every query to it. Money is integer paise; quantities are integer milli-units (1 kg = 1000).
-- Additive only: nothing in schema ss is changed.

create schema if not exists sd;
revoke all on schema sd from public;
grant usage on schema sd to ss_api, ss_seeder;

create table sd.businesses (
  id          text primary key check (id ~ '^[a-z][a-z0-9_]{1,30}$'),
  name        text not null,
  kind        text not null check (kind in ('kirana', 'fashion')),
  tagline     text,
  currency    text not null default 'INR' check (currency = 'INR'),
  demo_data   boolean not null default true,
  created_at  timestamptz not null default now()
);

create table sd.business_members (
  business_id text not null references sd.businesses(id),
  user_id     uuid not null references ss.app_users(id),
  role        text not null check (role in ('owner', 'staff')),
  created_at  timestamptz not null default now(),
  primary key (business_id, user_id)
);
create index on sd.business_members (user_id);

create table sd.products (
  id              bigint generated always as identity primary key,
  business_id     text not null references sd.businesses(id),
  sku             text not null,
  name            text not null,
  category        text not null,
  unit            text not null check (unit in ('kg', 'g', 'l', 'ml', 'piece', 'pack')),
  price_paise     int not null check (price_paise > 0),
  stock_milli     bigint not null check (stock_milli >= 0),
  low_stock_milli bigint not null default 0 check (low_stock_milli >= 0),
  aliases         text[] not null default '{}',
  description     text,
  image_hint      text,
  active          boolean not null default true,
  updated_at      timestamptz not null default now(),
  unique (business_id, sku),
  unique (business_id, id)
);
create index on sd.products (business_id, category);

create table sd.customers (
  id          bigint generated always as identity primary key,
  business_id text not null references sd.businesses(id),
  name        text not null,
  created_at  timestamptz not null default now()
);
create index on sd.customers (business_id);

create table sd.orders (
  id              bigint generated always as identity primary key,
  business_id     text not null references sd.businesses(id),
  channel         text not null check (channel in ('storefront', 'counter')),
  status          text not null default 'completed' check (status in ('completed', 'cancelled')),
  customer_id     bigint references sd.customers(id),
  customer_name   text,
  total_paise     bigint not null check (total_paise >= 0),
  idempotency_key text not null,
  decision_id     bigint,
  created_by      uuid references ss.app_users(id),
  created_at      timestamptz not null default now(),
  unique (business_id, idempotency_key)
);
create index on sd.orders (business_id, created_at);
create index on sd.orders (customer_id);
create index on sd.orders (created_by);

create table sd.order_items (
  id               bigint generated always as identity primary key,
  order_id         bigint not null references sd.orders(id),
  business_id      text not null,
  product_id       bigint not null,
  qty_milli        bigint not null check (qty_milli > 0),
  unit_price_paise int not null check (unit_price_paise > 0),
  line_paise       bigint not null check (line_paise >= 0),
  foreign key (business_id, product_id) references sd.products(business_id, id)
);
create index on sd.order_items (order_id);
create index on sd.order_items (business_id, product_id);

-- Append-only stock ledger: every stock change has a reason and a reference.
create table sd.inventory_movements (
  id          bigint generated always as identity primary key,
  business_id text not null,
  product_id  bigint not null,
  delta_milli bigint not null check (delta_milli <> 0),
  reason      text not null check (reason in ('storefront_order', 'counter_sale', 'restock', 'adjustment', 'seed')),
  ref         text,
  actor       uuid references ss.app_users(id),
  at          timestamptz not null default now(),
  foreign key (business_id, product_id) references sd.products(business_id, id)
);
create index on sd.inventory_movements (business_id, product_id, at);
create index on sd.inventory_movements (actor);

create table sd.conversations (
  id          uuid primary key default gen_random_uuid(),
  business_id text not null references sd.businesses(id),
  kind        text not null check (kind in ('counter', 'meeting')),
  title       text not null default '' check (length(title) <= 200),
  status      text not null default 'active' check (status in ('active', 'ended')),
  state       text not null default 'IDLE' check (state in ('IDLE', 'CUSTOMER_SPEAKING', 'SHOPKEEPER_DETECTED',
                                                            'CONVERSATION_ACTIVE', 'CONVERSATION_ENDED', 'UNCERTAIN')),
  consent     boolean not null check (consent),
  source      text not null default 'typed',
  started_by  uuid not null references ss.app_users(id),
  started_at  timestamptz not null default now(),
  ended_at    timestamptz,
  unique (business_id, id)
);
create index on sd.conversations (business_id, kind, started_at);
create index on sd.conversations (started_by);

create table sd.utterances (
  id                 bigint generated always as identity primary key,
  conversation_id    uuid not null,
  business_id        text not null,
  speaker_role       text not null check (speaker_role in ('shopkeeper', 'customer', 'unknown', 'participant')),
  speaker_label      text not null default '',
  speaker_confidence numeric(3,2) not null default 1 check (speaker_confidence between 0 and 1),
  text               text not null check (length(text) between 1 and 4000),
  start_ms           int,
  end_ms             int,
  transcript_origin  text not null check (transcript_origin in ('live_stt', 'sarvam', 'dev_fixture', 'typed', 'upload', 'demo_script')),
  stt_confidence     numeric(3,2),
  idempotency_key    text not null,
  created_at         timestamptz not null default now(),
  unique (conversation_id, idempotency_key),
  foreign key (business_id, conversation_id) references sd.conversations(business_id, id)
);
create index on sd.utterances (conversation_id, id);
create index on sd.utterances (business_id);

-- Negotiations derived from a conversation (re-derived on every utterance; keyed by the extractor's stable key).
create table sd.counter_transactions (
  id                 bigint generated always as identity primary key,
  business_id        text not null,
  conversation_id    uuid not null,
  key                text not null,
  product_id         bigint not null,
  state              text not null check (state in ('PENDING', 'NEGOTIATING', 'AGREED', 'COMPLETED', 'REJECTED', 'CANCELLED')),
  qty_milli          bigint,
  agreed_price_paise int,
  agreed_total_paise bigint,
  offers             jsonb not null default '[]',
  confidence         numeric(3,2) not null,
  uncertainty        text[] not null default '{}',
  evidence           bigint[] not null default '{}',
  updated_at         timestamptz not null default now(),
  unique (conversation_id, key),
  foreign key (business_id, conversation_id) references sd.conversations(business_id, id),
  foreign key (business_id, product_id) references sd.products(business_id, id)
);
create index on sd.counter_transactions (business_id, state);

-- The pending decisions queue. A decision is the only path from a conversation to a stock or revenue change, and it is
-- executed only on an explicit human confirmation.
create table sd.decisions (
  id               bigint generated always as identity primary key,
  business_id      text not null,
  conversation_id  uuid,
  transaction_id   bigint references sd.counter_transactions(id),
  kind             text not null check (kind = 'record_sale'),
  status           text not null default 'pending' check (status in ('pending', 'deferred', 'needs_clarification', 'confirmed',
                                                                     'rejected', 'stale', 'superseded')),
  version          int not null default 1 check (version >= 1),
  product_id       bigint not null,
  qty_milli        bigint not null check (qty_milli > 0),
  unit_price_paise int not null check (unit_price_paise > 0),
  total_paise      bigint not null check (total_paise > 0),
  confidence       numeric(3,2) not null,
  uncertainty      text[] not null default '{}',
  question         text not null,
  evidence         jsonb not null default '[]',
  note             text,
  decided_by       uuid references ss.app_users(id),
  decided_at       timestamptz,
  applied_order_id bigint references sd.orders(id),
  created_at       timestamptz not null default now(),
  check ((status = 'confirmed') = (applied_order_id is not null)),
  foreign key (business_id, product_id) references sd.products(business_id, id),
  foreign key (business_id, conversation_id) references sd.conversations(business_id, id)
);
create index on sd.decisions (business_id, status, created_at);
create index on sd.decisions (transaction_id);
create index on sd.decisions (decided_by);
create index on sd.decisions (applied_order_id);
create unique index decisions_one_open_per_txn on sd.decisions (transaction_id)
  where status in ('pending', 'deferred', 'needs_clarification') and transaction_id is not null;
alter table sd.orders add constraint orders_decision_fk foreign key (decision_id) references sd.decisions(id);
create unique index orders_one_per_decision on sd.orders (decision_id) where decision_id is not null;

-- Append-only decision history; the idempotency key makes every action apply at most once.
create table sd.decision_events (
  id              bigint generated always as identity primary key,
  decision_id     bigint not null references sd.decisions(id),
  business_id     text not null,
  action          text not null check (action in ('created', 'updated_by_conversation', 'deferred', 'clarification_requested',
                                                  'edited', 'confirmed', 'rejected', 'stale', 'superseded')),
  actor           uuid references ss.app_users(id),
  idempotency_key text,
  detail          jsonb not null default '{}',
  at              timestamptz not null default now(),
  unique (business_id, idempotency_key)
);
create index on sd.decision_events (decision_id, id);
create index on sd.decision_events (actor);

-- Meeting outputs (WovenWhale): derived, re-generated by "analyse"; the transcript stays the source of truth.
create table sd.meeting_outputs (
  id              bigint generated always as identity primary key,
  business_id     text not null,
  conversation_id uuid not null,
  kind            text not null check (kind in ('summary', 'decision', 'action_item', 'open_question', 'topic')),
  text            text not null,
  speaker         text,
  owner           text,
  due_on          date,
  utterance_id    bigint references sd.utterances(id),
  generation      int not null default 1,
  created_at      timestamptz not null default now(),
  foreign key (business_id, conversation_id) references sd.conversations(business_id, id)
);
create index on sd.meeting_outputs (business_id, conversation_id, generation);
create index on sd.meeting_outputs (utterance_id);

-- Enrolled shopkeeper voice: derived features only (never audio).
create table sd.speaker_profiles (
  business_id text not null references sd.businesses(id),
  user_id     uuid not null references ss.app_users(id),
  method      text not null,
  profile     jsonb not null,
  samples     int not null check (samples > 0),
  consent     boolean not null check (consent),
  updated_at  timestamptz not null default now(),
  primary key (business_id, user_id)
);
create index on sd.speaker_profiles (user_id);

-- ───────────── immutability ─────────────
create trigger sd_utterances_immutable before update or delete on sd.utterances for each row execute function ss.tg_reject_mutation();
create trigger sd_inventory_movements_immutable before update or delete on sd.inventory_movements for each row execute function ss.tg_reject_mutation();
create trigger sd_decision_events_immutable before update or delete on sd.decision_events for each row execute function ss.tg_reject_mutation();
create trigger sd_order_items_immutable before update or delete on sd.order_items for each row execute function ss.tg_reject_mutation();

-- ───────────── grants and RLS ─────────────
revoke all on all tables in schema sd from public, anon, authenticated;
grant select, insert on all tables in schema sd to ss_api;
grant select, insert on all tables in schema sd to ss_seeder;
grant usage on all sequences in schema sd to ss_api, ss_seeder;
grant update (price_paise, stock_milli, low_stock_milli, active, updated_at) on sd.products to ss_api, ss_seeder;
grant update (status, state, ended_at, source) on sd.conversations to ss_api;
grant update (state, qty_milli, agreed_price_paise, agreed_total_paise, offers, confidence, uncertainty, evidence, updated_at,
              product_id) on sd.counter_transactions to ss_api;
grant update (status, version, product_id, qty_milli, unit_price_paise, total_paise, confidence, uncertainty, question, evidence,
              note, decided_by, decided_at, applied_order_id) on sd.decisions to ss_api;
grant update (decision_id) on sd.orders to ss_api;
grant update (method, profile, samples, consent, updated_at) on sd.speaker_profiles to ss_api;
grant delete on sd.meeting_outputs to ss_api;  -- derived output, regenerated by analysis
grant update (role) on sd.business_members to ss_seeder;

do $$
declare t text;
begin
  foreach t in array array['businesses','business_members','products','customers','orders','order_items','inventory_movements',
                           'conversations','utterances','counter_transactions','decisions','decision_events','meeting_outputs',
                           'speaker_profiles'] loop
    execute format('alter table sd.%I enable row level security', t);
    execute format('create policy app_read on sd.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy app_insert on sd.%I for insert to ss_api, ss_seeder with check (true)', t);
  end loop;
end $$;
create policy app_update on sd.products for update to ss_api, ss_seeder using (true) with check (true);
create policy app_update on sd.conversations for update to ss_api using (true) with check (true);
create policy app_update on sd.counter_transactions for update to ss_api using (true) with check (true);
create policy app_update on sd.decisions for update to ss_api using (true) with check (true);
create policy app_update on sd.orders for update to ss_api using (true) with check (true);
create policy app_update on sd.speaker_profiles for update to ss_api using (true) with check (true);
create policy app_update on sd.business_members for update to ss_seeder using (true) with check (true);
create policy app_delete on sd.meeting_outputs for delete to ss_api using (true);
