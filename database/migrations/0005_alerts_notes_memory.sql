-- 0005: early-warning alerts, decision follow-up notes and user-contributed memory.
-- Additive only: three new append-only/guarded structures; no existing table is altered.

-- ───────────────────────── Early-warning alerts ─────────────────────────
-- One row per distinct signal (dedup_key). Detection refreshes the current snapshot;
-- every state change is also written to the append-only ss.alert_events history.
create table ss.alerts (
  id                   uuid primary key default gen_random_uuid(),
  dedup_key            text not null unique,
  domain               text not null check (domain in ('inventory','supplier','financial','fulfilment','demand',
                                                        'commitments','support','forecast')),
  severity             text not null check (severity in ('high','medium','low')),
  title                text not null,
  description          text not null,
  entity               jsonb not null default '{}',
  evidence             jsonb not null default '[]',
  impact               text,
  recommended_response text,
  confidence           text,
  -- 'observed' = a measured anomaly, 'forecast' = a ledger prediction. Never causal.
  basis                text not null check (basis in ('observed','forecast')),
  status               text not null default 'open' check (status in ('open','acknowledged','resolved')),
  first_detected_at    timestamptz not null default clock_timestamp(),
  last_detected_at     timestamptz not null default clock_timestamp(),
  data_as_of           date not null,
  occurrences          int not null default 1 check (occurrences >= 1),
  cooldown_until       timestamptz
);
create index on ss.alerts (status, severity);

create table ss.alert_events (
  id        bigint generated always as identity primary key,
  alert_id  uuid not null references ss.alerts(id),
  at        timestamptz not null default clock_timestamp(),
  actor     text not null,
  action    text not null check (action in ('detected','redetected','escalated','deescalated','acknowledged',
                                             'resolved','reopened','cleared','note')),
  note      text check (note is null or length(note) <= 2000),
  detail    jsonb not null default '{}'
);
create index on ss.alert_events (alert_id, id);
create trigger alert_events_immutable before update or delete on ss.alert_events
  for each row execute function ss.tg_reject_mutation();

-- Identity of an alert never changes once raised.
create or replace function ss.tg_alert_guard() returns trigger
language plpgsql set search_path = ss, pg_temp as $$
begin
  if (new.id, new.dedup_key, new.domain, new.basis, new.first_detected_at)
     is distinct from (old.id, old.dedup_key, old.domain, old.basis, old.first_detected_at) then
    raise exception 'alert identity is immutable';
  end if;
  return new;
end $$;
create trigger alerts_guard before update on ss.alerts for each row execute function ss.tg_alert_guard();
create trigger alerts_no_delete before delete on ss.alerts for each row execute function ss.tg_reject_mutation();

-- ───────────────────────── Decision follow-up (append-only) ─────────────────────────
create table ss.decision_review_notes (
  id            bigint generated always as identity primary key,
  review_id     uuid not null references ss.decision_reviews(id),
  at            timestamptz not null default clock_timestamp(),
  author_id     uuid not null references ss.app_users(id),
  kind          text not null check (kind in ('outcome','lesson','follow_up','note')),
  body          text not null check (length(body) between 1 and 4000),
  follow_up_on  date,
  check (kind <> 'follow_up' or follow_up_on is not null)
);
create index on ss.decision_review_notes (review_id, id);
create index on ss.decision_review_notes (author_id);
create trigger decision_review_notes_immutable before update or delete on ss.decision_review_notes
  for each row execute function ss.tg_reject_mutation();

-- ───────────────────────── User-contributed memory (append-only) ─────────────────────────
-- Corrections never edit a note: a new note `supersedes` it (or retracts it). A note can be
-- superseded at most once, so every history is a single chain.
create table ss.memory_notes (
  id                uuid primary key default gen_random_uuid(),
  created_at        timestamptz not null default clock_timestamp(),
  author_id         uuid not null references ss.app_users(id),
  category          text not null check (category in ('fact','decision','preference','commitment','responsibility',
                                                       'event','lesson','policy','relationship','pattern','question')),
  -- stated: someone said it · observed: backed by cited records · inferred: derived by reasoning · unverified
  epistemic_status  text not null check (epistemic_status in ('stated','observed','inferred','unverified')),
  confidence        numeric not null default 0.5 check (confidence >= 0 and confidence <= 1),
  title             text not null check (length(title) between 3 and 200),
  body              text not null check (length(body) between 1 and 4000),
  department        text,
  entities          jsonb not null default '[]',
  evidence          jsonb not null default '[]',
  source            text not null check (source in ('user','conversation','decision_review','alert')),
  source_id         text,
  valid_from        date,
  valid_until       date,
  min_role          text not null default 'viewer' check (min_role in ('viewer','analyst','manager','executive')),
  supersedes        uuid unique references ss.memory_notes(id),
  retracted         boolean not null default false,
  content_hash      text not null,
  search            tsvector generated always as (
                      to_tsvector('english', coalesce(title,'') || ' ' || coalesce(body,''))
                    ) stored,
  check (epistemic_status <> 'observed' or jsonb_array_length(evidence) > 0),
  check (valid_until is null or valid_from is null or valid_until >= valid_from),
  check (not retracted or supersedes is not null)
);
create index on ss.memory_notes using gin (search);
create index on ss.memory_notes (content_hash);
create index on ss.memory_notes (author_id);
create trigger memory_notes_immutable before update or delete on ss.memory_notes
  for each row execute function ss.tg_reject_mutation();

-- ───────────────────────── Grants and RLS ─────────────────────────
revoke all on ss.alerts, ss.alert_events, ss.decision_review_notes, ss.memory_notes from public, anon, authenticated;
grant select on ss.alerts, ss.alert_events, ss.decision_review_notes, ss.memory_notes to ss_api, ss_seeder;
grant insert on ss.alerts, ss.alert_events, ss.decision_review_notes, ss.memory_notes to ss_api;
grant update (severity, title, description, entity, evidence, impact, recommended_response, confidence, status,
              last_detected_at, data_as_of, occurrences, cooldown_until)
  on ss.alerts to ss_api;
revoke update, delete, truncate on ss.alert_events, ss.decision_review_notes, ss.memory_notes
  from ss_api, ss_seeder, anon, authenticated, public;
revoke delete, truncate on ss.alerts from ss_api, ss_seeder, anon, authenticated, public;
grant usage on all sequences in schema ss to ss_api;

do $$
declare t text;
begin
  foreach t in array array['alerts','alert_events','decision_review_notes','memory_notes'] loop
    execute format('alter table ss.%I enable row level security', t);
    execute format('create policy app_read on ss.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy app_insert on ss.%I for insert to ss_api with check (true)', t);
  end loop;
end $$;
create policy api_update_alerts on ss.alerts for update to ss_api using (true) with check (true);
