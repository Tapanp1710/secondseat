-- 0029: Sunday database-level business scoping (docs/sunday/FINAL_SECURITY_REVIEW.md). Additive: no table loses data.
--
-- 1. Row-level security per business. Until now every sd policy was `using (true)` and isolation lived only in the
--    application (every query filtered by the business id from core.member()). Now the API role ss_api sees and writes
--    only the rows of the business named by the TRANSACTION-LOCAL setting `sunday.business_id` (sd.current_business()),
--    which the API sets after the membership check (core.member), per job (jobs.run_job) and per business in the
--    scheduler sweeps. No setting → no rows (fail closed). Session-level settings are never used: Supabase's
--    transaction pooler shares server connections between clients.
--    Per-table decisions for ss_api:
--      * businesses, business_members: readable without a business (sign-in, the business list and the membership check
--        run before a business is known; the scheduler enumerates businesses). ss_api cannot write either (0022).
--      * worker_heartbeats, scheduler_slots: system tables without business data; open.
--      * jobs: system queue. Inside a business scope only that business's (and global) jobs are visible; with NO scope
--        (the worker claiming and finishing jobs) every job is visible. Jobs hold ids and counters, never content.
--      * every other sd table (all carry business_id): business_id = sd.current_business() for read and write.
--    ss_seeder (local seeding only) keeps one permissive policy wherever it had one before.
-- 2. sd.product_changes: append-only audit of price / low-stock threshold / availability changes (who, when, old → new,
--    reason), written by a trigger on sd.products so no code path can skip it.
-- 3. Transcript retention: sd.redact_transcripts(business, days) (SECURITY DEFINER, owned by the migration owner) is the
--    ONLY way to change an utterance: it replaces the text of utterances older than N days in ENDED conversations with
--    '[redacted after N days]' and drops the quoted text from their speech-recognition chunks. Amounts, decisions,
--    orders and the stock ledger are untouched. The append-only triggers on sd.utterances / sd.utterance_stt now admit
--    exactly that update, and only from the table owner (i.e. from inside this function).

-- ───────────── 1. business scope ─────────────

create or replace function sd.current_business() returns text
language sql stable
set search_path = pg_catalog
as $$ select nullif(current_setting('sunday.business_id', true), '') $$;
revoke all on function sd.current_business() from public;
grant execute on function sd.current_business() to ss_api, ss_seeder;

-- ───────────── 2. price / availability audit ─────────────

create table sd.product_changes (
  id                   bigint generated always as identity primary key,
  business_id          text not null,
  product_id           bigint not null,
  actor                uuid references ss.app_users(id),
  reason               text check (reason is null or length(reason) <= 300),
  old_price_paise      int not null,
  new_price_paise      int not null,
  old_low_stock_milli  bigint not null,
  new_low_stock_milli  bigint not null,
  old_active           boolean not null,
  new_active           boolean not null,
  changed_at           timestamptz not null default now(),
  foreign key (business_id, product_id) references sd.products(business_id, id)
);
create index on sd.product_changes (business_id, product_id, changed_at desc);
create index on sd.product_changes (actor);
create trigger sd_product_changes_immutable before update or delete on sd.product_changes
  for each row execute function ss.tg_reject_mutation();

create or replace function sd.tg_product_audit() returns trigger
language plpgsql
set search_path = pg_catalog
as $$
declare
  a text := nullif(current_setting('sunday.actor_id', true), '');
  r text := nullif(current_setting('sunday.change_reason', true), '');
begin
  if (new.price_paise, new.low_stock_milli, new.active) is distinct from (old.price_paise, old.low_stock_milli, old.active) then
    insert into sd.product_changes(business_id, product_id, actor, reason, old_price_paise, new_price_paise, old_low_stock_milli,
                                   new_low_stock_milli, old_active, new_active)
    values (new.business_id, new.id,
            case when a ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then a::uuid end,
            left(r, 300), old.price_paise, new.price_paise, old.low_stock_milli, new.low_stock_milli, old.active, new.active);
  end if;
  return new;
end $$;
create trigger sd_products_audit after update of price_paise, low_stock_milli, active on sd.products
  for each row execute function sd.tg_product_audit();

revoke all on sd.product_changes from public, anon, authenticated;
grant select, insert on sd.product_changes to ss_api, ss_seeder;
grant usage on all sequences in schema sd to ss_api, ss_seeder;
alter table sd.product_changes enable row level security;
create policy seeder_all on sd.product_changes for all to ss_seeder using (true) with check (true);

-- ───────────── 1 (cont.). replace the open policies ─────────────

do $$
declare
  t text;
  p record;
  had_seeder boolean;
  open_read text[] := array['businesses', 'business_members'];
  system_open text[] := array['worker_heartbeats', 'scheduler_slots'];
  scoped text[] := array['products', 'customers', 'orders', 'order_items', 'inventory_movements', 'conversations', 'utterances',
                         'counter_transactions', 'decisions', 'decision_events', 'meeting_outputs', 'speaker_profiles', 'memories',
                         'memory_events', 'suppliers', 'actions', 'action_events', 'purchase_orders', 'purchase_order_lines',
                         'reports', 'notifications', 'alert_settings', 'provider_usage', 'utterance_stt', 'product_changes'];
  missing text[];
