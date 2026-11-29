# Final verification report (29 Nov 2026)

## Final hardening round (branch `r10-final-hardening`, from `6287416`)

Local only (not pushed, not deployed). Working copy: git worktree `E:\Kaira-R10-Hardening`, so the release history and
tags are shared with the original checkout, which is unchanged. Synthetic data only. Machine: Windows 11 laptop, 8 cores;
C: 15.5 GB free at the start of the round, 6.1 GB at the end (Docker's disk image on C: grew during the builds).
Release tag: `r10-hardened-final`. **Release status: NOT READY — OWNER ACTIONS REMAIN** (overnight/OVERNIGHT_FINAL_REPORT.md).

### What changed

| Change | Commits |
|---|---|
| Public-demo security: per-visitor isolated synthetic shops with their own logins (`scripts/provision_demo_visitors.py`, `retire_demo_visitors.py`); `KAIRA_PUBLIC_DEMO=1` setup without shared logins; public web build refuses a bundled demo login; proxy-aware client address (`TRUSTED_PROXY_HOPS`); per-address failed-attempt and all-attempt sign-in limits; production refuses insecure cookies and non-https origins; `ALLOWED_HOSTS`; timing equaliser for unknown accounts; `--forwarded-allow-ips='*'` removed from the Render blueprints | `8d5439d` |
| Independent-review follow-ups: bounded limiter, all forwarded headers joined and validated, unguessable visitor e-mails, owner-only login file, `TRUSTED_PROXY_HOPS=2` in both blueprints | `ca1f22e` |
| Docker build context allows the new scripts | `542a57d` |
| Documentation, deck (claims corrected, re-rendered), video v3 (segment 2 re-voiced), runbook, test-stack override, overnight records | `ab99b99` and the final documentation commit |

No web application code changed (`git diff 6287416..HEAD -- apps/sunday` is empty). No migration was added.

### Results on the final code

| Check | Result |
|---|---|
| New security tests (`tests/test_r10_public_demo_security.py`) | **24 / 24** (DB-free and DB-backed) |
| Security suites (new + `test_api_security`, `test_sunday_r3_security`, `test_sunday_h2_security`) | **115 passed** |
| Backend full suite (fresh Postgres 17 container `kaira-r10-testdb`, migrations + SecondSeat seed + prediction-ledger replay + people/work seed + Kaira demo-shop seed) | **4139 passed, 1 failed, 19 skipped, 6 xfailed** (11.7 min) + `test_seed_integrity.py` **33 / 33** (run separately with the seeder URL). The one failure is the known baseline `test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures` (unchanged since round 6.1; fixture and threshold untouched). A first run found two real problems, both fixed and re-run on a fresh database: `.env.example` lacked the two new settings (`test_env_files`), and the new tests left too many visitor shops behind for a test that counts businesses (`test_sunday_h2_reports`); see overnight/RECOVERY_LOG.md |
| Web lint / type check | Clean / clean |
| Web unit (Vitest) | **177 / 177** |
| Playwright, full suite, on a separate Docker test stack (`-p kaira-test`, port 3310, `LIVE_STT_PROVIDER=dev_fixture`, `LOGIN_ATTEMPTS_PER_MINUTE=300`, failure limits at defaults) | **44 passed, 2 skipped, 0 failed**; all 46 tests ran. Skipped: `demo-recording` (the demo WAV is not in the web image) and `live-voice` (needs a real server speech model). This replaces the earlier Docker result (29 passed / 5 failed / 2 skipped, with 10 tests not run because serial specs stop after a failure) |
| Retained demo rebuilt with the final code (volume kept), `e2e/r10-voice-ledger.spec.ts` | **2 / 2** |
| Public mode in Docker | Setup without shared logins; visitor shops provisioned from the image (login file mode 0600); visitor isolation through the web proxy (own shop only, others 404, wrong password 401); public web build with a demo login refused |
| Migrations check | 35 migrations OK |
| Branding check | OK |
| Secret scan of this round's diff | No hits (only synthetic test values and placeholders) |

### Still not verified

The official Round 2 requirements (dashboard); live microphone with the *Speak* button; Wispr Flow dictation; any
public deployment (PUBLIC_DEMO_NOT_READY). See overnight/OWNER_ACTIONS.md.

---

## Previous round (release `r10-submission-6287416`)

Branch `hackathon/sunday-autonomous-build`, local only (not pushed). Code release candidates: `r10-rc1-084a50d`
(full suites), `r10-rc2-c95041b`, `r10-final-f5ec393`; this round's changes are listed below; the release is tagged
`r10-submission-6287416`. Synthetic data only. Machine: Windows 11 laptop, 8 cores; C: nearly full (≈ 80 MB free), so no new
test database could be created safely this round.

## How this round was run

Eight parallel agents (read-only on code and hosting, writing only their own report) plus the coordinator, who made
every code change, ran the tests and committed:

| Agent | Output | Key result |
|---|---|---|
| competition | ROUND2_OFFICIAL_REQUIREMENTS.md, ROUND2_ALIGNMENT.md | Private statement / rubric / deliverables not public; dashboard needed. Public page: problem live 27 Nov, build due 29 Nov (no time of day / zone published), "build your answer by voice" with Wispr Flow |
| deploy | DEPLOYMENT_READINESS.md | Not deployed anywhere; a push only runs CI tests; Render not reachable; Vercel team has no Kaira project; Supabase free quota full (2 active projects); app needs no paid keys |
| product-qa | PRODUCT_QA.md | 0 critical, 2 major (Ask money shown in paise; analytics trend list showed the oldest days), 11 minor |
| voice | VOICE_TEST_REPORT.md | 37 checks with a simulated speech API: 28 passed, 6 failed (8 defects), 3 need real hardware |
| media | MEDIA_QA.md, HUMAN_NARRATION_SCRIPT.md, `.srt`, poster | MP4 identical to master; audio clipped (+1.3 dBTP); deck slides fit; two deck claims needed qualifiers |
| docker-qa | DOCKER_QA.md | Compose valid, health checks, non-root, no secrets in images; doc gaps only |
| security | SECURITY_RELEASE_AUDIT.md | No cross-tenant or unauthenticated access; CSRF, forged cookies, wrong versions refused; public-demo risks listed (shared owner login, shared login rate-limit bucket, dev settings) |
| judge-prep | JUDGE_PREPARATION.md | Claims register; Ask refusals were over-claimed in 4 places; 18 doc inconsistencies |

## Fixes made by the coordinator (after rc1)

| Fix | Files | Verified by |
|---|---|---|
| Ask figures in rupees, never "30,400 paise" (major) | `apps/sunday/lib/sunday.ts` (`formatFigure`) | unit test; Ask page on the rebuilt Docker stack shows only ₹ values |
| Analytics sales trend lists the newest 8 days, newest first (major) | `apps/sunday/components/AnalyticsPanel.tsx` | type check, lint; weekday pattern order unchanged |
| Suggested question no longer assumes a decline ("How did sales change this week?") | `lib/sunday.ts` | routes to `sales_change` (API probe) |
| Speech phrases joined with a space | `lib/speech.ts` | unit test (`नमस्ते जी`) |
| Editing the box while listening stops the microphone; later results cannot overwrite the edit | `components/VoiceLine.tsx` | code review (simulated-API harness in VOICE_TEST_REPORT) |
| One request at a time and one idempotency key per text on *Add* (no duplicate line on fast double clicks or retries) | `VoiceLine.tsx` | code review; server idempotency already tested |
| Ask microphone auto-asks only after a final result with no error | `components/MicButton.tsx` | code review |
| Ask page tells browsers without speech recognition to type or dictate | `MicButton.tsx` | code review |
| Friendly message when the microphone cannot start | `VoiceLine.tsx`, `MicButton.tsx` | code review |
| Docker web port bound to 127.0.0.1 only | `docker-compose.kaira.yml` | `docker ps`: `127.0.0.1:3300->3200` |
| API port from `$PORT` (default 8010) for hosting | `deploy/kaira/api.sh` | rebuilt image healthy |
| Narrated video v2: segment 6 no longer over-claims and says the question is typed; loudness-normalised (−16.1 LUFS, TP −1.4 dBFS) | `media/kaira-narrated-walkthrough.mp4`, `.srt`, `video/*` | ffprobe, ebur128, decode, silence-detect sync, frames |
| Docs: refusal guarantee restated as "Ask only reads", untested voice paths marked untested, exact accuracy figures, stale video text, Docker doc gaps, deck qualifiers | `docs/hackathon/*.md`, `deck/*` | judge-prep list C1–C18 applied (0 misses); deck re-rendered, no slide overflow |

Not changed (documented): spoken lines are still stored with origin `typed` (needs a migration; VOICE D8), Chrome ending a
session by itself drops the last interim words (D5), raw `CONVERSATION_ACTIVE` badge, demo WAV 404 in Docker, public-demo
hardening items (SECURITY F1–F6).

## Results on the final code

| Check | Result |
|---|---|
| Web lint / type check | Clean / clean |
| Web unit (Vitest) | **177 / 177** |
| Counter engine + spoken-form backend tests (DB-free) | **40 / 40** |
| Docker images rebuilt with the final code; stack healthy | db, api, web healthy; web on 127.0.0.1:3300 |
| New end-to-end spec on the rebuilt Docker stack | **2 / 2** (approve once: −4 kg / +₹152, replayed confirmation refused, reload persists, Ask reads the updated database; rejection leaves stock unchanged) |
| Full Playwright suite on the Docker stack | 29 passed, 5 failed, 2 skipped. 3 failures: login redirect while every test signs in through the one proxy (shared 10/min login bucket, SECURITY F2); 2 of them re-run alone: **2 / 2 passed**. 2 failures need the server live-STT provider, which is off in Docker (they passed on the dev stack, TEST_RESULTS.md). Classified as environment, not regressions; 10 of the 46 tests did not run in that run (serial specs stop after a failure). **Superseded:** the final hardening round ran all 46 on a separate test stack: 44 passed, 2 skipped, 0 failed |
| Full Playwright suite on the dev stack (rc1 + UI-contract fixes) | 45 passed, 1 skipped (TEST_RESULTS.md) |
| Backend full suite | Ran on rc1: 4117 passed, 1 known failure (`test_blind5_negotiations_no_more_failures`). **No backend source changed since** (`git diff r10-rc1-084a50d -- apps/api apps/web database scripts` is empty); not re-run this round (no disk for a new test database) |
| Secret scan (round-10 commits + working tree) | No hits (only documented placeholders and pattern names) |
| Branding check | OK |

## What is still not verified

Live microphone with the *Speak* button; Wispr Flow dictation; the official Round 2 requirements; any public deployment.
