# Live meeting intelligence: results

Branch `feat/live-meeting-intelligence`, created from PR #7's head `b69ec46` (verified: local and remote `feat/org-colleague`
and PR #7 all at `b69ec46`). **This branch depends on PR #7** and can only be integrated after it. No PR has been opened.
PR #7, PR #6, `main` and production are untouched: no merge, no deploy, no production query or migration, no paid service.

Design, browser limits and measurements: `docs/LIVE_MEETING_ARCHITECTURE.md`. Contract: `docs/API_CONTRACT.md`
("Live meeting audio"). Security: `docs/SECURITY.md` ("Live meeting audio").

## 1. What was implemented

| Capability | Where |
|---|---|
| Audio ingestion: start, pause, resume, stop; ordered chunks; duplicate, out-of-order and lost-chunk handling; reconnection and resync; bounded memory; memory-only audio | `apps/api/secondseat/live/streams.py`, `routers/live.py` |
| Server-side consent and permission checks (fail closed), per-segment permission re-check, takeover of the organiser's own stale stream | `live/service.py` |
| Energy-VAD segmentation with partials and finals on the audio timeline | `live/audio.py` |
| Transcription provider interface: `none` (default), local `faster_whisper` (optional `requirements-stt.txt`), `dev_fixture` (development only, refused in production, labelled everywhere) | `live/stt.py` |
| Speaker attribution: unknown by default, declared personal microphone (0.80), organiser-confirmed mapping (append-only), never display names or voice | `live/service.py`, `services/meetings.map_speaker`, migration 0020 trigger |
| Live organisational reasoning through the existing analyser, plus: questions put to the organiser (with record-backed suggested answer), blockers, follow-ups, changes to earlier commitments, client requests from unattributed voices in client meetings | `services/meetings.analyse` |
| Selective intervention: `surface` (room, private alert, private quiet), `epistemic_status`, 30 s room-correction cooldown in live meetings, repeats kept quiet | `services/meetings.surface`, `epistemic` |
| Memory and follow-through: proposed captures only (organiser confirms), within-meeting dedupe, open-commitment match as a private note, commitment change recorded and never applied | `add_utterance`, `decide_capture` |
| Temporal provenance: event time from the audio timeline on the database clock; audio offsets, STT confidence, language, origin, stream id on every live statement | `event_time(wall_at=)`, migration 0020 |
| Frontend live capture: source choice (mic or a chosen tab), speaker policy, explicit consent, capture indicator and level meter, pause/resume/stop, connection, error and stop-reason states, live transcript with partials, private alerts, intervention history, origin, epistemic and surface labels, "who said this?" mapping | `components/LiveCapture.tsx`, `lib/liveAudio.ts`, `components/Meetings.tsx` |
| Migration 0020 (additive): `meeting_audio_streams`, `meeting_speaker_mappings`, provenance columns, capture kinds, owner trigger, grants and RLS | `database/migrations/0020_live_meeting_audio.sql` |

### Behaviour changes to existing (PR #7) paths, intended
- Typed and imported statements now also get the new detections (questions to the organiser, blockers, follow-ups,
  commitment changes) and `epistemic_status`/`surface`. All are private proposals or notes.
- The same capture is not proposed twice in one meeting (same kind, ≥ 80 % word overlap, same due date for commitments).
- In a client meeting, a typed statement with no participant can raise a client-request proposal (it may be the client).
- `event_time` compares database time with database time (previously the API host's clock against the database's
  `started_at`, which could fail by the clock skew right after a meeting started).

## 2. What was actually tested

