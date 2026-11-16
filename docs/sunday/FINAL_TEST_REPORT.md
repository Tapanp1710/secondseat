# Sunday: final test report

Date 2026-11-16. Final clean regression on the integrated commit `26ea0c1`, after all seven workstreams' changes were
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
