-- 0010: people, work, clients, scope, work journal and disclosure approvals (organisational-colleague foundation).
-- Additive and backward compatible. Independent of PR #6's 0008/0009: it touches only the tables it creates plus
-- nullable/defaulted columns on ss.employees / ss.app_users, and never loops over every table in the schema, so it is
-- correct in either order. "Organisation" = this database (database-per-organisation); cross-organisation references
-- are physically impossible because rows of another organisation do not exist here.

-- ───────────────────────── People ─────────────────────────
alter table ss.employees
  add column if not exists manager_id int references ss.employees(id),
  add column if not exists active     boolean not null default true;
alter table ss.employees drop constraint if exists employees_not_own_manager;
alter table ss.employees add constraint employees_not_own_manager check (manager_id is null or manager_id <> id);
create index if not exists employees_manager_id_idx on ss.employees (manager_id);

-- Reporting lines must be acyclic.
create or replace function ss.tg_reporting_acyclic() returns trigger language plpgsql set search_path = ss, pg_temp as $$
declare cur int := new.manager_id; hops int := 0;
begin
  while cur is not null loop
    if cur = new.id then raise exception 'circular reporting relationship for employee %', new.id; end if;
    hops := hops + 1;
    if hops > 64 then raise exception 'reporting chain too deep for employee %', new.id; end if;
    select manager_id into cur from ss.employees where id = cur;
  end loop;
  return new;
end $$;
drop trigger if exists employees_reporting_acyclic on ss.employees;
create trigger employees_reporting_acyclic before insert or update of manager_id on ss.employees
  for each row execute function ss.tg_reporting_acyclic();

-- Identity mapping: nullable (existing accounts stay valid), but one account per employee and active flag.
alter table ss.app_users add column if not exists active boolean not null default true;
create unique index if not exists app_users_employee_id_unique on ss.app_users (employee_id) where employee_id is not null;

create table ss.teams (
  id          int primary key,
  name        text not null unique,
  department  text not null,
  lead_id     int references ss.employees(id)
);
create table ss.team_members (
  team_id      int not null references ss.teams(id),
  employee_id  int not null references ss.employees(id),
  role         text not null default 'member' check (role in ('lead','member')),
  primary key (team_id, employee_id)
);
create index on ss.team_members (employee_id);

-- ───────────────────────── Work ─────────────────────────
create table ss.projects (
  id           int primary key,
  code         text not null unique,
  name         text not null,
  description  text not null,
  status       text not null check (status in ('planned','active','on_hold','done','cancelled')),
  owner_id     int not null references ss.employees(id),
  team_id      int references ss.teams(id),
  starts_on    date not null,
  due_on       date,
  check (due_on is null or due_on >= starts_on)
);
create index on ss.projects (owner_id);
create index on ss.projects (team_id);

create table ss.project_members (
  project_id   int not null references ss.projects(id),
  employee_id  int not null references ss.employees(id),
  role         text not null default 'contributor' check (role in ('owner','contributor','reviewer')),
  since        date not null,
  primary key (project_id, employee_id)
);
create index on ss.project_members (employee_id);

create table ss.tasks (
  id            int primary key,
  project_id    int not null references ss.projects(id),
  title         text not null,
  description   text not null default '',
  assignee_id   int references ss.employees(id),
  status        text not null check (status in ('todo','in_progress','blocked','done','cancelled')),
  priority      text not null default 'normal' check (priority in ('low','normal','high','urgent')),
  created_at    timestamptz not null,
  due_on        date,
  completed_at  timestamptz,
  check ((status = 'done') = (completed_at is not null))
);
create index on ss.tasks (project_id);
create index on ss.tasks (assignee_id);

-- An assignee must be a member of the task's project.
create or replace function ss.tg_task_assignee_member() returns trigger language plpgsql set search_path = ss, pg_temp as $$
begin
  if new.assignee_id is not null and not exists (
       select 1 from ss.project_members where project_id = new.project_id and employee_id = new.assignee_id) then
    raise exception 'assignee % is not a member of project %', new.assignee_id, new.project_id;
  end if;
  return new;
end $$;
create trigger tasks_assignee_member before insert or update of assignee_id, project_id on ss.tasks
  for each row execute function ss.tg_task_assignee_member();

create table ss.task_dependencies (
  task_id            int not null references ss.tasks(id),
  depends_on_task_id int not null references ss.tasks(id),
  kind               text not null default 'blocks' check (kind in ('blocks','relates')),
  primary key (task_id, depends_on_task_id),
  check (task_id <> depends_on_task_id)
);
create index on ss.task_dependencies (depends_on_task_id);

-- Dependency graph must be acyclic.
create or replace function ss.tg_dependency_acyclic() returns trigger language plpgsql set search_path = ss, pg_temp as $$
begin
  if exists (
    with recursive up(t) as (
      select new.depends_on_task_id
      union
      select d.depends_on_task_id from ss.task_dependencies d join up on d.task_id = up.t)
    select 1 from up where t = new.task_id) then
    raise exception 'dependency % -> % would create a cycle', new.task_id, new.depends_on_task_id;
  end if;
  return new;
end $$;
create trigger task_dependencies_acyclic before insert or update on ss.task_dependencies
  for each row execute function ss.tg_dependency_acyclic();

-- ───────────────────────── Clients and approved scope ─────────────────────────
create table ss.clients (
  id      int primary key,
  name    text not null unique,
  status  text not null check (status in ('prospect','active','paused','former'))
);
create table ss.client_projects (
  client_id   int not null references ss.clients(id),
  project_id  int not null references ss.projects(id),
  primary key (client_id, project_id)
);
create index on ss.client_projects (project_id);

