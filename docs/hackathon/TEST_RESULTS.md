# Test results (28–29 Nov 2026, local Windows 11 laptop)

Starting commit `c8fd446` (tag `r10-start-c8fd446`). The full suites ran on the release candidate `084a50d` (tag `r10-rc1-084a50d`); later changes and the re-checks run on them are listed at the end ("After rc1"). Synthetic data only. Nothing below was run against a hosted
service.

## Kaira web app (`apps/sunday`)

| Check | Result |
|---|---|
| ESLint (`next lint`) | No warnings or errors |
| TypeScript (`tsc --noEmit`) | Clean |
| Vitest | **176 / 176 passed** (15 files; new: `tests/voiceflow.test.ts`: workflow states, speech helpers, analytics labels) |
| Production build | Built inside the Docker image (`deploy/kaira/Dockerfile.web`, `npm run build`), clean-volume stack healthy |
| Playwright, full suite, dev stack | **45 passed, 1 skipped** (`live-voice.spec.ts` needs the dev-fixture speech provider, not configured here) |
| Playwright, new `e2e/r10-voice-ledger.spec.ts` against the Docker stack | **2 / 2 passed** |
| Mobile 390×844: dashboard, counter, ask | No horizontal overflow, no page errors |

What `e2e/r10-voice-ledger.spec.ts` proves, in a real browser against the real API and database:
labelled sample replay of a Hindi/Telugu code-mixed haggle → quantity correction understood (4 kg, not 3, not a ₹3
price) → proposed sale with evidence, stock unchanged → never-agreed onions cannot be confirmed without exact terms →
confirm → stock −4 kg and revenue +₹152 exactly → replaying the confirmation is refused and changes nothing → state
persists after reload → Hindi stock question answered from the records → change request through Ask refused →
today's briefing. Second test: a proposed sale rejected → stock unchanged.

## Backend (`apps/api`, pytest, fresh seeded Postgres 17)

Full suite, default configuration, fresh database seeded with the documented scripts (migrations, SecondSeat
simulation, demo accounts, Kirana / WovenWhale demo shops, prediction ledger replay), run alone on the machine:
**4117 passed, 1 failed, 50 skipped, 6 xfailed** (16 min). The one failure is the known baseline
`test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures`. No backend source file changed this round
(`git diff r10-start-c8fd446..HEAD -- apps/api` adds only the new test file).

Also: branding check OK, `scripts/check_migrations.py` 35 migrations OK, secret scan of this round's commits: no hits.

An earlier run on a database without the SecondSeat prediction ledger showed six extra failures in the SecondSeat
ledger / tournament tests ("Unknown prediction"); after `scripts/replay_predictions.py` populated the ledger all 34
tests in those files passed. This was an incomplete test database, not a code change.

New in this round: `tests/test_sunday_r10_spoken_counter.py`, **27 passed**. The four-line potato haggle with a quantity
correction and a counteroffer, in nine forms (Telugu script, Telugu romanised, Hindi Devanagari, Hindi romanised,
English, Telugu and Hindi with number words, Telugu and Hindi without punctuation), always gives exactly one agreed
sale of 4 kg at ₹38/kg = ₹152; without the shopkeeper's acceptance nothing is agreed; an unknown voice cannot accept.

## Docker

| Check | Result |
|---|---|
| `docker compose -f docker-compose.kaira.yml up --build` from a clean volume | Healthy in about 2.5–4 min (cached / uncached) |
| `setup` job | Migrations applied, role passwords set, 7 demo accounts, Kirana 30 products / 45 demo orders, WovenWhale 10 / 46 |
| `down` then `up` (volume kept) | Data unchanged (stock and order count identical); setup re-run is a no-op |
| Published ports | Only 3300 (web) |

## Performance (Docker stack via the web proxy, 10 rounds, this laptop; not a benchmark)

| Call | Median | p95 |
|---|---|---|
| Add a counter line (`POST …/utterances`, re-derives the negotiation) | 217 ms | 495 ms |
| End conversation (proposes sales) | 251 ms | 406 ms |
| Reject a decision | 197 ms | 312 ms |
| Ask "How much did I sell today?" | 171 ms | 352 ms |
| Ask "aloo ka stock kitna hai?" | 201 ms | 321 ms |
| Ask "ఏ సరుకులు తక్కువగా ఉన్నాయి?" | 150 ms | 299 ms |
| Dashboard summary | 123 ms | 398 ms |

Idle memory: web 102 MiB, API 113 MiB, database 66 MiB.

## Languages and input methods actually tested

| Input | How it was tested | Result |
|---|---|---|
| Telugu script, Hindi Devanagari, romanised Telugu / Hindi, English, code-mixed | Backend tests and API probes with the text a speech recogniser or a person would produce | Correct, see above |
| Typed / dictated text in the counter box | Browser tests (Playwright types into the same box the Speak button fills) | Works |
| **Browser speech recognition (Speak button)** | Unit-tested helpers only. **Not tested with a live microphone in this environment** (headless browsers have none) | Needs a person to try in Chrome / Edge before the demo |
| Wispr Flow dictation | **Not tested here** (OS-level app). It types into the focused box like a keyboard | Needs a person to try |
| Server-side live listening (Whisper tiny.en / Sarvam) | Unchanged from earlier rounds; off in Docker | — |

## Known failures and flakes

- `test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures`: the known baseline failure (a documented
  policy incompatibility since round 6.1); present on the starting commit; unchanged, not hidden.
- `test_sunday_r3_ai.py::test_malformed_model_replies_fall_back_to_the_deterministic_answer[what needs my attention
  today-oversized]` failed once while the browser suite ran on the same machine; it passed on its own (49/49 in that
  file) and in the clean run above. Treated as a load-related flake; no backend code changed this round.

## After rc1 (29 Nov 2026)

Web fixes (rupee figures in Ask, newest-first sales trend, voice-input fixes), the Docker port binding and `api.sh` port,
and the v2 video were made after rc1; see FINAL_VERIFICATION_REPORT.md. Re-checked on the final code: lint and type
check clean, Vitest 177/177, counter engine 40/40, Docker images rebuilt and healthy, new end-to-end spec 2/2 on the
Docker stack. No backend source changed after rc1, so the backend result above stands (not re-run: no disk for a new
test database).

## Final hardening round (29 Nov 2026, branch `r10-final-hardening`)

Release `r10-hardened-final`. **Release status: NOT READY — OWNER ACTIONS REMAIN** (overnight/OVERNIGHT_FINAL_REPORT.md). Full details: FINAL_VERIFICATION_REPORT.md (top section). Summary on the
final code:

| Suite | Result |
|---|---|
| Backend full suite, fresh Postgres 17 (migrations, SecondSeat seed, ledger replay, people/work and Kaira demo-shop seeds) | **4139 passed, 1 failed** (known `blind5` baseline), 19 skipped, 6 xfailed; `test_seed_integrity.py` 33 / 33 |
| New public-demo security tests | 24 / 24 (security suites together: 115 passed) |
| Web lint / types / Vitest | Clean / clean / 177 / 177 (no web code changed this round) |
| Playwright, all 46 tests, separate Docker test stack | **44 passed, 2 skipped, 0 failed** |
| `e2e/r10-voice-ledger.spec.ts` on the rebuilt retained demo | 2 / 2 |

Correction to an earlier statement in this file: the "dev stack" browser run used the faster-whisper server speech
model, not `dev_fixture` (overnight/TEST_ENV_NOTES.md). The final Docker test stack used `dev_fixture`, which returns
lines from a fixed synthetic script and is labelled "Simulated (development)"; no test asserts recognised words.
