# Sunday: final test report

## A. Final engineering hardening round (2026-11-17, latest)

Final clean regression on commit `c9bd83f` (all six hardening workstreams, the independent QA pass and the coordinator's
fixes merged). The working tree differed from it only by four documentation files, and no code changed while it ran. A
fresh throwaway `postgres:17` on 127.0.0.1:54430, all **28** migrations (0031 is new) applied to an empty database, CI
demo seed, local faster-whisper `tiny.en`, Sarvam mocked (no key), LLM `none` or a stub.

**Each row is a separate run. The counts are not added together.**

| # | Suite | Result |
|---|---|---|
| 1 | `scripts/check_migrations.py --against origin/main` | 28 checked, OK |
| 2 | Migrations on an empty database | 28 applied |
| 3 | Backend, `pytest apps/api/tests -q -p no:cacheprovider -rs` | **1783 passed, 0 failed, 46 skipped, 2 xfailed** (13 min 24 s) |
| 4 | Forecasting, ledger and simulation-clock files pointed at the same database | **33 passed** |
| 5 | Seed integrity, as the seeder role | **33 passed** |
| 6 | Sunday web: lint / `tsc --noEmit` / Vitest / `next build` | clean / exit 0 / **55 passed** / compiled |
| 7 | Sunday browser tests (Playwright, 30 specs), same database after run 3 | **29 passed, 1 failed** (see below) |
| 8 | SecondSeat web: lint / tsc / Vitest / build | clean / exit 0 / **57 passed** / compiled |
| 9 | Sunday browser tests rerun on a freshly seeded database, commit `c44e19b` (the spec fix below), fresh production build | **30 passed** (2.2 min) |

**The one browser failure (run 7) and its fix.** `live-voice.spec.ts` read the conversation as soon as "Okay, 55"
appeared in the live transcript log and saw the potato transaction still NEGOTIATING. The database afterwards held the
same four transcribed lines and the transaction AGREED at ₹55 with a pending decision. Replaying the four lines through
the engine also gives AGREED. Cause: the log shows the in-progress (partial) text as well, so the line can be on screen
before it is stored and analysed; this run was slower (4.5 min against 2.4 min before). The test now polls the stored
conversation for the agreement (30 s limit) and then makes the same assertions (commit `c44e19b`). This is a test timing
fix, not a product change; run 9 is the full suite again with it.

**Skips (46), all investigated.** All 46 are in the four files whose default database is CI's port 54330 (excluded by
Windows on this machine): seed integrity 32, ledger 10, forecasting 3, simulation clock 1. Runs 4 and 5 run every test in
those files against the test database: all pass. No other test is skipped.

**Expected failures (2, strict).** Meeting dev set m15 (Telugu "Final ga" is ambiguous and deliberately not a decision
cue) and new dev set d13 (an unattributed proposer followed by "I agree" cannot be ratified, because the speakers cannot
be told apart). The three Kirana expected failures of round 1 are fixed and removed.

### Tests added this round

| File | What it covers |
|---|---|
| test_sunday_h2_security.py (14 functions) | no transcript, secret, URL, token or SQL parameter in error logs; body cap with and without Content-Length; upload, audio and per-field limits kept |
| test_sunday_h2_kirana.py (41 tests) | later-turn bundle, distributive quantities (8 language variants), revision after agreement, negatives, DB decision refresh |
| test_sunday_h2_meetings.py (27) | ratification, settling phrases, withdraw-and-replace, bare imperatives, Hindi/Telugu forms, five kinds kept apart, negatives |
| test_sunday_h2_reorder.py (5) | Insights, Ask and proactive purchase order give the same quantity, both businesses, against independent SQL |
| test_sunday_h2_reports.py (10) | report retry, backoff, dead-letter, partial writes, races, stale leases, original IST day |
| test_sunday_h2_multilingual.py (10) | 164 Hindi/Telugu questions vs their English twins; "kal" by tense; spelling and script variants; English unchanged |
| test_sunday_h2_qa.py (40) | independent QA: 413 over real HTTP, access-log redaction, address words never owners, English words stay English, 0031 upgrade and isolation, real worker processes |
| test_sunday_h2_integration.py | job errors as type and SQLSTATE; proposals and withdrawn decisions stored, shown, never decisions, memories or answers; reported speech, injected commands and casual remarks never decisions or tasks |
| test_sunday_h2_blind_eval.py | blind meetings, negotiations and 100 questions at their measured floors |
| e2e/h2-qa.spec.ts | meetings page: proposals, withdrawn decisions and ratified decisions with their evidence |

