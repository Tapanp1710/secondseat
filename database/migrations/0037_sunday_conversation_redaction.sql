-- 0037: per-conversation redaction when a customer or meeting participant withdraws consent
-- (POST /api/sunday/b/{biz}/conversations/{cid}/redact, owner only; docs/sunday/FINAL_SECURITY_REVIEW.md §7a).
--
-- What it removes: the words captured in ONE conversation, wherever Sunday stored or copied them (utterance text and STT
-- chunk text; decision evidence quotes, uncertainty lines and event details that quote speech; meeting outputs; memories
-- whose only source is the conversation; notification / operation labels that quote it).
-- What it never touches: amounts, quantities, products, orders, order items, stock movements, revenue and every other
-- column. Business records stay exactly as they were.
--
-- 1. sd.conversations.redacted_at: set once, by sd.redact_conversation_transcript() only (ss_api has no UPDATE on it).
-- 2. sd.conversation_redactions: the append-only audit row (who, when, reason, counts; never the removed text), one per
--    conversation (the second request returns the first result), its idempotency key unique per business.
-- 3. The marker "[removed at the owner's request: consent withdrawn]".
--    * sd.tg_transcript_immutable (0029) now admits exactly two utterance updates from the table owner: the retention
--      marker (unchanged) and this marker; the STT chunk rule is unchanged (only dropping chunk text).
--    * sd.is_redaction(old, new): true when `new` has the same shape as `old` (same keys, same array lengths, equal
--      numbers / booleans / nulls) and every string either is unchanged or became a redaction marker, and at least one
--      changed. Text and text[] values are compared as jsonb.
--    * The append-only event tables (decision_events, memory_events, action_events) keep rejecting every DELETE and
--      every UPDATE, except an UPDATE from the table owner that changes only `detail`, and only by sd.is_redaction.
-- 4. sd.redact_conversation_transcript(business, conversation) and sd.redact_value(business, conversation, table, id,
--    column, value) are SECURITY DEFINER (owned by the migration owner) and granted to ss_api. Both refuse unless the
--    caller is scoped to that business (sd.current_business()) and the conversation is ended (the first) / already
--    redacted (the second); redact_value accepts only a whitelisted (table, column) and only a value that
--    sd.is_redaction() accepts. ss_api still has no UPDATE on utterances, meeting output text, memory content or
--    notification text; it can only mask strings with the marker. The owner-role check (only the business owner may
--    redact) is done by the API (core.require_owner) before either function is called.

-- ───────────── 1. state on the conversation ─────────────

alter table sd.conversations add column if not exists redacted_at timestamptz;

-- ───────────── 2. audit ─────────────

create table sd.conversation_redactions (
  id               bigint generated always as identity primary key,
  business_id      text not null references sd.businesses(id),
  conversation_id  uuid not null,
  actor            uuid not null references ss.app_users(id),
  reason           text not null check (length(reason) between 1 and 300),
  idempotency_key  text not null check (length(idempotency_key) between 8 and 120),
  counts           jsonb not null default '{}'::jsonb,
  at               timestamptz not null default now(),
  unique (business_id, conversation_id),
  unique (business_id, idempotency_key),
  foreign key (business_id, conversation_id) references sd.conversations(business_id, id)
);
create trigger sd_conversation_redactions_immutable before update or delete on sd.conversation_redactions
  for each row execute function ss.tg_reject_mutation();
revoke all on sd.conversation_redactions from public, anon, authenticated;
grant select, insert on sd.conversation_redactions to ss_api;
alter table sd.conversation_redactions enable row level security;
create policy api_business on sd.conversation_redactions for all to ss_api
  using (business_id = (select sd.current_business())) with check (business_id = (select sd.current_business()));

-- ───────────── 3. the marker and the shape check ─────────────

create or replace function sd.redaction_marker() returns text
language sql immutable
set search_path = pg_catalog
as $$ select '[removed at the owner''s request: consent withdrawn]'::text $$;

create or replace function sd.is_marker(s text) returns boolean
language sql immutable
set search_path = pg_catalog
as $$ select s = '[removed at the owner''s request: consent withdrawn]' or s ~ '^\[redacted after [0-9]{1,5} days\]$' $$;

create or replace function sd.is_redaction_shape(o jsonb, n jsonb) returns boolean
language plpgsql immutable
set search_path = pg_catalog
as $$
declare
  k text;
  i int;
