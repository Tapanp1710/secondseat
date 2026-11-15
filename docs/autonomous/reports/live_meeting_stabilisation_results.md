# Live meeting intelligence: stabilisation, reliability and release-readiness

Branch `feat/live-meeting-intelligence` (local only, **not pushed**). Base `b69ec46` (PR #7 head). Starting point of this
phase: `55df800`; the three reported commits `281d59f`, `9abab19`, `55df800` were present and the tree was clean. Commits
added in this phase are listed in §10. No push, PR, merge, deploy, production query, production migration, configuration
change or paid service. PR #6 and PR #7 untouched. All databases used are local and disposable; none was reset or deleted.

## 1. Summary
- **The 9/10 browser failure is explained and fixed.** It was not in live capture. A slow page-load `GET /api/auth/me`
  (sent before signing in, answered 401) arrived after a successful sign-in and signed the user out again. The bug is in
  `AuthProvider` and predates this branch (PR #7 code). It is now reproduced deterministically and fixed (§2).
- **A second real reliability bug was found and fixed:** a closed tab or crashed browser held one of the server's two live
  capture slots for up to 60 s, blocking every organiser (§2.4).
- **All 12 review findings were re-verified against the code.** For each fix, the vulnerable behaviour was put back in a
  scratch copy and its regression test had to fail: 20 mutations, all caught (one only after the test was
  strengthened). Finding 4 can't be forced deterministically and is covered by an invariant test (§3).
- **Migration 0020** is additive and backward compatible: PR #7's own code and tests pass on a database with 0020. The new
  code fails without it, so 0020 must be applied before the code ships (§4).
- **Tests:** backend 363 passed, Vitest 57, lint/tsc/build clean, Playwright 45 passed with the development adapter, and
  real Whisper transcription of synthesized speech through the browser 3/3 (§5).
- **Not ready for production use.** It is ready for **external validation on real devices** with a local or
  dedicated-host API. The Render free instance cannot run live transcription (measured, §6). Real speech, real meetings
  and other browsers are still untested (§7).

## 2. Reliability investigation

### 2.1 Reproduction attempts
| Attempt | Runs | Result |
|---|---|---|
| Both servers killed and restarted before **every** run (`cold_loop.sh`), dev-adapter test | 10 | 10 passed |
| Same, while the full backend suite ran against the same database (the original failure's conditions) | 12 | 12 passed |
| After fixes: cold restart before every run, all 6 live + sign-in tests | 10 × 6 | 60 passed |

### 2.2 What the failing run actually did
The failing run's server log was kept (`api8010_dev2.log`). The test never created a meeting:
```
23:09:59,801  POST /api/auth/login   200  540 ms
23:09:59,905  GET  /api/auth/me      401  2123 ms   ← sent at page load, before signing in; answered after
23:10:00,422  GET  /api/auth/demo-accounts 200    ← the login page loaded again
(nothing until the next test at 23:10:23)
```
`AuthProvider` applied the late "not signed in" answer unconditionally (`.catch(() => setUser(null))`), so the app
signed the user out and returned to `/login`; the test then timed out waiting to be signed in.

**Why `/auth/me` took 2.1 s:** it was the fresh API process's first database connection. On this machine a new connection
to `localhost:54400` takes ≈ 2,060 ms against ≈ 28 ms to `127.0.0.1`. The workaround database container (see §9) listens
on 127.0.0.1 only, and Windows tries IPv6 `::1` first. That's why the race showed itself only once: just after a restart,
when the pool opened its first connection. The same artefact explains the two 2.08 s chunk uploads seen while measuring
(§6). The race is a real bug regardless: any slow network or slow first request triggers it.

### 2.3 Fix and deterministic test
- Fix (`components/AuthProvider.tsx`): a generation counter is bumped on sign-in and sign-out. A page-load `/me` answer is
  applied only if no sign-in or sign-out happened while it was in flight.
- Test (`e2e/auth-race.spec.ts`): the page-load `/me` is answered by the server **before** sign-in (401, asserted) and
  delivered to the page only **after** sign-in. Before the fix it **failed 3/3**; after, it **passes 5/5** and in every later
  run. (A first attempt that held the *request* instead passed on the broken code, because Chromium attached the new
  cookie when the held request was sent. That attempt was replaced, not counted.)

### 2.4 Second bug found: abandoned streams blocked capacity
While stabilising, a browser test hit `503 capacity` on Start. Closing a Playwright page, like closing a real tab, does
not run React cleanup, so the stream stayed `active` until the 60 s idle sweep. With `LIVE_MAX_STREAMS=2` server-wide, two
abandoned tabs blocked everyone for a minute.
- Fix (server, authoritative): capacity counts only streams that received audio in the last 10 s (`CAPACITY_STALE_S`).
- Fix (browser, best effort): `navigator.sendBeacon(.../stop)` on `pagehide`.
- Tests: `test_an_abandoned_stream_stops_holding_capacity_quickly` (mutation-checked), and the browser test "closing the
  tab mid-capture stops the stream on the server" (row becomes `stopped / organiser`).

### 2.5 Other areas inspected
| Area | Finding | Evidence |
|---|---|---|
| Server restart | Real process kill and restart: old stream → 409 `stream_lost`, row `stopped / server_restart`, the recorded statement survives, unfinished speech is neither invented nor duplicated, and a new capture starts | `test_live_restart.py` (spawns and kills uvicorn) |
| Browser on restart | The UI says "The server restarted. Start a new capture." and releases the microphone | browser test (409 `stream_lost` injected) |
| Stream ownership and cleanup | Takeover of the organiser's own stale stream; paused streams expire after 10 min; abandoned streams leave capacity after 10 s | unit + API tests, mutation-checked |
| Chunk sequence, duplicates, missing, far-ahead | Unchanged and green | unit + API tests |
| Pause/resume | The race (chunk reaching a paused server) is now deterministic in the browser test: the pause answer is held for 1.5 s. Fails 3/3 on the vulnerable code, passes 5/5 on the fix | `e2e/live.spec.ts` |
| Persistence and replay | A replayed segment key adds nothing; a restart keeps recorded statements | API tests |
| Fixture isolation | Live API tests stop all streams at teardown; the live files pass when run twice in one process | autouse fixture |
| DB transaction boundaries | Each segment is recorded in its own transaction on the worker's connection; the stream row is synced separately and never holds content | code reading; restart test |
| First-request latency | The STT model now loads at API startup in the background (first final was 3.1 s with lazy loading) | `test_the_stt_model_is_warmed…`; log line "live STT model loaded" |

## 3. Security review: all 12 findings rechecked against the code
Method: read each fix in the code, run its regression test, then **re-introduce the vulnerable behaviour in a scratch
copy** (`scratchpad/live/mutate.py`; the repository is never modified) and require the test to fail.

| # | Original issue | Fix (where) | Regression test | Mutation |
|---|---|---|---|---|
| 1 | Server-paused streams never ended and blocked capacity and restart | `streams.sweep` (paused > 10 min → stopped), `_live_count`, `service.start` takeover | `test_paused_streams_do_not_hold_capacity_and_expire`, `test_restarting_capture_replaces_…`, `test_an_abandoned_stream_…` | 4 mutations, all caught |
| 2 | Audio silently lost after pause/resume | `LiveCapture` send gate closed before pause; `upRef.current`; no teardown on `stream_paused`; uploader rebuilt with its state callback | browser: pause answer held 1.5 s; the mic must survive and new speech must arrive | caught (3/3 fail) |
| 3 | Far-ahead chunk → 422 forever | `streams.receive` accepts it and reports a gap | `test_a_chunk_far_ahead_is_accepted_…` | caught |
| 4 | `pending_jobs` changed outside the lock | `streams._work` decrements under `st.cond` | `test_job_accounting_returns_to_zero_under_concurrent_load` (8 threads) | **not forced**: a GIL-level race can't be made deterministic; the test checks the invariant |
| 5 | Unbounded transcription queue | `streams._enqueue` (≤ 6 finals, partials skipped, queued bytes counted) | `test_the_transcription_queue_is_bounded_…` | caught |
| 6 | Body read before size check | `routers/live.chunk` Content-Length check + capped read (413) | `test_only_the_organiser_can_capture_or_read_a_stream` | caught |
| 7 | Worker-initiated stops never synced or audited | `service.finished` hook | `test_a_provider_failure_stops_the_stream_and_is_recorded` | caught |
| 8 | New detections affect typed/import paths | kept as intended, documented | full regression suite (363) | n/a (decision) |
| 9 | Development-transcript captures unlabelled | `meetings.captures` returns `transcript_origin`; UI badge | `test_a_capture_owner_can_only_be_a_verified_…` | caught |
| 10 | Transcript text could reach logs | `streams._work` logs the exception type only | `test_worker_errors_never_log_transcript_text` | caught |
| 11a | Non-atomic capacity | `LiveManager.create` checks and registers under one lock | `test_capacity_is_atomic_under_concurrent_starts` | caught |
| 11b | Trigger weaker than its comment | trigger requires a verified internal participant of the meeting | DB `RaiseException` test | n/a (DB-level, tested directly) |
| 11c | Open-commitment match not scoped | `_matching_open_commitment` limited to the organiser's own meetings | `test_open_commitment_matching_only_uses_…` | caught |
| 11d | Long-poll held a DB connection | `routers/live.events` releases its connection before waiting | `test_the_events_long_poll_holds_no_database_connection` | caught |
| 12 | Weak tests | exact 409; direct `wall_at` test; real pause offset jump | as listed | the clock mutation is caught by the `wall_at` test |

Additional mutations, also caught:
- per-capture consent ignored;
- development adapter allowed in production;
- permission not re-checked per segment;
- speaker mapping across meetings;
- mapping to a claimed participant granting ownership. This one was **not caught at first**: the API can't create a
  claimed participant with an employee id. A test that inserts one directly now catches it.

Areas the request highlighted:
- **Cross-organisation isolation:** one organisation per database (unchanged, `test_single_tenant_boundary_…` passes). The
  stream registry is keyed by random UUIDs, and every call is checked against the stream's database row (meeting and
  organiser). Another meeting's or user's stream id gets 404. A true multi-tenant test isn't possible: there is no
  multi-tenant mode.
- **Verified identity and ownership:** mapping never changes identity status; the owner is set only for a verified internal
  participant (API and trigger). PR #7's reassignment tests pass unchanged.
- **Client, confidential and off modes; consent; untrusted transcripts; audit:** covered by the live API tests and
  re-run in the full suite. The audit allowlist test type-checks every live audit field (ids, enums, counters).
- **Provenance and retention:**
  - `transcript_origin` appears on transcript rows, insights and captures.
  - No `bytea` columns exist.
  - After streaming, no audio file was written on the host. The only `.wav` files are the test inputs.
  - `buffered_audio_bytes` returns to 0.

## 4. Migration 0020 assessment
| Check | Result |
|---|---|
| Schema | 2 new tables, 7 nullable columns on `meeting_utterances`, 2 on `meeting_insights`, 1 on `meeting_captures`; widened CHECKs (capture kinds, `room_decision` + `cooldown`); 1 trigger function |
| Foreign keys | 8 new, all indexed |
| RLS | on for both new tables; policies for `ss_api`/`ss_seeder` only; nothing granted to `anon`, `authenticated` or `public` |
| Grants | `ss_api`: SELECT/INSERT on the new tables; UPDATE on counters and state columns of `meeting_audio_streams` and on `meeting_captures.owner_employee_id`; no UPDATE or DELETE on mappings (immutable trigger as well) |
| Ownership constraint | the trigger allows an owner change only while proposed, and only to a verified internal participant of the meeting (tested at DB level) |
| Mapping restriction | **not** enforced in the DB: a mapping's participant and statement could belong to different meetings if inserted directly. The API enforces it (404, tested, mutation-checked). Recorded as a known limit |
| Empty database | 0001→0020 applies; RLS 53/53 (`ss_stab_fresh`) |
| Seeded database | applies on a copy of the seeded `ss_pr_check2`; backend suite 363 passed on it |
| PR #6 ordering | 0020 on order B (0008/0009 first) and order C (late 0008/0009): both apply; schemas identical apart from pg_dump's random restrict token; RLS 61/61 |
| Old code on new schema | **PR #7's code and tests on a database with 0020: 279 passed, 0 failed** (all of its 312 except the 33 seed-integrity tests, which use a different database). 0020 is backward compatible |
| New code on old schema | fails: every statement insert raises `UndefinedColumn: transcript_origin` (16 of 20 meeting tests fail) |
| Numbering | `check_migrations.py --against origin/main --against origin/feat/wovenwhale-synthetic-env`: OK (18 migrations) |

**Required rollout sequence** (after PR #7 and its own migration gates):
1. Back up / snapshot.
2. Apply 0020; old code keeps working.
3. Merge or deploy the code; merging auto-deploys.
4. Keep `LIVE_STT_PROVIDER=none` in production until a transcription host is approved.

Rolling back the code alone is safe. 0020 has no down script.

## 5. Complete test results (final code)
| Suite | Result | Kind |
|---|---|---|
| Backend `pytest`, all files except seed integrity (`ss_live_dev2`, via 127.0.0.1) | **330 passed, 0 failed, 0 skipped** (2 min 19 s) | unit + integration |
| Seed integrity (`ss_seeder`) | **33 passed** | integration |
| of which live: unit / API integration / real process restart | 25 / 25 / 1 | |
| PR #7 code + tests on a DB with 0020 | 279 passed | compatibility |
| Vitest | **57 passed** | unit |
| `tsc --noEmit`, `next lint`, `next build` | clean, clean, compiled | static |
| Playwright full suite, development adapter | **45 passed, 1 skipped** (PR #7's 39 + 5 live + 1 sign-in race; skip = real-STT test) | browser, **mock transcription** |
| Playwright live, real local Whisper (tiny.en), synthesized speech through the fake microphone | **real-STT test 3/3 passed** (+ fail-closed 3/3; 12 dev-only skipped) | browser, **real speech recognition of synthesized audio** |
| Cold-start loop (restart before each run), all live + sign-in tests | **60/60** | browser, mock transcription |
| Mutation checks | 20 of 20 caught (1 after strengthening its test) | test-quality |

Real recognition output (final run, tiny.en, synthesized speech):
- "The warehouse stock confirmation is done." (0.92)
- "I will send coastal the revised pick list by Friday." (0.82)
- "The label..." (0.54): the test pressed Stop mid-sentence, so only part of the sentence was transcribed.

Mock vs real: every `dev_fixture` transcript is scripted text, NOT recognised from audio, and is labelled as such. Only
the real-STT runs and `perf.py` exercised speech recognition, and only on Windows SAPI synthesized speech.

## 6. Performance and resources (measured)
Host: i5-1135G7 (4C/8T), no GPU, 11.7 GB RAM. API with `LIVE_STT_PROVIDER=faster_whisper`, tiny.en, 2 threads. Speech is
sent at real-time pace in 500 ms chunks by `perf.py`; the API process's working set and CPU are sampled every 0.5 s.

| Measure | 1 stream (42.5 s) | 2 concurrent (2 × 42.5 s) | 1 stream, 5 min (297 s) |
|---|---|---|---|
| API working set | 91 MB idle → max 274 MB → 209 MB after | max 279 MB | 208 → max 279 → 209 MB (flat over 5 min) |
| Process peak working set | 284 MB | 284 MB | 284 MB |
| API CPU (average cores) | 0.54 | 0.98 | 0.49 |
| STT per sentence p50 / max | 419 / 437 ms | 733 / 963 ms | 377 / 606 ms |
| End of speech → final at client, p50 / max | 0.99 / 3.09 s (first sentence: lazy model load, since fixed) | 1.41 / 1.81 s | 0.93 / 1.96 s |
| Chunk POST (client) p50 / p95 | 16.4 / 19.2 ms | 16.7–20.0 / 25–26 ms | 18.7 / 24.4 ms |
| 3rd concurrent stream | n/a | refused, 503 `capacity` | n/a |

- **Audio held in memory:** ≤ 16 × 64 KB held chunks, ≤ 15 s per segment (480 KB) and ≤ 6 queued jobs, all released after
  transcription; `buffered_audio_bytes` is 0 after stop. Retention lasts from capture until the segment is transcribed,
  typically under 2 s after the end of speech.
- **Upload outliers:** two chunk POSTs took 2.08 s, the time of opening a new database connection via `localhost` on this
  host. This is an environment artefact; in production the pool connects to a remote host. The browser's 30 s backlog
  absorbs such stalls.
- **Render free instance** (512 MB RAM, 0.1 CPU; build installs `requirements.txt` only):
  - Memory: the 284 MB peak would fit, with little headroom.
  - CPU: one real-time stream needs ≈ 0.5 core on average and ≈ 1.9 while decoding, about 5× what the instance has.
    Transcription would fall further behind every minute, and the bounded queue would discard speech.
  - **Not viable.** No attempt was made to work around it, and no paid plan was activated.
  - Production stays `LIVE_STT_PROVIDER=none` unless the owner approves a host. Recommended: ≥ 2 dedicated cores and
    ≥ 1 GB RAM for 1 stream, ≥ 4 cores for 2.

## 7. Real-world validation gaps
None of the following has been done. The plan, with what needs a real device (D), a human (H), a meeting account (M) or
network control (N), is in `docs/LIVE_MEETING_VALIDATION_CHECKLIST.md`:
- real microphone, real human speech (H, D);
- several people on one microphone (H, D);
- Google Meet tab capture in Chrome and Edge, and Zoom/Teams web (D, M);
- network loss of 5 s, 45 s and over 60 s, and an API restart (N);
- pause/resume with real speech;
- a one-hour meeting with memory sampling (H, D);
- Firefox, Safari, Chrome Android, Safari iOS (D);
- unknown speakers and organiser correction (H);
- client, confidential and off modes, and spoken prompt injection, with real speech (H).

## 8. Remaining risks
1. **Speech quality is unproven on real voices:** accents, noise, crosstalk, Whisper hallucination on noise, energy-VAD
   splits. Synthesized speech is far cleaner than a real meeting.
2. **No diarisation:** a shared microphone or tab is one "Unknown speaker" until the organiser maps statements.
3. **Single-process stream registry:** a restart loses in-flight audio (tested, reported to the user); multiple API workers
   would need sticky routing.
4. **The mapping-session consistency** is enforced by the API only, not the database.
5. **The development adapter** is blocked only by `APP_ENV=production`. A non-production deployment with
   `LIVE_STT_PROVIDER=dev_fixture` would run it, labelled in the UI.
6. **Transcription host:** none approved. Production must stay `none`.
7. **PR #7 dependency** and its production-migration gates still apply. 0020 must precede the code.
8. **Detectors** are keyword-based (questions, blockers, follow-ups, commitment changes) and inherit the analyser's limits.
9. **Browser tests use Chromium's fake device.** Real `getUserMedia` / `getDisplayMedia` behaviour differs by browser and
   operating system.

## 9. Environment notes
- The original `secondseat-db-1` container can't bind port 54330 (Windows reserved 54246–54345 after a restart). The
  workaround container `secondseat-db-alt` uses the **same data volume** on `127.0.0.1:54400`; both are intact. Its
  127.0.0.1-only binding causes the 2 s IPv6 delay for `localhost` connections. Final runs used `127.0.0.1`.
- New disposable databases this phase: `ss_mig_old_code`, `ss_mig_no0020`, `ss_stab_fresh`, `ss_stab_order_b`,
  `ss_stab_order_c`. Nothing was reset or deleted.
- Local servers I started have been stopped. Port 3100 was never touched.

## 10. Commits in this phase
| Commit | Change |
|---|---|
| `882e797` | Fix sign-in race (stale `/auth/me` 401 after sign-in) + deterministic test |
| `d592038` | Abandoned streams no longer block capacity; pagehide stop beacon; real restart test; tab-close and restart browser tests |
| `82e0b20` | Regression tests for every review fix (mutation-checked); pause-race browser test; validation checklist |
| `b3ba6f4` | STT model warm-up at startup; `overflow` counter typed |
| (this report) | Documentation corrections from measured evidence; this report |

## 11. Release-readiness conclusion
- **Reliable and secure enough for external validation:** a local or dedicated-host API, real devices, real people,
  synthetic data. The deterministic suites are green, the one unexplained failure has a root cause and a fix, and every
  security fix is backed by a test shown to fail on the vulnerable code.
- **Not ready for production:**
  - nothing has run on real speech or real meetings;
  - no transcription host is approved (the free instance is measured as insufficient);
  - PR #7 and migrations 0010–0020 aren't in production.
- **Next owner decisions:**
  1. Run the validation checklist.
  2. Choose a transcription host.
  3. Then decide on pushing this branch, which triggers a Vercel preview build.
