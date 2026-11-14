# WovenWhale (Simulated): regenerate and import

The WovenWhale environment is a separate organisation and lives in its **own database**. Never
load it into a database that holds another organisation; the loader refuses to. No credentials
belong in this file or in the repository: role passwords are set out of band.

## Local (docker-compose Postgres on port 54330)
```sh
# 1. once: create and migrate the isolated database (superuser, local only)
psql -h localhost -p 54330 -U postgres -c "create database wovenwhale"
psql -h localhost -p 54330 -U postgres -d wovenwhale -f database/local/00_supabase_shim.sql
MIGRATE_DATABASE_URL=postgresql://postgres:<pw>@localhost:54330/wovenwhale python scripts/migrate.py

# 2. generate + load (seeder role; about 20 s)
python -m database.seed.wovenwhale --database-url postgresql://ss_seeder:<pw>@localhost:54330/wovenwhale --reset

# 3. demo users (password from the environment, never printed)
SEED_DATABASE_URL=postgresql://ss_seeder:<pw>@localhost:54330/wovenwhale DEMO_USER_PASSWORD=... \
  python scripts/create_demo_users.py --org wovenwhale

# 4. forecasts: walk-forward replay + live forecasts into the append-only ledger
python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:<pw>@localhost:54330/wovenwhale --live

# 5. validate (read-only; exits 1 on any FAIL)
python scripts/validate_dataset.py --database-url postgresql://ss_api:<pw>@localhost:54330/wovenwhale [--json]

# tests (skip when the database is absent)
WOVENWHALE_DATABASE_URL=postgresql://ss_api:<pw>@localhost:54330/wovenwhale python -m pytest apps/api/tests/test_wovenwhale_dataset.py -q
```

Generator options: `--seed` (default 20261110; same seed ⇒ identical rows, see `dataset_manifest`
SHA-256s), `--start 2026-05-13`, `--as-of 2026-11-10`, `--scale` (multiplies customer, order and
campaign volumes), `--dry-run` (generate in memory only), `--out-dir DIR` (writes `manifest.json`
and `counts.csv`), `--allow-remote-host HOST`.

### Re-seeding after a replay
`--reset` deletes only the WovenWhale-owned operational tables (children first) and keeps
`app_users` and employees referenced by them. It **refuses while the prediction ledger has rows**
(the ledger is append-only). On a local copy, wipe it deliberately with the owner account first:
```sh
python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:<pw>@localhost:54330/wovenwhale \
  --wipe-local-ledger --owner-url postgresql://postgres:<pw>@localhost:54330/wovenwhale --start 2026-11-10 --end 2026-11-09
```
(`--start` after `--end` makes the replay a no-op, so only the wipe happens.) Then run steps 2–5.

## Remote isolated database (e.g. a separate Supabase project)
1. Create a **new, empty** project/database for WovenWhale only. Apply `database/migrations` with
   `scripts/migrate.py` and set the `ss_api` / `ss_seeder` passwords out of band.
2. Load with an explicit host acknowledgement:
   ```sh
   python -m database.seed.wovenwhale --database-url "$WW_SEEDER_URL" --allow-remote-host <exact-db-hostname>
   ```
   Guards in `database/seed/wovenwhale/load.py`:
   - any host other than localhost / 127.0.0.1 / ::1 is refused unless `--allow-remote-host` equals that exact hostname;
   - the target's `ss.org_settings.org_name` must be absent or already `WovenWhale (Simulated)`; the Saanjh organisation name
     (or any other organisation) is always refused;
   - a remote target with operational rows but no `org_name` is refused;
   - without `--reset`, a target that already holds orders is refused; `--reset` refuses while the ledger is non-empty.
3. Run `create_demo_users.py --org wovenwhale` (it refuses a database whose organisation is not WovenWhale),
   then `replay_predictions.py --live` with the `ss_api` URL, then `validate_dataset.py`.
4. Point a separate API deployment at it (`DATABASE_URL` = the `ss_api` URL of that database).

Keep URLs in a local, git-ignored env file or the secret manager; never commit them.

## CI
`.github/workflows/ci.yml` (api job) creates `wovenwhale` on the same Postgres service container,
applies the shim and migrations, seeds it, creates the demo users, runs the replay and the
validator, then runs pytest, after the existing Saanjh steps.
