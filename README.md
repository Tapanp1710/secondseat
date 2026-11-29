# Kaira (hackathon build), release `r10-hardened-final` (branch `r10-final-hardening`)

**Release status: NOT READY — OWNER ACTIONS REMAIN** (overnight/OVERNIGHT_FINAL_REPORT.md).

> **India Runs on Voice submission:** [`docs/hackathon/README.md`](docs/hackathon/README.md). Run the demo with
> `docker compose -f docker-compose.kaira.yml up --build` and open http://localhost:3300.

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

**Kaira understands business activity and turns it into operations, decisions and intelligence.** One platform, two
synthetic demo businesses: **Kirana** (grocery counter: once consent is recorded and a conversation
is started, the shopkeeper speaks each line with the *Speak* button, using browser speech recognition, or dictates or
types it; there is no always-on listening in the demo. Kaira extracts the final agreed sale and queues it for an
explicit confirmation before stock or revenue change) and **WovenWhale** (fashion:
meeting transcripts become summaries, decisions, action items and searchable memory).

- Run it: [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md) · API contract: [`docs/sunday/API.md`](docs/sunday/API.md)
- State and evidence: [`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md) · Decisions: [`docs/DECISIONS.md`](docs/DECISIONS.md) ·
  Limits: [`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md) · Owner questions: [`OWNER_INPUT_NEEDED.md`](OWNER_INPUT_NEEDED.md)
- Code: API `apps/api/secondseat/sunday/` + `routers/sunday.py`, schema `database/migrations/0021_sunday.sql`, web `apps/sunday/`,
  seed `scripts/seed_sunday.py`. All data is synthetic.

---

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
| Early warnings | Deduplicated alerts (inventory, suppliers, demand anomalies, support surges, overdue commitments, forecasts) with evidence, cooldowns and an acknowledge/resolve history | `/alerts` |
| Contributed memory | Append-only notes with epistemic status, verified citations, role visibility, expiry and correction history | `/memory` |
| Scenario simulator | Six hypothetical what-ifs (incl. demand/supplier shock), variant comparison, reproducibility fingerprints; isolated from facts | `/scenarios` |
| Voice & chat | Same tools and evidence for typed or spoken questions; browser speech fallback | `/voice`, `/assistant` |

### Added in v1.3
- Decision reviews challenge premises stated in the proposal, list their own assumptions and compare options numerically;
  promotion and supplier-switch proposals get dedicated analyses.
- Revenue forecasts in the ledger (scored honestly — currently worse than a 28-day moving average).
- Scenarios: price change, order cancellation, supplier unavailable.
- Early warnings: revenue below weekly pace, carrier late-delivery rise.
- Assistant: recent conversations (resume), save an answer to memory, optional free local model (`LOCAL_LLM_BASE_URL`).

## Capability status
| Capability | Status | Notes |
|---|---|---|
| Sign-in, roles, audit trail | Operational | Cookie sessions, CSRF header, rate-limited login, executive-only admin. Single tenant per deployment. |
| Operations dashboard, risks | Operational | All figures from SQL on the (synthetic) records. |
| Decision reviews | Operational with limits | Grounded analyses for stock/orders, promotions, supplier switches, hiring, marketing spend, retention, expansion, launches, pricing, cost control, vendor selection. Parsing is rule-based; topics outside these return "insufficient information" with what is missing. Payroll, opex and ad-performance data do not exist. |
| Premise challenges, options, assumptions | Operational | Facts labelled record / calculation / simulation / user claim. |
| Organisational memory | Operational | Seeded memory plus contributed notes (epistemic status, citations, corrections, validity, role visibility); answers saved from the assistant are *inferred*. |
| Prediction ledger + evaluation | Operational | Append-only, hash-chained; scored against baselines; human-vs-model tournament. Revenue uses the 28-day moving average because the model lost to it in backtests. |
| Scenarios | Operational | 9 kinds, fixed seeds, fingerprinted, stored only in `scenario_runs`. |
| Early warnings | Operational with limits | Scan on page view (10-min throttle), every 15 min while the API is awake, and every 3 h via GitHub Actions **once its two secrets are set**. Free hosting sleeps, so timing is best-effort. |
| Assistant | Operational | Deterministic planner always available; LLM providers optional (none configured by default); optional local model. |
| Voice | Operational with limits | Browser speech recognition/synthesis in the SecondSeat assistant (`apps/web`) only; Kaira (`apps/sunday`) never uses speech synthesis (Chrome/Edge; Firefox has no recognition → text). Server speech is not configured. Automated tests use scripted speech events; no real-device test has been recorded. |
| Multi-tenant hosting | Unavailable | One organisation per deployment. |

