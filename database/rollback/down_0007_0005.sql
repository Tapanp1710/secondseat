-- MANUAL RECOVERY ONLY — never run automatically, never part of scripts/migrate.py.
-- Reverses 0007, 0006 and 0005 on a database that had 0001–0004 before them.
-- Run as ss_owner inside one transaction, after taking a copy of the four v1.2 tables if their
-- contents matter (they hold only alerts, review notes and contributed memory created after the upgrade):
--   psql "$MIGRATE_DATABASE_URL" -1 -f database/rollback/down_0007_0005.sql
-- Nothing in 0001–0004 data (orders, predictions, evaluations, reviews, ...) is touched.
-- The constraint restorations fail (and the whole transaction rolls back) if rows written by the
-- newer version use the new values — in that case keep the wider constraints; they are harmless.

-- 0007
alter table ss.scenario_runs drop constraint scenario_runs_kind_check;
alter table ss.scenario_runs add constraint scenario_runs_kind_check
  check (kind in ('order_quantity','promotion','supplier_change','reorder_point','delivery_commitment'));
alter table ss.predictions drop constraint predictions_entity_type_check;
alter table ss.predictions add constraint predictions_entity_type_check
  check (entity_type in ('product','purchase_order','supplier'));
alter table ss.predictions drop constraint predictions_domain_check;
alter table ss.predictions add constraint predictions_domain_check
  check (domain in ('demand','stockout','supplier_delay'));

-- 0005 (the schema-wide sequence grant is left in place: ss_api already had USAGE on the
-- pre-existing sequences audit_events_id_seq and messages_id_seq — verified 14 Nov 2026)
drop table ss.memory_notes;
drop table ss.decision_review_notes;
drop table ss.alert_events;
drop table ss.alerts;
drop function if exists ss.tg_alert_guard();

delete from ss_admin.schema_migrations where name in
  ('0005_alerts_notes_memory.sql', '0006_scenario_shock_kind.sql', '0007_revenue_forecasts_and_scenarios.sql');
