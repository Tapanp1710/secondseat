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
