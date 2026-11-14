-- 0007: company-wide revenue forecasts in the ledger, and three more hypothetical scenario kinds.
-- Widens CHECK constraints only. No rows are changed, no grants or RLS policies are touched,
-- and the ledger's append-only triggers and hash payload are unaffected (domain and
-- entity_type were already part of the hashed payload as plain text).
-- Requires 0006 (which replaced scenario_runs_kind_check).

alter table ss.predictions drop constraint predictions_domain_check;
alter table ss.predictions add constraint predictions_domain_check
  check (domain in ('demand','stockout','supplier_delay','revenue'));

alter table ss.predictions drop constraint predictions_entity_type_check;
alter table ss.predictions add constraint predictions_entity_type_check
  check (entity_type in ('product','purchase_order','supplier','organisation'));

alter table ss.scenario_runs drop constraint scenario_runs_kind_check;
alter table ss.scenario_runs add constraint scenario_runs_kind_check
  check (kind in ('order_quantity','promotion','supplier_change','reorder_point','delivery_commitment',
                  'demand_supply_shock','price_change','order_cancellation','supplier_outage'));
