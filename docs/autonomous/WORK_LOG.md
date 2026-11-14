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

## 2026-11-15: iteration 3 (meeting companion), pending ChatGPT review
- **Research:** Meet Media API / REST v2 (ADR-004). Live media is BLOCKED; implemented an offline v2 transcript import.
- **Migration 0012:**
  - sessions, with the mode and consent checks;
  - participants, with identity status;
  - append-only utterances (idempotent);
  - append-only insights (audience, evidence, confidence, basis, policy rule);
  - captures, which need confirmation.
- **Services and routes:** `services/meetings.py` (analyser, intervention policy, Meet adapter) and `routers/meetings.py`.
- **UI:** `/meetings` and `/meetings/[id]` (frontend agent; the lead re-ran Playwright).
- **Housekeeping:** stopped my own stale dev-server processes on ports 3102 and 3104 (left over because stopping a background shell on Windows doesn't kill the `npx`/`next` child). Port 3100 was not touched.

## 2026-11-15: CI fix and iteration 4 (cross-meeting memory and follow-through), pending ChatGPT review
- **CI run 46 failure:** `test_seed_integrity::test_no_future_data`. A confirmed meeting commitment was stamped with the wall clock, after `sim_as_of`. Fixed in 1e6e018 by capping `made_at` at the end of the sim day, with a regression assertion. The test was not weakened.
- **Cross-meeting memory:** a private INSIGHT when a date contradicts an earlier meeting on the same project. History comes only from meetings the organiser could see; confidential and off meetings are excluded.
- **Follow-through:** `GET /api/meetings/follow-through`.
- **Preparation:** `GET /api/meetings/prep`.
- **UI:** follow-through and prep cards on `/meetings`.
- **Local testing:** Playwright hit the login rate limiter (429) when two full suites ran back to back. The local API was restarted with higher limits for local testing only; the defaults are unchanged.
