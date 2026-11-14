-- 0011: authorised actions (first action: approve or reject a client request into project scope).
-- Additive. Depends on 0010 only. Every attempt — executed or denied — is an append-only row; confidence may be recorded
-- for analysis but is never an input to authorisation (permissions.py).

create table ss.action_requests (
  id                 bigint generated always as identity primary key,
  action             text not null check (action in ('approve_client_request','reject_client_request')),
  actor_user_id      uuid not null references ss.app_users(id),
  actor_employee_id  int references ss.employees(id),
  resource_table     text not null,
  resource_id        text not null,
  outcome            text not null check (outcome in ('executed','denied','conflict')),
  reason             text not null,
  evidence           jsonb not null default '[]',
  confidence         numeric(4,3) check (confidence is null or (confidence >= 0 and confidence <= 1)),
  created_at         timestamptz not null default clock_timestamp()
);
create index on ss.action_requests (actor_user_id);
create index on ss.action_requests (actor_employee_id);
create index on ss.action_requests (resource_table, resource_id);
create trigger action_requests_immutable before update or delete on ss.action_requests
  for each row execute function ss.tg_reject_mutation();

-- A client request's approval can only move from 'unapproved' to 'approved' or 'rejected' (never back, never re-decided).
create or replace function ss.tg_client_request_decision_once() returns trigger language plpgsql set search_path = ss, pg_temp as $$
begin
  if old.approval_status <> 'unapproved' and (new.approval_status, new.approved_by, new.approved_at)
       is distinct from (old.approval_status, old.approved_by, old.approved_at) then
    raise exception 'client request % has already been decided (%)', old.id, old.approval_status;
  end if;
  if new.id <> old.id or new.client_id <> old.client_id or new.project_id <> old.project_id or new.description <> old.description
     or new.requested_at <> old.requested_at or new.source_ref <> old.source_ref then
    raise exception 'client request identity and content are immutable';
  end if;
  return new;
end $$;
create trigger client_requests_decision_once before update on ss.client_requests
  for each row execute function ss.tg_client_request_decision_once();

-- Grants: the API may record actions, decide a request (these columns only) and append a scope item.
revoke all on ss.action_requests from public, anon, authenticated;
grant select, insert on ss.action_requests to ss_api;
grant select on ss.action_requests to ss_seeder;
grant update (status, approval_status, approved_by, approved_at) on ss.client_requests to ss_api;
grant insert on ss.project_scope_items to ss_api;
alter table ss.action_requests enable row level security;
create policy app_read on ss.action_requests for select to ss_api, ss_seeder using (true);
create policy api_insert on ss.action_requests for insert to ss_api with check (true);
create policy api_decide_request on ss.client_requests for update to ss_api using (true) with check (true);
create policy api_insert_scope on ss.project_scope_items for insert to ss_api with check (true);
