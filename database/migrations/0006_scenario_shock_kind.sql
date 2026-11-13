-- 0006: allow the demand/supply shock scenario. Widens a CHECK constraint; no data changes.
alter table ss.scenario_runs drop constraint scenario_runs_kind_check;
alter table ss.scenario_runs add constraint scenario_runs_kind_check
  check (kind in ('order_quantity','promotion','supplier_change','reorder_point','delivery_commitment','demand_supply_shock'));
