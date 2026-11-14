# Test evidence

## Iteration 1 (branch feat/org-colleague, local only)
- **Database:** `colleague_dev`, local docker, built from main's migrations 0001–0007 + 0010, the Saanjh generator, demo users, ledger replay and `seed_people_work.py`.

| Suite | Result |
|---|---|
| Backend pytest (full) | **218 passed**, 0 failed, 0 skipped (main's 181 + 37 new in `test_permissions_workspace.py`) |
| New permission / workspace / integrity tests | 37 passed |
| Migration order with PR #6 (0008/0009) in both orders | OK; RLS on every table (scratch databases dropped) |
| Seed idempotency | 1st run: 163 journal entries; 2nd run: 0 |
| Web lint / tsc / Vitest | clean / clean / 18 passed |
| Web build | succeeds |
| Playwright (full suite, local API on colleague_dev) | **31 passed** (28 existing + 3 `/me`) |
| Production | not touched; nothing deployed |

## Iteration 2 (manager console and first authorised action; local)
| Suite | Result |
|---|---|
| Backend pytest (full, colleague_dev with 0011) | **229 passed**, 0 failed (218 + 11 in `test_team_console.py`) |
| Web lint / tsc / Vitest | clean / clean / 26 passed |
| Web build | succeeds |
| Playwright (full, re-run by the lead) | **34 passed** (31 + 3 `/team`) |

## Iteration 3 (meeting companion; local)
| Suite | Result |
|---|---|
| Backend pytest (full, colleague_dev with 0012) | **243 passed**, 0 failed (229 + 14 in `test_meetings.py`) |
| Web lint / tsc / Vitest | clean / clean / 40 passed |
| Web build | succeeds |
| Playwright (full, re-run by the lead) | **37 passed** (34 + 3 meetings) |

## Iteration 4 (cross-meeting memory, follow-through, prep; local)
| Suite | Result |
|---|---|
| Backend pytest (full, colleague_dev) | **247 passed** (243 + 4 new in `test_meetings.py`) |
| Web lint / tsc / Vitest | clean / clean / 40 passed |
| Web build | succeeds |
| Playwright (full) | **38 passed** (37 + 1 prep/follow-through) |

## Iteration 4: demo readiness and final regression (local plus CI)
| Suite | Command | Result |
|---|---|---|
| Backend pytest, fresh database (`ss_fresh_check_iter4c`, built by `build_local_demo_db.py`) | `DATABASE_URL=…/ss_fresh_check_iter4c python -m pytest apps/api/tests -q` | **264 passed** |
| Backend pytest, long-lived test database (`colleague_dev`) | `DATABASE_URL=…/colleague_dev python -m pytest apps/api/tests -q` | **264 passed** |
| New QA tests | `python -m pytest apps/api/tests/test_iter4_qa.py` | 16 passed |
| Meeting tests | `python -m pytest apps/api/tests/test_meetings.py` | 19 passed |
| Web lint / tsc / Vitest | `npm run lint`, `npx tsc --noEmit`, `npx vitest run` | clean / clean / **40 passed** |
| Web production build | `npm run build` | compiled successfully |
| Playwright (full) | `E2E_BASE_URL=http://localhost:3106 npx playwright test` | **39 passed** (test API with `LOGIN_RATE_LIMIT_PER_MINUTE=200`, local only) |
| Demo A–E (default rate limits) | `python scripts/demo_scenarios.py --out docs/autonomous/evidence/demo_run_N.json` | **64/64** on run 1 and run 2 |

**Intermittent-failure investigation:**
- Earlier Playwright failures were all 429s from `/api/auth/login`, caused by the 10/min default. That cause is deterministic; there
  was no product defect. With the limit raised on the local test API: 0 × 429 and 39/39.
- Another failure was a test of mine with a non-unique locator (`getByText('Approved scope')`); fixed with a heading-role locator.
- A third was a non-idempotent backend test: it approved a fixed request text, so the second run found it already in scope. Fixed with a unique text per run.

## Overnight final regression (current code at 55644d4)
| Suite | Result |
|---|---|
| Backend, fresh database `ss_fresh_check_overnight2` | **310 passed** |
| Backend, `colleague_dev` | **310 passed** |
| Web lint / tsc / Vitest / build | clean / clean / **44** / OK |
| Playwright | **39 passed** (local test API with a raised login limit only) |
| Demo A–E ×2 (default limits) | **64/64, 64/64** |
| Migration orders A/B/C + runner (disposable) | pass |
| CI | #52–#59 all completed successfully |