begin
  -- every RLS table in sd must be classified here (a new table must choose its policy explicitly)
  select array_agg(c.relname::text) into missing from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname = 'sd' and c.relkind = 'r'
     and not (c.relname = any(open_read || system_open || scoped || array['jobs']));
  if missing is not null then
    raise exception 'sd tables without a policy decision: %', missing;
  end if;

  foreach t in array open_read || system_open || scoped || array['jobs'] loop
    had_seeder := t = 'product_changes' or exists (select 1 from pg_policies where schemaname = 'sd' and tablename = t
                                                    and 'ss_seeder' = any(roles));
    for p in select policyname from pg_policies where schemaname = 'sd' and tablename = t loop
      execute format('drop policy %I on sd.%I', p.policyname, t);
    end loop;
    execute format('alter table sd.%I enable row level security', t);
    if had_seeder then
      execute format('create policy seeder_all on sd.%I for all to ss_seeder using (true) with check (true)', t);
    end if;
  end loop;

  foreach t in array open_read loop
    execute format('create policy api_read on sd.%I for select to ss_api using (true)', t);
  end loop;
  foreach t in array system_open loop
    execute format('create policy api_system on sd.%I for all to ss_api using (true) with check (true)', t);
  end loop;
  foreach t in array scoped loop
    execute format('create policy api_business on sd.%I for all to ss_api using (business_id = (select sd.current_business())) '
                   'with check (business_id = (select sd.current_business()))', t);
  end loop;
end $$;

create policy api_jobs on sd.jobs for all to ss_api
  using (business_id is null or (select sd.current_business()) is null or business_id = (select sd.current_business()))
  with check (business_id is null or (select sd.current_business()) is null or business_id = (select sd.current_business()));

-- ───────────── 3. transcript retention ─────────────

create or replace function sd.tg_transcript_immutable() returns trigger
language plpgsql
set search_path = pg_catalog
as $$
declare
  owner_name text := (select r.rolname from pg_class c join pg_roles r on r.oid = c.relowner where c.oid = tg_relid);
begin
  -- (to_jsonb: the same function serves two tables, and PL/pgSQL resolves new.<column> even in an untaken AND branch)
  if tg_op = 'UPDATE' and current_user = owner_name then
    if tg_table_name = 'utterances' then
      if (to_jsonb(new) ->> 'text') ~ '^\[redacted after [0-9]{1,5} days\]$'
         and (to_jsonb(new) - 'text') = (to_jsonb(old) - 'text') then
        return new;
      end if;
    elsif tg_table_name = 'utterance_stt' then
      if (to_jsonb(new) - 'chunks') = (to_jsonb(old) - 'chunks')
         and not exists (select 1 from jsonb_array_elements(to_jsonb(new) -> 'chunks') e where e ? 'text') then
        return new;
      end if;
    end if;
  end if;
  raise exception '% is append-only: % is not permitted', tg_table_name, tg_op using errcode = 'insufficient_privilege';
end $$;

drop trigger sd_utterances_immutable on sd.utterances;
create trigger sd_utterances_immutable before update or delete on sd.utterances
  for each row execute function sd.tg_transcript_immutable();
drop trigger sd_utterance_stt_immutable on sd.utterance_stt;
create trigger sd_utterance_stt_immutable before update or delete on sd.utterance_stt
  for each row execute function sd.tg_transcript_immutable();

-- Redact one business's old transcripts. Callable by ss_api only for the business it is currently scoped to.
create or replace function sd.redact_transcripts(p_business text, p_days int) returns int
language plpgsql
security definer
set search_path = pg_catalog
as $$
declare
  n int;
  marker text;
begin
  if p_business is null or p_business is distinct from sd.current_business() then
    raise exception 'redact_transcripts: not scoped to this business' using errcode = 'insufficient_privilege';
  end if;
  if p_days is null or p_days < 1 or p_days > 36500 then
    raise exception 'redact_transcripts: days must be between 1 and 36500' using errcode = 'invalid_parameter_value';
  end if;
  marker := format('[redacted after %s days]', p_days);
  with old as (
    select u.id from sd.utterances u join sd.conversations c on c.business_id = u.business_id and c.id = u.conversation_id
     where u.business_id = p_business and c.status = 'ended' and c.ended_at < now() - make_interval(days => p_days)
       and u.created_at < now() - make_interval(days => p_days) and u.text !~ '^\[redacted after [0-9]{1,5} days\]$'
     limit 5000)
  update sd.utterances u set text = marker from old where u.id = old.id;
  get diagnostics n = row_count;
  update sd.utterance_stt s set chunks = coalesce((select jsonb_agg(e - 'text') from jsonb_array_elements(s.chunks) e), '[]'::jsonb)
   where s.business_id = p_business
     and exists (select 1 from jsonb_array_elements(s.chunks) e where e ? 'text')
     and exists (select 1 from sd.utterances u where u.id = s.utterance_id and u.text ~ '^\[redacted after [0-9]{1,5} days\]$');
  return n;
end $$;
revoke all on function sd.redact_transcripts(text, int) from public;
grant execute on function sd.redact_transcripts(text, int) to ss_api;
