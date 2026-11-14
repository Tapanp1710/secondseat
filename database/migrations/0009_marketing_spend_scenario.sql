-- 0009: allow the hypothetical 'marketing_spend' scenario kind (assumption-driven, written only to ss.scenario_runs).
-- Widens the allowed set; every existing row stays valid. Requires 0007.
alter table ss.scenario_runs drop constraint scenario_runs_kind_check;
alter table ss.scenario_runs add constraint scenario_runs_kind_check
  check (kind in ('order_quantity','promotion','supplier_change','reorder_point','delivery_commitment',
                  'demand_supply_shock','price_change','order_cancellation','supplier_outage','marketing_spend'));
