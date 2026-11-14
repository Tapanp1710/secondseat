# Resume instructions

1. Read the files in `docs/autonomous/`: `MASTER_STATUS.md`, `NEXT_ACTION.md`, `KNOWN_BLOCKERS.md` and the latest entries in `WORK_LOG.md` and `CHATGPT_COMMUNICATION_LOG.md`.
2. `git checkout feat/org-colleague`, then `git status`. Preserve any uncommitted work.
3. **Local databases** (docker Postgres, localhost:54330):
   - `saanjh_clean_disposable` is the clean default organisation for tests. Rebuild it with `scripts/reset_demo_org.py`, which lives on the PR #6 branch; on this branch, follow the README seed steps.
   - The local `postgres` copy contains probe rows; don't clean it (the cleanup was blocked).
4. **Tests:** `DATABASE_URL=postgresql://ss_api:localdev@localhost:54330/<db> python -m pytest apps/api/tests -q`, and in `apps/web`: `npm run lint && npx tsc --noEmit && npm test && npm run build`.
5. **ChatGPT reviewer:** the existing conversation "Hackathon ideas shortlisted" in Chrome. Read its latest reply and log every exchange in `CHATGPT_COMMUNICATION_LOG.md`.
6. **Never:** spend money, touch production data or migrations, merge or deploy, force-push, or run blocked SQL.
7. **Overnight additions (15 Nov 2026):**
   - **Demo database:** `scripts/build_local_demo_db.py --name <new>` builds a clean demo database (local only; it never drops anything).
   - **Demo:** `scripts/demo_scenarios.py` (64 checks).
   - **Migration check:** `scripts/check_migrations.py` (also run in CI).
   - **Migrations 0014–0019** are applied to `colleague_dev` and `secondseat_demo` with `MIGRATE_DATABASE_URL=… python scripts/migrate.py`.
   - **Task queue:** `AUTONOMOUS_BACKLOG.md`. Final report: `reports/overnight_execution_results.md`.

