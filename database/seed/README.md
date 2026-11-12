# Synthetic seed generator

Builds a deterministic 180-day simulation of a fictional Indian D2C apparel company
(Saanjh Threads Pvt. Ltd. (Simulated), 2026-05-15 to 2026-11-10) and loads it into the `ss` schema.
All data is synthetic.

```
python database/seed/generate.py --database-url postgresql://ss_seeder:localdev@localhost:54330/postgres --reset
python database/seed/generate.py --dry-run          # generate, print row counts, touch nothing
```

Options: `--seed` (default 20261110), `--start`, `--as-of`, `--reset` (deletes owned tables, children first),
`--hero-init` (opening stock of the hero SKU; see the provenance doc), env `SEED_DATABASE_URL`.

Notes
- Same seed gives identical rows (numpy Generators derived from the seed only; no wall clock, no `hash()`).
- Owns: org_settings (7 keys), employees, suppliers, products, customers, promotions, orders, order_items,
  inventory_snapshots, inventory_movements, purchase_orders, shipments, shipment_events, returns,
  support_tickets, meetings, decisions, commitments, memory_items. It never touches predictions, evaluations,
  app_users, decision_reviews, scenario_runs, conversations, messages or audit_events.
- Loading uses batched, pipelined `INSERT`s in one transaction (FK order), not `COPY`: row-level security on
  the `ss` tables rejects `COPY FROM`. The role needs only INSERT/DELETE (no UPDATE); employees are inserted with
  `ON CONFLICT DO NOTHING` so a reset keeps working when `app_users` already references them.
- Runtime: about 3 s to simulate, about 20 s to load locally.
- Festival dates (Raksha Bandhan, Onam, Navratri, Diwali) and the promotion calendar are fixed to 2026; changing
  `--start/--as-of` shifts the window but not those dates.
- Tests: `python -m pytest apps/api/tests/test_seed_integrity.py -q` (env `TEST_DATABASE_URL`).