Stability fixes, without weakening any assertion: the live-audio provider-failure race (also failed on the base commit),
three timing guards now measured as best-of-N, the worker-restart test now running passes until its job is done
(reproduced with 12 stale leases), and the live-voice spec above.

### Synthetic evaluation, before (6d7e79d) and after

| Set | Before | After |
|---|---|---|
| Kirana fixtures (90) | 87/90 | 90/90 |
| **Blind negotiations (15)** | 6/15 | 15/15 |
| Held-out meetings, decisions P / R | 1.000 / 0.625 | 1.000 / 0.875 |
| Held-out meetings, actions P / R | 1.000 / 0.714 | 1.000 / 0.857 |
| **Blind meetings, decisions P / R** | 0.333 / 0.100 | 0.600 / 0.300 |
| **Blind meetings, actions P / R** | 1.000 / 0.724 | 1.000 / 0.931 |
| **Blind meetings, deadlines P / R** | 1.000 / 0.824 | 1.000 / 0.905 |
| Invented owners / deadlines, every set | 0 / 0 | 0 / 0 |
| **Blind questions (100), routed correctly** | 45/100 | 87/100 |

The blind sets were written by a separate author without reading the code, before this round's changes were merged.
They are still synthetic: none of these numbers is a real-world accuracy figure.

## B. Round 1: final local product completion (2026-11-16)

Final clean regression on the integrated commit `26ea0c1`, after all seven workstreams' changes were
merged and before this report was written. The working tree differed from that commit only by two new documentation files.
No code was changed while the regression ran.

Database: a throwaway `postgres:17` container on 127.0.0.1:54430, created for this run, with all 27 migrations applied
to an empty database and seeded with the CI demo data (the public `localdev` CI passwords). Speech: local faster-whisper
`tiny.en`. Sarvam: no key; every Sarvam test uses a mock. LLM: `none`, and LLM tests use a stub provider.

**Each row is a separate run. The counts are not added together.**

## 1. Final regression

| # | Suite | Command | Result |
|---|---|---|---|
| 1 | Migration integrity | `python scripts/check_migrations.py --against origin/main` | 27 checked, OK |
| 2 | Migrations on an empty database | `scripts/migrate.py` (via the agent DB script) | 27 applied (`ss_admin.schema_migrations` = 27) |
| 3 | Backend, all tests | `pytest apps/api/tests -q -p no:cacheprovider -rs` | **1597 passed, 0 failed, 46 skipped, 4 xfailed** (7 min 3 s) |
| 4 | Forecasting, ledger, simulation clock, pointed at the same database | `pytest test_forecasting.py test_ledger.py test_sim_clock_harness.py` with `TEST_DATABASE_URL`, `TEST_OWNER_DATABASE_URL`, `SIM_HARNESS_DATABASE_URL` | **33 passed** |
| 5 | Seed integrity, as the seeder role | `pytest test_seed_integrity.py` with `TEST_DATABASE_URL` (ss_seeder) | **33 passed** |
| 6 | Sunday web: lint | `npx next lint` | no warnings or errors |
| 7 | Sunday web: types | `npx tsc --noEmit` | exit 0 |
| 8 | Sunday web: unit | `npx vitest run` | **55 passed** (6 files) |
| 9 | Sunday web: production build | `npx next build` | compiled |
| 10 | Sunday browser tests (Playwright, production build, API with faster-whisper, real microphone path with synthesised WAVs) | `npx playwright test` | **29 passed** (2.4 min) |
| 11 | SecondSeat web: lint / types / unit / build (regression check) | same four commands in `apps/web` | clean / exit 0 / **57 passed** / compiled |

### Skipped tests (all 46 investigated)

