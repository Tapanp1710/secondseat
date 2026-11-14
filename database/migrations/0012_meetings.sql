-- 0012: meeting companion — sessions, participants, utterances, insights and human-confirmed captures.
-- Additive; depends on 0010 (employees, clients, projects). Utterances and insights are append-only. A capture becomes an
-- organisational record (commitment / client request / journal entry) only when an authorised person confirms it.

create table ss.meeting_sessions (
  id                 uuid primary key default gen_random_uuid(),
  title              text not null check (length(title) between 1 and 200),
  mode               text not null check (mode in ('internal','client','confidential','off')),
  organiser_user_id  uuid not null references ss.app_users(id),
  organiser_employee_id int references ss.employees(id),
  project_id         int references ss.projects(id),
  client_id          int references ss.clients(id),
  source             text not null check (source in ('transcript','browser_companion','meet_transcript_import')),
  consent_confirmed  boolean not null,
  consent_note       text,
  status             text not null default 'active' check (status in ('active','ended')),
  started_at         timestamptz not null default clock_timestamp(),
  ended_at           timestamptz,
  check (mode = 'off' or consent_confirmed),
  check (mode <> 'client' or client_id is not null)
);
create index on ss.meeting_sessions (organiser_user_id);
create index on ss.meeting_sessions (organiser_employee_id);
create index on ss.meeting_sessions (project_id);
create index on ss.meeting_sessions (client_id);

create table ss.meeting_participants (
  id               int generated always as identity primary key,
  session_id       uuid not null references ss.meeting_sessions(id),
  display_name     text not null,
  employee_id      int references ss.employees(id),
  external         boolean not null default false,
  identity_status  text not null check (identity_status in ('verified','claimed','unverified')),
  -- verified = matched to a signed-in user or a directory record by the organiser; claimed = a name only.
  check (not (external and employee_id is not null)),
  check (identity_status <> 'verified' or employee_id is not null or external)
);
create index on ss.meeting_participants (session_id);
create index on ss.meeting_participants (employee_id);

create table ss.meeting_utterances (
  id                      bigint generated always as identity primary key,
  session_id              uuid not null references ss.meeting_sessions(id),
  participant_id          int references ss.meeting_participants(id),
  speaker_label           text not null,
  text                    text not null check (length(text) between 1 and 4000),
  spoken_at               timestamptz not null default clock_timestamp(),
  attribution_confidence  numeric(3,2) not null check (attribution_confidence between 0 and 1),
  source_ref              text,
  idempotency_key         text not null unique
);
create index on ss.meeting_utterances (session_id, id);
create index on ss.meeting_utterances (participant_id);
create trigger meeting_utterances_immutable before update or delete on ss.meeting_utterances
  for each row execute function ss.tg_reject_mutation();

create table ss.meeting_insights (
  id                     bigint generated always as identity primary key,
  session_id             uuid not null references ss.meeting_sessions(id),
  utterance_id           bigint references ss.meeting_utterances(id),
  kind                   text not null check (kind in ('ANSWER','CORRECTION','WARNING','INSIGHT','SUGGESTED_RESPONSE','CLARIFY','INJECTION_IGNORED')),
  audience               text not null check (audience in ('meeting','private')),
  recipient_user_id      uuid references ss.app_users(id),
  title                  text not null,
  detail                 text not null,
  evidence               jsonb not null default '[]',
  confidence             numeric(3,2) not null check (confidence between 0 and 1),
  basis                  text not null check (basis in ('verified','inferred')),
  suggested_action       text,
  policy_rule            text not null,
  created_at             timestamptz not null default clock_timestamp(),
  check (audience = 'meeting' or recipient_user_id is not null)
);
create index on ss.meeting_insights (session_id, id);
create index on ss.meeting_insights (utterance_id);
create index on ss.meeting_insights (recipient_user_id);
create trigger meeting_insights_immutable before update or delete on ss.meeting_insights
  for each row execute function ss.tg_reject_mutation();

create table ss.meeting_captures (
  id               bigint generated always as identity primary key,
  session_id       uuid not null references ss.meeting_sessions(id),
  utterance_id     bigint not null references ss.meeting_utterances(id),
  kind             text not null check (kind in ('commitment','decision','client_request')),
  text             text not null,
  owner_employee_id int references ss.employees(id),
  due_on           date,
  status           text not null default 'proposed' check (status in ('proposed','confirmed','discarded')),
  decided_by       uuid references ss.app_users(id),
  decided_at       timestamptz,
  linked_table     text,
  linked_id        text,
  check ((status = 'proposed') = (decided_by is null))
);
create index on ss.meeting_captures (session_id);
create index on ss.meeting_captures (utterance_id);
create index on ss.meeting_captures (owner_employee_id);
create index on ss.meeting_captures (decided_by);

-- ───────────────────────── grants and RLS ─────────────────────────
revoke all on ss.meeting_sessions, ss.meeting_participants, ss.meeting_utterances, ss.meeting_insights, ss.meeting_captures
  from public, anon, authenticated;
grant select, insert on ss.meeting_sessions, ss.meeting_participants, ss.meeting_utterances, ss.meeting_insights, ss.meeting_captures
  to ss_api;
grant select on ss.meeting_sessions, ss.meeting_participants, ss.meeting_utterances, ss.meeting_insights, ss.meeting_captures
  to ss_seeder;
grant update (status, ended_at) on ss.meeting_sessions to ss_api;
grant update (status, decided_by, decided_at, linked_table, linked_id) on ss.meeting_captures to ss_api;
-- A confirmed client request from a meeting is recorded (unapproved) on the project; a confirmed commitment is recorded.
grant insert on ss.client_requests, ss.commitments to ss_api;

do $$
declare t text;
begin
  foreach t in array array['meeting_sessions','meeting_participants','meeting_utterances','meeting_insights','meeting_captures'] loop
    execute format('alter table ss.%I enable row level security', t);
    execute format('create policy app_read on ss.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy api_insert on ss.%I for insert to ss_api with check (true)', t);
  end loop;
end $$;
create policy api_update_session on ss.meeting_sessions for update to ss_api using (true) with check (true);
create policy api_update_capture on ss.meeting_captures for update to ss_api using (true) with check (true);
create policy api_insert_client_request on ss.client_requests for insert to ss_api with check (approval_status = 'unapproved');
create policy api_insert_commitment on ss.commitments for insert to ss_api with check (true);
