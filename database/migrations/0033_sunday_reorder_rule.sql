-- 0033: configurable reorder rule (owner decision 3, docs/sunday/OPERATIONS_ENGINE.md "Reorder calculation"). Additive only.
--
-- One deterministic reorder calculation (sunday.analytics.reorder_calc) serves Insights, Ask and the purchase-order proposal:
--   target = max(forecast demand over `cover days`, `level multiplier` x low-stock level)
--   order  = target - usable stock - confirmed incoming stock, never below 0, rounded up to the pack size (or whole pieces).
-- Defaults 14 days and 2x. This migration lets the owner change them:
--   * per business: sd.alert_settings.reorder_cover_days / reorder_level_multiplier (the existing per-business alert row;
--     no row = defaults);
--   * per product: sd.products.reorder_cover_days / reorder_level_multiplier (null = use the business value) and
--     pack_size_milli (the purchasing unit in the product's own unit, e.g. 5000 = packs of 5 kg; null = no pack).
-- Only the owner can change them (PATCH product, PUT alert settings); every value is range-checked here as well.

alter table sd.alert_settings
  add column reorder_cover_days       int          not null default 14  check (reorder_cover_days between 1 and 90),
  add column reorder_level_multiplier numeric(3,1) not null default 2.0 check (reorder_level_multiplier between 1.0 and 10.0);

alter table sd.products
  add column reorder_cover_days       int          check (reorder_cover_days is null or reorder_cover_days between 1 and 90),
  add column reorder_level_multiplier numeric(3,1) check (reorder_level_multiplier is null or reorder_level_multiplier between 1.0 and 10.0),
  add column pack_size_milli          bigint       check (pack_size_milli is null or pack_size_milli between 1 and 10000000000),
  -- countable units are bought whole: a pack of 2.5 pieces cannot exist
  add constraint products_pack_whole_units check (pack_size_milli is null or unit not in ('piece', 'pack') or pack_size_milli % 1000 = 0);

grant update (reorder_cover_days, reorder_level_multiplier) on sd.alert_settings to ss_api;
grant update (reorder_cover_days, reorder_level_multiplier, pack_size_milli) on sd.products to ss_api;
