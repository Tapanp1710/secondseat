# Work log

## 2026-11-15: iteration 0 (baseline)
- Inspected branches and main (`e0d2880`): 143 backend test functions; routes and pages listed in `FEATURE_MATRIX.md`.
- Created branch `feat/org-colleague` from `origin/main`.
- Created `docs/autonomous/` checkpoint files.
- No code changes yet.

## 2026-11-15: iteration 1 (authorisation foundation and employee workspace)
- **Migration 0010:** people, work, clients, scope, journal and disclosures. Verified with PR #6's migrations in both orders.
- **Permission engine:** `apps/api/secondseat/permissions.py`.
- **Workspace service and router:** `services/workspace.py`, `routers/workspace.py`.
- **Assistant tools:** `get_my_work`, `get_colleague_work`.
- **Seed:** `scripts/seed_people_work.py` (local, idempotent, Saanjh-only guard).
- **UI:** `/me` page (frontend agent; reviewed and re-tested).
- **Auth:** inactive accounts are rejected at login and on every request.
- **CI:** seeds people/work.
- **Docs:** API_CONTRACT and ADR-001..003.
- **Tests:** see `TEST_EVIDENCE.md`.
