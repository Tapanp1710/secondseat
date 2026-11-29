# Recovery log (final hardening round, 29 Nov 2026)

Every failure, stall or wrong result found during the round, what was preserved, and how it was recovered. No task needed
more than one recovery attempt; no completed work was restarted.

| # | What failed | Detected by | Preserved | Recovery | Result |
|---|---|---|---|---|---|
| 1 | Previous round stopped: C: at 0 MB | Coordinator (start of round) | Clean release `6287416`, all tags, demo volume | Owner freed space; work moved to a worktree on E: | Resumed |
| 2 | External media masters `E:\kaira-video`, `E:\kaira-qa` gone | Coordinator (storage check) | Repo MP4 intact | Repo MP4 declared the only master; docs corrected; v2 archived to `E:\kaira-media-archive` before v3 | Resolved |
| 3 | Test database build: role passwords not set (`build_local_demo_db.py` auth failure) | Coordinator | Partially built DB `kaira_r10` | Role passwords set, remaining seed steps run by hand | Resolved |
| 4 | `seed_sunday.py` hung connecting to `localhost` (IPv6 attempt against a 127.0.0.1-only port) | Coordinator (no DB session, 0 CPU) | — | Stopped that one process; re-ran against `127.0.0.1` | Resolved |
| 5 | Visitor provisioning violated a stock check (random history oversold Paneer) | New tests | — | Visitor shops now replay the local demo shop's deterministic history (same seed and draw order) | 21/21 tests |
| 6 | Full backend run started before the review fixes | Coordinator | — | Stopped and restarted on the final code | Restarted |
| 7 | Security suite hung 90 s+ per test (`TEST_OWNER_URL` etc. defaulting to `localhost:54330`, not running) | `faulthandler_timeout` stack dump | — | One env script for all test variables (`TEST_OWNER_URL`, `TEST_DATABASE_URL`, `TEST_OWNER_DATABASE_URL`, `SIM_HARNESS_DATABASE_URL`); `test_seed_integrity.py` run separately (it needs a plain seeder URL) | 115 passed. Note: `E:\kaira-r10-logs\sec-suites.log` was overwritten in place, so its first lines hold the recovered run ("115 passed") and its tail still holds leftover text from the stopped, hung run ("3 failed, 112 passed"); the recovered run is the result |
| 8 | Security reviewer: High R1 (existing production would get one shared sign-in bucket) + 3 Medium + 3 Low | Independent security reviewer | Commit `8d5439d` | Fixes in `ca1f22e`; R2 documented as open (needs hosting change) | Verified by tests |
| 9 | Test-stack Docker build failed: `.dockerignore` allow-list excluded the new scripts | Docker build | — | Allow-list updated (`542a57d`) | Healthy |
| 10 | Two shell heredoc edits rejected by the shell | Coordinator | — | Patch scripts written as files and run | Resolved |
| 11 | Full backend run (first): `test_env_files` failed: `.env.example` lacked `TRUSTED_PROXY_HOPS`, `ALLOWED_HOSTS` | Backend suite | — | Template updated (`a1b0ca3`) | 10 / 10 |
| 12 | Full backend run (first): `test_sunday_h2_reports` "one report job per business" failed: the new tests (and interrupted runs) had left 35 visitor shops in the test DB. Failed on the old release code too against that DB, which proved it was data, not code | Backend suite + baseline comparison | — | Cleanup by deletion rejected (append-only ledgers refuse DELETE, by design); the tests now add 3 shops per run (`a1b0ca3`); fresh test DB rebuilt | Full suite: 4139 passed, 1 known failure |
| 13 | Fresh test DB build ordering (role passwords need the migration that creates the roles; the Supabase shim must be applied per database) | Build log | — | `E:\kaira-r10-logs\build_testdb.sh` with the right order | Built |
