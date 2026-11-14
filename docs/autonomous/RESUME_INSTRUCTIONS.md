# Resume instructions

1. Read the files in `docs/autonomous/`: `MASTER_STATUS.md`, `NEXT_ACTION.md`, `KNOWN_BLOCKERS.md` and the latest entries in `WORK_LOG.md` and `CHATGPT_COMMUNICATION_LOG.md`.
2. `git checkout feat/org-colleague`, then `git status`. Preserve any uncommitted work.
3. **Local databases** (docker Postgres, localhost:54330):
   - `saanjh_clean_disposable` is the clean default organisation for tests. Rebuild it with `scripts/reset_demo_org.py`, which lives on the PR #6 branch; on this branch, follow the README seed steps.
   - The local `postgres` copy contains probe rows; don't clean it (the cleanup was blocked).
4. **Tests:** `DATABASE_URL=postgresql://ss_api:localdev@localhost:54330/<db> python -m pytest apps/api/tests -q`, and in `apps/web`: `npm run lint && npx tsc --noEmit && npm test && npm run build`.
5. **ChatGPT reviewer:** the existing conversation "Hackathon ideas shortlisted" in Chrome. Read its latest reply and log every exchange in `CHATGPT_COMMUNICATION_LOG.md`.
6. **Never:** spend money, touch production data or migrations, merge or deploy, force-push, or run blocked SQL.