-- What a client asked for. Never approved scope by itself (see project_scope_items).
create table ss.client_requests (
  id               int primary key,
  client_id        int not null references ss.clients(id),
  project_id       int not null references ss.projects(id),
  description      text not null,
  requested_at     timestamptz not null,
  source_type      text not null check (source_type in ('meeting','email','ticket','call','document')),
  source_ref       text not null,
  status           text not null check (status in ('open','in_review','accepted','rejected','done')),
  approval_status  text not null default 'unapproved' check (approval_status in ('unapproved','approved','rejected')),
  approved_by      int references ss.employees(id),
  approved_at      timestamptz,
  owner_id         int references ss.employees(id),
  check ((approval_status = 'approved') = (approved_by is not null and approved_at is not null))
);
create index on ss.client_requests (client_id);
create index on ss.client_requests (project_id);
create index on ss.client_requests (owner_id);
create index on ss.client_requests (approved_by);

-- Approved scope: append-only; a change is a new row that supersedes the previous one.
create table ss.project_scope_items (
  id           int primary key,
  project_id   int not null references ss.projects(id),
  description  text not null,
  approved_by  int not null references ss.employees(id),
  approved_at  timestamptz not null,
  source_ref   text not null,
  request_id   int references ss.client_requests(id),
  supersedes   int unique references ss.project_scope_items(id)
);
create index on ss.project_scope_items (project_id);
create index on ss.project_scope_items (approved_by);
create index on ss.project_scope_items (request_id);
create trigger project_scope_items_immutable before update or delete on ss.project_scope_items
  for each row execute function ss.tg_reject_mutation();

-- ───────────────────────── Work journal (append-only) ─────────────────────────
create table ss.work_journal (
  id                bigint generated always as identity primary key,
  employee_id       int not null references ss.employees(id),
  event_type        text not null check (event_type in ('task_completed','task_started','task_blocked','task_assigned',
                                                        'commitment_made','commitment_done','commitment_missed',
                                                        'meeting_attended','decision_participated','note','project_event')),
  occurred_at       timestamptz not null,
  recorded_at       timestamptz not null default clock_timestamp(),
  summary           text not null check (length(summary) between 1 and 2000),
  source_type       text not null check (source_type in ('task','commitment','meeting','decision','note','project')),
  source_id         text not null,
  evidence          jsonb not null default '[]',
  epistemic_status  text not null check (epistemic_status in ('stated','observed','inferred','unverified')),
  privacy           text not null check (privacy in ('private','team','project','organisation')),
  project_id        int references ss.projects(id),
  client_id         int references ss.clients(id),
  idempotency_key   text not null unique,
  supersedes        bigint unique references ss.work_journal(id),
  -- An observed entry must cite at least one record.
  check (epistemic_status <> 'observed' or jsonb_array_length(evidence) > 0)
);
create index on ss.work_journal (employee_id, occurred_at desc);
create index on ss.work_journal (project_id);
create index on ss.work_journal (client_id);
create trigger work_journal_immutable before update or delete on ss.work_journal
  for each row execute function ss.tg_reject_mutation();

-- ───────────────────────── Disclosure approvals (client-safe publication) ─────────────────────────
-- An internal fact may be shown to a specific client only with an explicit, recorded approval for that client.
create table ss.disclosure_approvals (
  id            int generated always as identity primary key,
  source_table  text not null check (source_table in ('project_scope_items','client_requests','tasks','projects')),
  source_id     text not null,
  client_id     int not null references ss.clients(id),
  approved_by   int not null references ss.employees(id),
  approved_at   timestamptz not null,
  note          text,
  unique (source_table, source_id, client_id)
);
create index on ss.disclosure_approvals (client_id);
create index on ss.disclosure_approvals (approved_by);

-- ───────────────────────── Grants and RLS (only the tables above) ─────────────────────────
revoke all on ss.teams, ss.team_members, ss.projects, ss.project_members, ss.tasks, ss.task_dependencies, ss.clients,
              ss.client_projects, ss.client_requests, ss.project_scope_items, ss.work_journal, ss.disclosure_approvals
  from public, anon, authenticated;
grant select on ss.teams, ss.team_members, ss.projects, ss.project_members, ss.tasks, ss.task_dependencies, ss.clients,
                ss.client_projects, ss.client_requests, ss.project_scope_items, ss.work_journal, ss.disclosure_approvals
  to ss_api, ss_seeder;
-- The API may append journal notes (employee-authored) and nothing else here.
grant insert on ss.work_journal to ss_api;
grant insert, delete on ss.teams, ss.team_members, ss.projects, ss.project_members, ss.tasks, ss.task_dependencies, ss.clients,
                        ss.client_projects, ss.client_requests, ss.project_scope_items, ss.disclosure_approvals to ss_seeder;
grant insert on ss.work_journal to ss_seeder;
grant update (manager_id, active) on ss.employees to ss_seeder;
grant update (employee_id) on ss.app_users to ss_seeder;
grant usage on all sequences in schema ss to ss_api, ss_seeder;

do $$
declare t text;
begin
  foreach t in array array['teams','team_members','projects','project_members','tasks','task_dependencies','clients',
                           'client_projects','client_requests','project_scope_items','work_journal','disclosure_approvals'] loop
    execute format('alter table ss.%I enable row level security', t);
    execute format('create policy app_read on ss.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy seeder_insert on ss.%I for insert to ss_seeder with check (true)', t);
    execute format('create policy seeder_delete on ss.%I for delete to ss_seeder using (true)', t);
  end loop;
end $$;
create policy api_insert_journal on ss.work_journal for insert to ss_api with check (true);
-- The seeder sets reporting lines and identity mappings (column grants above restrict what it can change).
create policy seeder_update_reporting on ss.employees for update to ss_seeder using (true) with check (true);
create policy seeder_update_identity on ss.app_users for update to ss_seeder using (true) with check (true);