begin
  if o is null or n is null then
    return o is null and n is null;
  end if;
  if jsonb_typeof(o) = 'string' then
    return jsonb_typeof(n) = 'string' and (o = n or sd.is_marker(n #>> '{}'));
  end if;
  if jsonb_typeof(o) <> jsonb_typeof(n) then
    return false;
  end if;
  if jsonb_typeof(o) = 'object' then
    if (select array_agg(x order by x) from jsonb_object_keys(o) x) is distinct from
       (select array_agg(x order by x) from jsonb_object_keys(n) x) then
      return false;
    end if;
    for k in select jsonb_object_keys(o) loop
      if not sd.is_redaction_shape(o -> k, n -> k) then
        return false;
      end if;
    end loop;
    return true;
  end if;
  if jsonb_typeof(o) = 'array' then
    if jsonb_array_length(o) <> jsonb_array_length(n) then
      return false;
    end if;
    for i in 0 .. jsonb_array_length(o) - 1 loop
      if not sd.is_redaction_shape(o -> i, n -> i) then
        return false;
      end if;
    end loop;
    return true;
  end if;
  return o = n;  -- numbers, booleans, null
end $$;

create or replace function sd.is_redaction(o jsonb, n jsonb) returns boolean
language sql immutable
set search_path = pg_catalog
as $$ select o is distinct from n and sd.is_redaction_shape(o, n) $$;

revoke all on function sd.redaction_marker(), sd.is_marker(text), sd.is_redaction_shape(jsonb, jsonb), sd.is_redaction(jsonb, jsonb)
  from public;
grant execute on function sd.redaction_marker(), sd.is_marker(text), sd.is_redaction(jsonb, jsonb) to ss_api;

-- utterances: the retention marker (0029) or the consent marker; STT chunks: unchanged rule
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
      if ((to_jsonb(new) ->> 'text') ~ '^\[redacted after [0-9]{1,5} days\]$'
          or (to_jsonb(new) ->> 'text') = '[removed at the owner''s request: consent withdrawn]')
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

-- event tables: append-only, except masking strings of `detail` from the table owner
create or replace function sd.tg_event_immutable() returns trigger
language plpgsql
set search_path = pg_catalog
as $$
declare
  owner_name text := (select r.rolname from pg_class c join pg_roles r on r.oid = c.relowner where c.oid = tg_relid);
begin
  if tg_op = 'UPDATE' and current_user = owner_name
     and (to_jsonb(new) - 'detail') = (to_jsonb(old) - 'detail')
     and sd.is_redaction(to_jsonb(old) -> 'detail', to_jsonb(new) -> 'detail') then
    return new;
  end if;
  raise exception '% is append-only: % is not permitted', tg_table_name, tg_op using errcode = 'insufficient_privilege';
end $$;

drop trigger sd_decision_events_immutable on sd.decision_events;
create trigger sd_decision_events_immutable before update or delete on sd.decision_events
  for each row execute function sd.tg_event_immutable();
drop trigger sd_memory_events_immutable on sd.memory_events;
create trigger sd_memory_events_immutable before update or delete on sd.memory_events
  for each row execute function sd.tg_event_immutable();
drop trigger sd_action_events_immutable on sd.action_events;
create trigger sd_action_events_immutable before update or delete on sd.action_events
  for each row execute function sd.tg_event_immutable();

-- ───────────── 4. the two entry points ─────────────

-- Replace the text of every utterance of one ENDED conversation with the consent marker, drop the text of its STT chunks,
-- and mark the conversation redacted. Idempotent. Returns {"utterances": n, "stt": n, "redacted_at": ts}.
create or replace function sd.redact_conversation_transcript(p_business text, p_conversation uuid) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog
as $$
declare
  n_utt int;
  n_stt int;
  st text;
  at timestamptz;
begin
  if p_business is null or p_business is distinct from sd.current_business() then
    raise exception 'redact_conversation_transcript: not scoped to this business' using errcode = 'insufficient_privilege';
  end if;
  select status into st from sd.conversations where business_id = p_business and id = p_conversation for update;
  if st is null then
    raise exception 'redact_conversation_transcript: no such conversation' using errcode = 'no_data_found';
  end if;
  if st <> 'ended' then
    raise exception 'redact_conversation_transcript: end the conversation first' using errcode = 'object_not_in_prerequisite_state';
  end if;
  update sd.conversations set redacted_at = coalesce(redacted_at, now())
   where business_id = p_business and id = p_conversation returning redacted_at into at;
  update sd.utterances set text = sd.redaction_marker()
   where business_id = p_business and conversation_id = p_conversation and text <> sd.redaction_marker();
  get diagnostics n_utt = row_count;
  update sd.utterance_stt s set chunks = coalesce((select jsonb_agg(e - 'text') from jsonb_array_elements(s.chunks) e), '[]'::jsonb)
   where s.business_id = p_business
     and exists (select 1 from jsonb_array_elements(s.chunks) e where e ? 'text')
     and exists (select 1 from sd.utterances u where u.business_id = s.business_id and u.id = s.utterance_id
                                                  and u.conversation_id = p_conversation);
  get diagnostics n_stt = row_count;
  return jsonb_build_object('utterances', n_utt, 'stt', n_stt, 'redacted_at', at);
end $$;
revoke all on function sd.redact_conversation_transcript(text, uuid) from public;
grant execute on function sd.redact_conversation_transcript(text, uuid) to ss_api;

-- Mask strings of one whitelisted column of one row with the marker (the caller computes which strings quote the
-- redacted conversation). Only while that conversation is redacted, only in the caller's business, only a value
-- sd.is_redaction() accepts. Returns true when the row changed, false when the value was already the same.
create or replace function sd.redact_value(p_business text, p_conversation uuid, p_table text, p_id bigint, p_column text,
                                           p_value jsonb) returns boolean
language plpgsql
security definer
set search_path = pg_catalog
as $$
declare
  kind text;
  old jsonb;
begin
  if p_business is null or p_business is distinct from sd.current_business() then
    raise exception 'redact_value: not scoped to this business' using errcode = 'insufficient_privilege';
  end if;
  if not exists (select 1 from sd.conversations where business_id = p_business and id = p_conversation and redacted_at is not null) then
    raise exception 'redact_value: the conversation is not redacted' using errcode = 'insufficient_privilege';
  end if;
  kind := case p_table || '.' || p_column
    when 'decisions.evidence' then 'jsonb' when 'decisions.uncertainty' then 'text[]' when 'decisions.note' then 'text'
    when 'decision_events.detail' then 'jsonb'
    when 'counter_transactions.uncertainty' then 'text[]'
    when 'meeting_outputs.text' then 'text' when 'meeting_outputs.owner_evidence' then 'text'
    when 'memories.content' then 'text' when 'memories.subject' then 'text' when 'memories.source_label' then 'text'
    when 'memory_events.detail' then 'jsonb'
    when 'notifications.title' then 'text' when 'notifications.body' then 'text' when 'notifications.evidence' then 'jsonb'
    when 'actions.title' then 'text' when 'actions.rationale' then 'text' when 'actions.evidence' then 'jsonb'
    when 'actions.payload' then 'jsonb' when 'actions.result' then 'jsonb' when 'actions.error' then 'text'
    when 'action_events.detail' then 'jsonb'
    else null end;
  if kind is null then
    raise exception 'redact_value: % is not redactable', p_table || '.' || p_column using errcode = 'insufficient_privilege';
  end if;
  execute format('select to_jsonb(%I) from sd.%I where business_id = $1 and id = $2 for update', p_column, p_table)
     into old using p_business, p_id;
  if old is not distinct from p_value then
    return false;
  end if;
  if not sd.is_redaction(old, p_value) then
    raise exception 'redact_value: only quoted text can be replaced by the marker' using errcode = 'insufficient_privilege';
  end if;
  if kind = 'text' then
    execute format('update sd.%I set %I = $3 #>> ''{}'' where business_id = $1 and id = $2', p_table, p_column)
      using p_business, p_id, p_value;
  elsif kind = 'text[]' then
    execute format('update sd.%I set %I = array(select jsonb_array_elements_text($3)) where business_id = $1 and id = $2',
                   p_table, p_column) using p_business, p_id, p_value;
  else
    execute format('update sd.%I set %I = $3 where business_id = $1 and id = $2', p_table, p_column) using p_business, p_id, p_value;
  end if;
  return true;
end $$;
revoke all on function sd.redact_value(text, uuid, text, bigint, text, jsonb) from public;
grant execute on function sd.redact_value(text, uuid, text, bigint, text, jsonb) to ss_api;

-- Retention (0029) leaves an utterance already removed at the owner's request as it is (its marker says why it is gone).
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
       and u.text <> sd.redaction_marker()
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