The only group: four files whose default database address is `localhost:54330`, which is CI's database port.

| File | Skipped in run 3 |
|---|---|
| test_seed_integrity.py | 32 |
| test_ledger.py | 10 |
| test_forecasting.py | 3 |
| test_sim_clock_harness.py | 1 |

On this Windows machine, port 54330 sits inside an excluded port range (54246–54345), so Docker cannot bind to it.
GitHub CI runs its database on 54330, so these tests run there. Runs 4 and 5 point the same four files at the local test
database through their environment variables: every test in them passes (66 tests, which includes the 46 that skipped in
run 3). No other test is skipped.

### Expected failures (4, all strict, so an unexpected pass fails the run)

- Kirana fixtures en-16 (bundle price in a later turn), hi-17 ("aadha aadha kilo X aur Y"), en-17 (price correction after
  agreement without a correction word).
- Meeting eval m15: Telugu "Final ga" is ambiguous and deliberately not a decision cue.

## 2. What the suites cover

| Area | Main test files |
|---|---|
| Business logic, decisions, money, races, IST windows | test_sunday_backend_logic (new), test_sunday_api, test_sunday_actions, test_sunday_integrity, test_sunday_analytics |
| Tenant isolation and RLS | test_sunday_isolation, test_sunday_rls, test_sunday_qa_integration (new) |
| Kirana voice and negotiation | test_sunday_kirana_fixtures (90 fixtures, new), test_sunday_kirana_engine (new), test_sunday_kirana_pipeline (new), test_sunday_negotiation*, test_sunday_speaker, test_sunday_multilingual, test_sunday_voice_pipeline, test_sunday_sarvam, test_live_audio_unit |
| Meetings | test_sunday_meetings_eval (32 meetings, new), test_sunday_meetings_pipeline (new), test_sunday_meeting_extract, test_sunday_meetings_intel, test_sunday_meetings_live |
| Ask Sunday, memory, LLM grounding, injection | test_sunday_ai_regression (new), test_sunday_reasoning, test_sunday_llm, test_sunday_memory_engine, test_sunday_insights |
| Automation | test_sunday_automation_reliability (new; includes two OS worker processes), test_sunday_jobs, test_sunday_proactive, test_sunday_hardening |
| Security | test_sunday_qa_integration (new), test_config_redaction, security tests across the suite |
| Decision evidence timestamps | test_sunday_integration_evidence (new) |
| Browser | e2e: sunday, intelligence, live-voice, mic-denied, demo-recording, failure-modes, workflows (new, 6 tests) |

## 3. Earlier runs during the mission (for traceability, superseded by section 1)

| Run | Result |
|---|---|
| Backend workstream, full suite on its database | 1352 passed, 46 skipped |
| AI workstream, full suite | 1358 passed, 46 skipped |
| Kirana workstream, full suite | 1461 passed, **1 failed** (`test_live_audio_unit::test_provider_failure_discards_the_segment_and_stops_the_stream`, passed 3/3 alone), 46 skipped, 3 xfailed |
| Automation workstream, full suite | 1360 passed, **1 failed** (its own new test's isolation; fixed), 46 skipped |
| Meetings workstream, full suite | 1414 passed, 46 skipped, 3 xfailed |
| Frontend workstream, Playwright | baseline 22 passed 1 failed; after fixes 29 passed |
| QA on the integrated commit `1a52051`, before its fixes | 1582 passed, **1 failed** (data-dependent LLM grounding; fixed), 46 skipped, 4 xfailed; Playwright 23 passed, 1 failed, 1 skipped, 4 not run (fixed) |
| QA after its fixes | 1597 passed, 46 skipped, 4 xfailed; Playwright 29 passed |

The live-audio failure in the Kirana run did not reappear in the QA runs or the final regression. It is recorded here as
a possible timing flake under load, not as fixed.

## 4. What these results do not show

- Real-world accuracy (no real shop, meeting or participant).
- Live Sarvam or live LLM behaviour (mocks only).
- GitHub CI on this commit (not readable from this environment; see NEXT_EXECUTION_REPORT.md §4).
- Hosted behaviour (nothing deployed).
