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

## 2026-11-15: iteration 2 (manager console and the first authorised action), pending ChatGPT review
- **ChatGPT:** no reply to the iteration 1 report (see the log). I proceeded with the manager console, which is next in the order ChatGPT approved.
- **Migration 0011:** `action_requests` (append-only, records executed/denied/conflict), a decide-once trigger on client requests, and narrow API grants.
- **Permission engine:** `team` read policy; `approve_client_request` / `reject_client_request` policy (project owner, their management line, or an executive; manager role required).
- **Services and routes:** `services/team.py` and `routers/team.py`.
- **Assistant:** `get_team_status`.
- **UI:** `/team` (frontend agent; the lead re-ran the full Playwright suite).
- **Seed:** COO account (`vikram.sethi@demo…`, employee 2).
- **Housekeeping:** stopped my own stale `next start` on port 3104 (PID 24964, from the iteration 1 verification).