| Level | What | Result |
|---|---|---|
| **Unit** (no DB) | segmenter, chunk ordering, duplicates, gaps, far-ahead resync, reconnection, pause/resume timeline jump, retention after stop, retry once, provider failure, bounded queue, paused-stream expiry and capacity, worker finish hook, dev provider labels, production refusal | `test_live_audio_unit.py`: **20 passed** |
| **Integration** (API + Postgres) | consent, off and ended meetings, provider unavailable, lifecycle and counters, out-of-order and duplicate chunks over HTTP, lost server stream, organiser-only access and 404 probing, oversized and wrong-type chunks, access revoked mid-meeting, unknown speakers and mapping (claimed vs verified), DB trigger on capture owner, declared microphone, internal room check and cooldown, client privacy, confidential, prompt injection, questions to the organiser, dedupe, blockers and follow-ups, replay idempotency, temporal provenance (including a direct `wall_at` test), meeting end stops capture, no stored audio, no transcript text in audit, grants, stale-stream takeover, provider failure recorded | `test_live_meeting.py`: **21 passed**; the live test files also pass when run twice in one process |
| **Backend, full suite** | everything, on fresh-from-template `ss_live_dev2` with 0020 | see §7 |
| **Web unit** | resampling, PCM16, chunk assembly and pause timeline, uploader order, retry, backlog bound, terminal handling, labels, start blocker | Vitest **57 passed** (13 new) |
| **Browser** (Chromium, Playwright) | development adapter: consent gate, capture indicator, live transcript, pause, resume with new speech captured after resume, stop, transcript provenance, speaker mapping, confirmation; fail closed without STT; tab share without audio refused | dev-adapter test **9 of 10 runs passed**. The 1 failure was later explained and fixed: a stale sign-in race, not live capture (see `live_meeting_stabilisation_results.md` §2); the other two tests passed every run |
| **Browser + real STT** | Windows SAPI-synthesized speech WAV → Chromium fake microphone → AudioWorklet → resampler → uploader → API → segmenter → local faster-whisper tiny.en → analyser (task-record correction raised) | **passed in all 4 runs** (three separate API processes) |
| **Physical device** | real microphone, real people, real meeting, other browsers, mobile | **not done** |

Real transcription output (browser path, tiny.en): "The warehouse stock confirmation is done." (0.91), "I will send coastal
the revised pick list by Friday." (0.82), "The label printing is blocked until the artwork is approved." (0.96). One run
lost a leading "The" because Chromium's fake device started playing before capture began.

## 3. Mocked or development-only
- `dev_fixture` transcripts come from a fixed script, not from audio. They are stored as `transcript_origin = 'dev_fixture'`
  and labelled in the transcript, live panel, insights and captures. The provider is refused when `APP_ENV=production`.
- All test audio is synthetic: tone bursts (unit and integration), a speech-like harmonic signal (dev-adapter browser test)
  and Windows SAPI synthesized speech (real-STT runs). No human voice was recorded.
- The tab-audio browser test fakes `getDisplayMedia` (a video-only share) to check refusal; real tab capture was not exercised.

## 4. Browser limitations (see architecture doc §2)
- Microphone: any modern browser on HTTPS. It hears whoever is near it, so speakers stay unknown unless declared.
- Tab audio: Chrome/Edge desktop only, the user picks the tab and ticks "Share tab audio". Not Firefox, Safari or mobile.
- System audio or other applications: impossible from a web page. Meeting-platform media APIs: blocked (Developer
  Preview or enrolment) or paid. Not built.
- WebSockets are not used: the same-origin Vercel/Next rewrite that carries the session cookie does not proxy them.

## 5. Real-device validation still required
1. A real microphone and real speakers: accents, room noise, crosstalk, VAD thresholds, Whisper accuracy and hallucination
   on noise.
2. Real tab capture of a Google Meet / Zoom / Teams web tab in Chrome and Edge.
3. Network loss on a real connection (Wi-Fi drop) and a long meeting (memory over an hour).
4. Safari and Firefox microphone behaviour; mobile is expected to be microphone-only.
5. A host to run `faster_whisper`: the Render free instance (512 MB, shared CPU) is not suitable.

## 6. Security review
An independent reviewer read the full diff (read-only, no access to my conclusions). It confirmed the 404 path, fail-closed
start, per-segment re-check, injection handling, client/confidential privacy, migration grants and RLS. Its 12 findings, all
verified against the code and all addressed:

| # | Sev | Finding | Fix | Test |
|---|---|---|---|---|
| 1 | High | Server-paused streams never ended and blocked capture (capacity, `already_capturing`) | paused streams expire after 10 min; capacity counts active only; restart replaces own stale stream | `test_paused_streams_do_not_hold_capacity_and_expire`, `test_restarting_capture_replaces_…` |
| 2 | High | UI: after pause/resume the old uploader kept receiving audio (silent loss) | `upRef.current`, send gate closed before pause, no teardown on `stream_paused` | browser: new speech captured after resume |
| 3 | Med | Far-ahead chunk → 422 forever after a long outage | accepted, earlier chunks reported lost | `test_a_chunk_far_ahead_is_accepted_…` |
| 4 | Med | `pending_jobs` decremented outside the lock | moved under the lock | existing idle tests |
| 5 | Med | Unbounded transcription queue | ≤ 6 finals, partials skipped, queued bytes counted | `test_the_transcription_queue_is_bounded_…` |
| 6 | Med | Body read before size check | Content-Length check + capped read, 413 | API test |
| 7 | Med | Worker-initiated stops never synced or audited | finish hook syncs the row and audits the reason | `test_a_provider_failure_stops_the_stream_and_is_recorded` |
| 8 | Med | New detections also affect typed/import paths | kept and documented as intended (§1) | existing suites pass |
| 9 | Low | Dev-transcript captures unlabelled | `transcript_origin` on captures, UI badge | capture test |
| 10 | Low | Worker exceptions could log SQL parameters (transcript text) | logged by type only | n/a |
| 11 | Low | Non-atomic capacity check; trigger weaker than its comment; open-commitment match without permission scoping; long-poll held a DB connection | atomic registration; trigger requires a verified internal participant of the meeting; match limited to the organiser's own meetings; long-poll releases its connection | trigger test |
| 12 | Low | Weak tests (resume 200-or-409; conditional temporal branch; no real pause jump) | exact 409; direct `wall_at` test; pause offsets jump | as listed |

