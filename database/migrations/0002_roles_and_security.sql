-- Database permission separation for SecondSeat.
--
--   ss_api     the deployed FastAPI service. Reads everything; may only INSERT into
--              the ledger, audit log, conversations and scenario runs; may UPDATE
--              only the management-owned columns of decision_reviews. It can never
--              UPDATE/DELETE predictions, evaluations or audit events.
--   ss_seeder  used only from a developer machine to load the synthetic organisation.
--              Never deployed.
--
-- Passwords are set out-of-band (ALTER ROLE ... PASSWORD) and never committed.
-- Supabase's anon/authenticated roles get nothing: the ss schema is not exposed
-- through PostgREST and RLS is enabled on every table.

do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'ss_api') then
    create role ss_api login noinherit;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'ss_seeder') then
    create role ss_seeder login noinherit;
  end if;
end $$;

revoke all on schema ss from public, anon, authenticated;
revoke all on all tables in schema ss from public, anon, authenticated;
revoke all on all functions in schema ss from public, anon, authenticated;

grant usage on schema ss to ss_api, ss_seeder;
grant usage on schema extensions to ss_api, ss_seeder;

-- Reads
grant select on all tables in schema ss to ss_api, ss_seeder;

-- API writes (narrow)
grant insert on ss.predictions, ss.prediction_evaluations, ss.audit_events,
                ss.decision_reviews, ss.scenario_runs, ss.conversations, ss.messages
  to ss_api;
grant update (final_decision, final_note, final_decided_by, final_decided_at, outcome, outcome_recorded_at)
  on ss.decision_reviews to ss_api;
grant execute on function ss.verify_ledger() to ss_api, ss_seeder;

-- Seeder: insert into everything; delete only from regenerable operational tables.
grant insert on all tables in schema ss to ss_seeder;
grant delete on ss.org_settings, ss.employees, ss.app_users, ss.suppliers, ss.products, ss.customers,
                ss.promotions, ss.orders, ss.order_items, ss.inventory_snapshots, ss.inventory_movements,
                ss.purchase_orders, ss.shipments, ss.shipment_events, ss.returns, ss.support_tickets,
                ss.meetings, ss.decisions, ss.commitments, ss.memory_items
  to ss_seeder;
grant usage on all sequences in schema ss to ss_api, ss_seeder;

-- Explicitly make sure nobody but the owner can mutate the ledger.
revoke update, delete, truncate on ss.predictions, ss.prediction_evaluations, ss.audit_events
  from ss_api, ss_seeder, anon, authenticated, public;

-- Row Level Security on every table. Policies admit only the two app roles.
do $$
declare t text;
begin
  for t in select tablename from pg_tables where schemaname = 'ss' loop
    execute format('alter table ss.%I enable row level security', t);
    execute format('drop policy if exists app_read on ss.%I', t);
    execute format('create policy app_read on ss.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('drop policy if exists app_insert on ss.%I', t);
    execute format('create policy app_insert on ss.%I for insert to ss_api, ss_seeder with check (true)', t);
    execute format('drop policy if exists seeder_delete on ss.%I', t);
    execute format('create policy seeder_delete on ss.%I for delete to ss_seeder using (true)', t);
  end loop;
end $$;

-- Management may update only its own decision fields on reviews (column grants above
-- restrict which columns; the trigger freezes SecondSeat's analysis).
drop policy if exists api_update_reviews on ss.decision_reviews;
create policy api_update_reviews on ss.decision_reviews for update to ss_api using (true) with check (true);

alter role ss_api set search_path = ss, extensions, public;
alter role ss_seeder set search_path = ss, extensions, public;
alter role ss_api set statement_timeout = '15s';
