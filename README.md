# SecondSeat

> SecondSeat earns its seat at the table one verified prediction at a time.

An AI colleague for operating teams. It remembers decisions and their outcomes, monitors operations, challenges
proposals with evidence, and makes forecasts that are recorded in an append-only, hash-chained ledger and scored
independently against baselines.

**Demo organisation:** *Saanjh Threads Pvt. Ltd. (Simulated)* — a fictional Indian D2C apparel brand with 180 days of
generated history (15 May – 10 Nov 2026). **All business data is synthetic.**

## Capabilities
| | What it does | Where |
|---|---|---|
| Organisational memory | 574 searchable decisions, meetings, commitments, events, escalations — each tied to source records | `/memory` |
| Operational intelligence | Sales, inventory, suppliers, fulfilment, risks — all computed in SQL | `/operations`, `/` |
| Decision intervention | Tests a proposal against stock, demand, supplier reliability and memory; records the review; management decides | `/decisions` |
| Predictive accountability | 2,700+ predictions (demand, stockout, supplier delay), each scored vs 2–3 baselines; ledger verification | `/predictions` |
| Scenario simulator | Five hypothetical what-ifs, isolated from facts | `/scenarios` |
| Voice & chat | Same tools and evidence for typed or spoken questions; browser speech fallback | `/voice`, `/assistant` |

## Run locally
```bash
docker compose up -d                                   # Postgres 17 on :54330 with a Supabase shim
python -m venv .venv && .venv/Scripts/pip install -r apps/api/requirements-dev.txt
MIGRATE_DATABASE_URL=postgresql://postgres:localdev@localhost:54330/postgres python scripts/migrate.py
docker exec -i secondseat-db-1 psql -U postgres -c "alter role ss_api password 'localdev'; alter role ss_seeder password 'localdev';"
python database/seed/generate.py --database-url postgresql://ss_seeder:localdev@localhost:54330/postgres
SEED_DATABASE_URL=postgresql://ss_seeder:localdev@localhost:54330/postgres DEMO_USER_PASSWORD='LocalDemo-2026!' python scripts/create_demo_users.py
python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:localdev@localhost:54330/postgres --live
cd apps/api && DATABASE_URL=postgresql://ss_api:localdev@localhost:54330/postgres JWT_SECRET=<48 chars> COOKIE_SECURE=false uvicorn secondseat.main:app --port 8000
cd apps/web && npm ci && npm run dev                   # http://localhost:3000
```
Demo logins (one per role): `asha.rao@` (executive), `vikram.menon@` (manager), `neha.kapoor@` (analyst),
`guest.viewer@` (viewer) — all `@demo.secondseat.app`.

## Tests
`python -m pytest apps/api/tests` (API, auth/RBAC, DB permissions, ledger integrity, leakage, seed integrity) and
`cd apps/web && npx playwright test` (end-to-end against a running stack).

## Docs
[Architecture](docs/ARCHITECTURE.md) · [API contract](docs/API_CONTRACT.md) · [Schema](docs/DATABASE_SCHEMA.md) ·
[Synthetic data](docs/SYNTHETIC_DATA_PROVENANCE.md) · [Prediction evaluation](docs/PREDICTION_EVALUATION.md) ·
[Security](docs/SECURITY.md) · [Deployment](docs/DEPLOYMENT_RUNBOOK.md) · [Agent routing](docs/AGENT_MODEL_ROUTING.md) ·
[Execution log](docs/OVERNIGHT_EXECUTION_LOG.md) · [Handoff](docs/MORNING_HANDOFF.md)