Also found and fixed during testing: the host-vs-database clock comparison (§1), an audit-allowlist test that the new
audit keys broke (allowlist extended for ids, enums and counts, and their values now type-checked).

## 7. Performance measurements
See architecture doc §5. Summary: 500 ms chunks (16 KB, 2 requests/s, ≈ 256 kbit/s); chunk POST server time p50 21 ms,
p95 37 ms; tiny.en real-time factor 0.29, ≈ 0.58 s per segment, peak RSS 235 MB, ~1.9 cores while decoding; base.en
0.54 / ≈ 1.0 s / 345 MB. Speech end to on-screen final ≈ 1.5–3 s. HTTP header overhead per chunk is an estimate (~4–6 %),
not measured. WebSocket overhead was not measured because WebSockets are not used.

## 8. Test results (final run)
All on the final code, local Postgres 17 (`ss_live_dev2`, port 54400), 15 Nov 2026:

| Suite | Result |
|---|---|
| Backend `pytest` (all files except seed integrity) | **320 passed, 0 failed, 0 skipped** (7 min 44 s) |
| Seed integrity (`ss_seeder`) | **33 passed** |
| Total backend | **353 passed** = PR #7's 312 + 41 new live tests |
| Live meeting + audit + meeting/temporal/discrepancy/room/iter4 subset | 111 passed |
| Web: `tsc --noEmit`, `next lint`, `next build` | clean, clean, compiled |
| Vitest | **57 passed** (44 existing + 13 new) |
| Playwright `e2e/live.spec.ts`, dev adapter API | 3 passed + real-STT test skipped, ×3 repeats: **9 passed, 3 skipped** |
| Playwright `e2e/live.spec.ts`, real faster-whisper API | real-STT test and fail-closed test passed; dev-only tests skipped |
| Migrations | 0001→0020 on an empty DB: OK, RLS 53/53; 0020 on seeded data: OK; 0020 on PR #6 orders B and C: identical schemas, RLS 61/61; `check_migrations.py --against origin/main --against origin/feat/wovenwhale-synthetic-env`: OK (18 migrations) |

| Playwright, full suite (dev adapter API, login rate limit raised to 200/min on the local test server only) | **42 passed, 1 skipped** (PR #7's 39 + 3 live; the skip is the real-STT test) |

## 9. Environment notes
- After a machine restart Windows reserved ports 54246–54345, so the original `secondseat-db-1` container (port 54330) cannot
  start. I did not change Windows networking. A second container, `secondseat-db-alt`, uses the **same data volume** on
  `127.0.0.1:54400`. The original container and every database are intact. To return to normal: stop `secondseat-db-alt`,
  then start `secondseat-db-1` once 54330 is free again (or after `net stop winnat && net start winnat`, as an administrator).
- Tests that default to port 54330 were pointed at 54400 with their existing env overrides.
- New throwaway databases: `ss_live_dev` (first 0020 draft), `ss_live_dev2` (final 0020), `ss_live_fresh` (0001→0020 on an
  empty database), `ss_live_rehearsal_b/_c` (runner attempt; nothing applied), `ss_live_rehearsal2_b/_c` (0020 on PR #6
  orders B and C: identical schemas apart from pg_dump's random restrict token; RLS 61/61). No database was reset or deleted.
- `faster-whisper==1.2.1` was installed into the local venv only; the tiny.en and base.en models are cached under the user's
  Hugging Face cache. Nothing paid was used.

## 10. Remaining blockers and owner decisions
1. PR #7 must be merged first (with its own production-migration gates). Then 0020 needs the same treatment: backup,
   separate approval, apply before merging (merging auto-deploys).
2. Choose where live STT runs (not the Render free plan). Production default stays `LIVE_STT_PROVIDER=none`.
3. Physical-device validation (§5).
4. Optional later: a meeting-platform integration (blocked/paid today), diarisation (not attempted), a WebSocket transport if
   the API gets its own origin with a token scheme.
