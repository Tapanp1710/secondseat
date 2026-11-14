# Autonomous backlog (overnight programme, started 15 Nov 2026 from `326a70c`)

**Statuses:** NOT_STARTED, IN_PROGRESS, IMPLEMENTED, TESTING, FAILED, BLOCKED, COST_BLOCKED, OWNER_APPROVAL_REQUIRED,
REVIEW_REQUIRED, VERIFIED, COMPLETE.

| ID | Pri | Description | Depends | Status | Files | Tests required | Tests done | Commit | ChatGPT review | Risks |
|---|---|---|---|---|---|---|---|---|---|---|
| T1 | P0 | Temporal model: a shared clock; event time vs recorded time for meetings; org timezone; delayed ingestion; event-time ordering | — | IMPLEMENTED | clock.py, 0014, meetings.py, workspace.py, web | clock tz, event/recorded split, future-event rejection, ordering, display | test_temporal 9; Vitest 4 | 6c848c7 | design approved with corrections (O1r) → T1b | Live writes after the sim day share the end-of-day timestamp |
| T1b | P0 | ChatGPT O1r corrections: deterministic import idempotency (hash() bug), atomic import with entry ids, time provenance (0015), ordering ties by recorded time, mixed-evidence note, DST/midnight/sim-change/tie/duplicate tests | T1 | VERIFIED (commit 9b0338a) | 0015, meetings.py, routers/meetings.py, tests | listed | — | — | — | — |
| T2 | P0 | Meeting lifecycle audit (S13): create, denied create, end, rejected capture (off or ended) | T1 | VERIFIED (commit 9fdcb9a) | meetings.py | audit rows, no transcript in audit, inaccessible project | — | — | — | — |
| T3 | P0 | Room-permission explanations: reason codes stored per insight; UI labels without other people's data | — | VERIFIED (commit 9fdcb9a, 52b5dfe) | 0015, meetings.py, web | each reason code; UI rendering | — | — | — | — |
| T4 | P0 | More S1 regression tests (account-less employee, deactivated participant, role mix) | T3 | VERIFIED (commit 9fdcb9a) | tests | — | — | — | — | — |
| T5 | P1 | Discrepancy classes: date + quantity; revision, confirmation, superseded, unresolved | T1 | IMPLEMENTED (keyword candidates; see limits) (commit 6f55bc5, 55644d4) | meetings.py | per class plus isolation | — | — | — | Keyword topic matching |
| T6 | P1 | Employee and manager gap audit (policies, decision outcomes, forecasts); close small gaps only | — | PARTIALLY_IMPLEMENTED (no policy data) (commit —) | — | — | — | — | — | No policy data exists, so policies can't be invented |
| T7 | P1 | Action workflow: commitment reassignment (manager line, audited, append-only action record) | — | VERIFIED (commit 973584b, 55644d4) | — | — | — | — | — | — |
| T8 | P2 | Voice validation: no physical device available to Claude | — | BLOCKED (physical device validation) | docs | — | — | — | — | — |
| T9 | P2 | Migration dependency graph and disposable-database rehearsal: main 0001–0007, PR #6 0008/0009, 0010–0015 | T1, T3 | VERIFIED (disposable DBs) (commit b2ee161, 55644d4) | docs/reports | both orders on scratch databases | — | — | — | — |
| T10 | P0 | Security review, full regression, demo ×2, CI, final report | all | VERIFIED (commit 55644d4 + report) | — | — | — | — | — | — |
| X1 | — | Production migrations, merge, deploy | — | OWNER_APPROVAL_REQUIRED | — | — | — | — | — | — |
| X2 | — | Paid STT/TTS, meeting bots, LLM | — | COST_BLOCKED | — | — | — | — | — | — |
