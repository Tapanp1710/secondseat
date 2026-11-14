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
