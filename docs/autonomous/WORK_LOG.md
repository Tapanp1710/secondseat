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

## 2026-11-15: iteration 4, demo readiness, cross-meeting QA, voice limitations, final regression
- **Initial checks:**
  - Branch `feat/org-colleague`, clean tree, level with origin, HEAD `0042673`.
  - CI run #48 (`0042673`): completed successfully, 2m11s.
  - CI run #47 (`1e6e018`): completed successfully, 2m24s.
  - Run #46 (`37e9b4f`) had failed; fixed in `1e6e018`.
- **A clean demo database was needed.** The long-lived `colleague_dev` test database had accumulated test rows (e.g. "Test request 23",
  duplicate commitments), which polluted the answers. Added `scripts/build_local_demo_db.py`: local only, creates a new database,
  never drops anything, and uses the same steps as CI. Built `secondseat_demo`.
- **Defect found (S3):** approvals, scope items, meeting client requests and journal notes were dated by the wall clock (14–15 Nov),
  after the organisation's date (10 Nov). Fixed with `workspace.SIM_NOW` (ADR-005), plus a test.
- **Scenario A:** five `/api/me/*` memory answers and six assistant routes (`get_my_work` sections). Every line has a basis and evidence.
- **Cross-meeting memory rewrite (ADR-007):**
  - unresolved (inferred) vs superseded (verified by approved scope);
  - ambiguity and duplicates handled;
  - access re-checked per utterance, which fixed S2.
- **Follow-through and prep:**
  - `closed` list;
  - owner-only completion (`POST /api/me/commitments/{id}/complete`, migration **0013**, applied to local databases only);
  - prep talking points cite records; `in_review` requests counted; dependencies shown.
- **Security fix S1 (ADR-006):** internal-meeting output goes to the room only if everyone present may see it.
- **Demo script:** `scripts/demo_scenarios.py`, 64 checks.
  - An early run found a real defect: the meeting-commitments answer listed client-request captures. It was fixed.
  - Two subsequent full runs: 64/64 each, at default rate limits.
- **Tests and docs:**
  - `test_iter4_qa.py` (16 tests), plus 1 new and 1 corrected test in `test_meetings.py`, and a Playwright scripted-microphone test.
  - An earlier test assumed meeting output could reach the room regardless of who was present; it was updated to the corrected rule.
  - New docs: `docs/VOICE_AND_MEETING_CAPTURE_LIMITATIONS.md`, `docs/DEMO_RUNBOOK.md`, `reports/iter4_security_review.md`, ADR-005..007.
- **Playwright and the login rate limit:** the full local suite exceeds the default login rate limit (deterministic: about 40 logins
  in about 2 minutes from one IP). Local runs set `LOGIN_RATE_LIMIT_PER_MINUTE=200` on the **test API process only**. The committed
  default is unchanged; CI does not run Playwright.

## 2026-11-15 overnight programme (326a70c → 55644d4, CI #52–#59 green)
- **Commits, in order:**
  1. Temporal integrity (ADR-008, 0014).
  2. ChatGPT O1r corrections (0015; atomic and idempotent import; mixed evidence).
  3. Meeting lifecycle audit (S13).
  4. Room-decision explanations (0016).
  5. Discrepancy classes.
  6. O2r corrections (0017).
  7. Reassignment (0018).
  8. Migration assessment (subagent; verified).
  9. O3r and independent security-review fixes (0019; migration-number CI check).
- **Bugs found and fixed:**
  - per-process `hash()` import keys;
  - a NOT VALID constraint blocking the end of legacy meetings;
  - starvation of the legacy pool under the 300-row limit;
  - a quantity regex that missed "30 or 40";
  - a stale-owner race;
  - planted history from other organisers' meetings.
- **Final results:** backend 310/310 on both a fresh and the long-lived database; Vitest 44; Playwright 39; demo 64/64 ×2; build OK.