## Run locally
```bash
docker compose up -d                                   # Postgres 17 on :54330 with a Supabase shim
python -m venv .venv && .venv/Scripts/pip install -r apps/api/requirements-dev.txt
MIGRATE_DATABASE_URL=postgresql://postgres:localdev@localhost:54330/postgres python scripts/migrate.py
docker exec -i secondseat-db-1 psql -U postgres -c "alter role ss_api password 'localdev'; alter role ss_seeder password 'localdev';"
python database/seed/generate.py --database-url postgresql://ss_seeder:localdev@localhost:54330/postgres
SEED_DATABASE_URL=postgresql://ss_seeder:localdev@localhost:54330/postgres DEMO_USER_PASSWORD='LocalDemo-2026!' python scripts/create_demo_users.py
python scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:localdev@localhost:54330/postgres --live
cd apps/api && DATABASE_URL=postgresql://ss_api:localdev@localhost:54330/postgres JWT_SECRET=<48 chars> COOKIE_SECURE=false LLM_PROVIDER=none uvicorn secondseat.main:app --port 8010
cd apps/web && npm ci && API_ORIGIN=http://localhost:8010 npm run dev -- -p 3100   # http://localhost:3100
```
Demo logins (one per role): `asha.rao@` (executive), `vikram.menon@` (manager), `neha.kapoor@` (analyst),
`guest.viewer@` (viewer) — all `@demo.secondseat.app`.

## Tests
- Backend: `python -m pytest apps/api/tests` (needs the docker-compose DB): API, auth/RBAC, tenancy boundary, DB
  permissions, ledger integrity, leakage, seed integrity, alerts, memory lifecycle, decisions, scenarios, LLM fallback.
- Web unit: `cd apps/web && npm test` (Vitest). If Vitest reports a missing rolldown native binding (npm optional-dependency
  bug), run `npm i --no-save @rolldown/binding-win32-x64-msvc@<rolldown version>` (use your platform's package).
- End-to-end: `cd apps/web && E2E_BASE_URL=http://localhost:3100 E2E_PASSWORD='LocalDemo-2026!' npx playwright test`.

Ports 8000 and 3000 may be held by stale processes on Windows; the commands above use 8010/3100.

### Local verification procedure
1. `curl localhost:8010/api/health` → `{"status":"ok","database":"ok"}`; `curl -o /dev/null -w "%{http_code}" localhost:3100/login` → 200.
   If a page returns stale content after a rebuild, an old `next start`/`uvicorn` is still holding the port: stop it and restart.
2. `python -m pytest apps/api/tests` → all pass.
3. `cd apps/web && npx tsc --noEmit && npx next lint && npm test`.
4. `SMOKE_BASE_URL=http://localhost:3100 DEMO_USER_PASSWORD='LocalDemo-2026!' python scripts/smoke_api.py` (through the web proxy).
5. `cd apps/web && npx next build`, restart `next start -p 3100`, then the Playwright command above.
6. `GET /api/predictions/verify` → `verified: true` (hash chain intact).
Tests and e2e journeys write reviews, notes, alert acknowledgements and human forecasts into the local database
(append-only); they never delete or rewrite data.

## Known limitations
- Single tenant per deployment (see docs/SECURITY.md). Synthetic data only; scores are replay results, not real-world validation.
- No LLM key is configured by default; the deterministic planner answers using the same tools. LLM answers are verified
  only against a fake provider in tests and a local Gemini run.
- Voice uses the browser Web Speech API (Chrome/Edge best; Safari partial; Firefox has no recognition → text fallback).
- Alert detection is on demand (on page load at most every 10 minutes, or via Re-scan); there is no background scheduler.

## Docs
[Architecture](docs/ARCHITECTURE.md) · [API contract](docs/API_CONTRACT.md) · [Schema](docs/DATABASE_SCHEMA.md) ·
[Synthetic data](docs/SYNTHETIC_DATA_PROVENANCE.md) · [Prediction evaluation](docs/PREDICTION_EVALUATION.md) ·
[Security](docs/SECURITY.md) · [Deployment](docs/DEPLOYMENT_RUNBOOK.md) · [Agent routing](docs/AGENT_MODEL_ROUTING.md) ·
[Execution log](docs/OVERNIGHT_EXECUTION_LOG.md) · [Completion log](docs/AUTONOMOUS_COMPLETION_LOG.md) · [Handoff](docs/MORNING_HANDOFF.md)
