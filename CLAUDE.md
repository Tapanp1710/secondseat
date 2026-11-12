# SecondSeat — notes for coding agents

- Monorepo: `apps/api` (FastAPI, Python 3.11), `apps/web` (Next.js 15), `database/` (SQL migrations, seed), `scripts/`.
- Contract first: change `docs/API_CONTRACT.md` together with the route and the web fetcher.
- Never add a migration edit; add a new numbered file (the runner rejects edited migrations).
- Business figures must come from SQL in `apps/api/secondseat/services/` or `forecasting/`. The LLM never computes numbers.
- The ledger (`ss.predictions`, `ss.prediction_evaluations`) is append-only. Never add UPDATE/DELETE paths; revisions
  are new rows with `supersedes`. Forecast features must go through `forecasting/features.py` (cutoff-bounded).
- Scenarios write only to `ss.scenario_runs`.
- The API connects as `ss_api`; don't widen its grants without updating docs/SECURITY.md and the security tests.
- Never commit `.env*` or `.secrets/`. Never use WovenWhale code, data or credentials here.
- Tests: `python -m pytest apps/api/tests` (needs the local DB from docker-compose), `npx playwright test` in apps/web.
- Line endings are LF (`.gitattributes`); migration checksums depend on it.
