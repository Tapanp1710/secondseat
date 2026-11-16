-- 0025: Sunday business memory engine. Persistent, searchable, per-business memories with provenance (where each fact came
-- from), an epistemic status (verified / user_provided / inferred / hypothesis / outdated), confidence and optional expiry.
-- Every row carries business_id; the API scopes every query by the caller's verified membership (same rule as 0021).
-- Memory content may quote transcripts: it is stored and returned as data, never interpreted.
-- No deletes: a wrong or stale memory is marked outdated (audited in the append-only sd.memory_events).
-- Search uses a 'simple' tsvector (no stemming, so Hindi/Telugu/English tokens all work) plus pg_trgm on the subject.

create extension if not exists pg_trgm with schema extensions;

create table sd.memories (
  id            bigint generated always as identity primary key,
  business_id   text not null references sd.businesses(id),
  kind          text not null check (kind in ('customer_preference', 'negotiation_outcome', 'supplier', 'owner_decision', 'transaction',
                                              'inventory_change', 'operational_issue', 'recurring_problem', 'approved_recommendation',
                                              'decision_outcome', 'meeting', 'note')),
  subject       text not null check (length(subject) between 1 and 200),
  content       text not null check (length(content) between 1 and 4000),
  status        text not null check (status in ('verified', 'user_provided', 'inferred', 'hypothesis', 'outdated')),
  confidence    numeric(3,2) not null check (confidence between 0 and 1),
  source_type   text not null check (source_type in ('conversation', 'utterance', 'decision', 'order', 'meeting', 'action', 'user', 'system')),
  source_id     text check (source_id is null or length(source_id) <= 120),
  source_label  text check (source_label is null or length(source_label) <= 300),
  observed_at   timestamptz not null default now(),
  valid_until   timestamptz,
  dedupe_key    text not null check (dedupe_key ~ '^[0-9a-f]{64}$'),
  times_seen    int not null default 1 check (times_seen >= 1),
  last_seen_at  timestamptz not null default now(),
  superseded_by bigint references sd.memories(id),
  created_by    uuid references ss.app_users(id),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  search        tsvector generated always as (setweight(to_tsvector('simple'::regconfig, subject), 'A')
                                              || setweight(to_tsvector('simple'::regconfig, content), 'B')) stored,
  unique (business_id, id)
);
-- one live memory per fact per business; outdated rows keep their history and do not block a fresh observation
create unique index memories_live_dedupe on sd.memories (business_id, dedupe_key) where status <> 'outdated';
create index memories_search on sd.memories using gin (search);
create index memories_subject_trgm on sd.memories using gin (lower(subject) extensions.gin_trgm_ops);
create index on sd.memories (business_id, kind, last_seen_at desc);
create index on sd.memories (business_id, valid_until) where valid_until is not null;
create index on sd.memories (superseded_by);
create index on sd.memories (created_by);

-- Append-only audit of every memory change (who, what, from which source).
create table sd.memory_events (
  id          bigint generated always as identity primary key,
  memory_id   bigint not null,
  business_id text not null,
  action      text not null check (action in ('created', 'updated', 'seen_again', 'verified', 'outdated', 'expired')),
  actor       uuid references ss.app_users(id),
  detail      jsonb not null default '{}',
  at          timestamptz not null default now(),
  foreign key (business_id, memory_id) references sd.memories(business_id, id)
);
create index on sd.memory_events (memory_id, id);
create index on sd.memory_events (business_id, at);
create index on sd.memory_events (actor);

create trigger sd_memory_events_immutable before update or delete on sd.memory_events for each row execute function ss.tg_reject_mutation();
create trigger sd_memories_no_delete before delete on sd.memories for each row execute function ss.tg_reject_mutation();

-- ───────────── grants and RLS (mirrors 0021) ─────────────
revoke all on sd.memories, sd.memory_events from public, anon, authenticated;
grant select, insert on sd.memories, sd.memory_events to ss_api, ss_seeder;
grant usage on all sequences in schema sd to ss_api, ss_seeder;
grant update (status, confidence, times_seen, last_seen_at, valid_until, superseded_by, source_label, updated_at) on sd.memories to ss_api;

alter table sd.memories enable row level security;
alter table sd.memory_events enable row level security;
create policy app_read on sd.memories for select to ss_api, ss_seeder using (true);
create policy app_insert on sd.memories for insert to ss_api, ss_seeder with check (true);
create policy app_update on sd.memories for update to ss_api using (true) with check (true);
create policy app_read on sd.memory_events for select to ss_api, ss_seeder using (true);
create policy app_insert on sd.memory_events for insert to ss_api, ss_seeder with check (true);
