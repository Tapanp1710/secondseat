-- 0019 (ChatGPT review O3r). Additive.
-- 1. 'EVIDENCE' insight kind: history kept for explanation and preparation (e.g. a statement consistent with an earlier
--    meeting) that is never shown as a routine notification.
-- 2. Append-only reassignment history and a separate acknowledgement by the new owner. Acknowledging means "I have seen
--    this"; it does not mean agreeing to the deadline or scope. The original owner stays in the record.

alter table ss.meeting_insights drop constraint meeting_insights_kind_check;
alter table ss.meeting_insights add constraint meeting_insights_kind_check
  check (kind in ('ANSWER','CORRECTION','WARNING','INSIGHT','SUGGESTED_RESPONSE','CLARIFY','INJECTION_IGNORED','EVIDENCE'));

create table ss.commitment_reassignments (
  id                 bigint generated always as identity primary key,
  commitment_id      int not null references ss.commitments(id),
  from_owner_id      int not null references ss.employees(id),
  to_owner_id        int not null references ss.employees(id),
  actor_user_id      uuid not null references ss.app_users(id),
  actor_employee_id  int not null references ss.employees(id),
  action_request_id  bigint not null references ss.action_requests(id),
  reason             text not null check (length(reason) between 1 and 500),
  project_id         int references ss.projects(id),
  created_at         timestamptz not null default clock_timestamp(),
  check (from_owner_id <> to_owner_id)
);
create index on ss.commitment_reassignments (commitment_id);
create index on ss.commitment_reassignments (to_owner_id);
create index on ss.commitment_reassignments (from_owner_id);
create trigger commitment_reassignments_immutable before update or delete on ss.commitment_reassignments
  for each row execute function ss.tg_reject_mutation();

create table ss.commitment_reassignment_acks (
  reassignment_id    bigint primary key references ss.commitment_reassignments(id),
  employee_id        int not null references ss.employees(id),
  acknowledged_at    timestamptz not null default clock_timestamp()
);
create trigger commitment_reassignment_acks_immutable before update or delete on ss.commitment_reassignment_acks
  for each row execute function ss.tg_reject_mutation();

revoke all on ss.commitment_reassignments, ss.commitment_reassignment_acks from public, anon, authenticated;
grant select, insert on ss.commitment_reassignments, ss.commitment_reassignment_acks to ss_api;
grant select on ss.commitment_reassignments, ss.commitment_reassignment_acks to ss_seeder;
alter table ss.commitment_reassignments enable row level security;
alter table ss.commitment_reassignment_acks enable row level security;
create policy app_read on ss.commitment_reassignments for select to ss_api, ss_seeder using (true);
create policy api_insert on ss.commitment_reassignments for insert to ss_api with check (true);
create policy app_read on ss.commitment_reassignment_acks for select to ss_api, ss_seeder using (true);
create policy api_insert on ss.commitment_reassignment_acks for insert to ss_api with check (true);
