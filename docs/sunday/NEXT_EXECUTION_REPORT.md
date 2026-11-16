# Sunday: next execution report (blockers, environment, production readiness)

Date 2026-11-16 · Branch `hackathon/sunday-autonomous-build` · Statuses: VERIFIED · VERIFIED LOCALLY · BLOCKED ·
NOT TESTED · REQUIRES APPROVAL. Nothing was deployed, merged into `main`, paid for, or changed on any hosted service.

## 1. Branch and commit
| Item | Status | Evidence |
|---|---|---|
| Starting HEAD `347e32f`, equal to `origin/hackathon/sunday-autonomous-build`, clean tree | VERIFIED LOCALLY | `git rev-parse HEAD`, `git fetch`, `git status` at the start |
| Work of this mission | committed on top of `347e32f` | the commit that adds this report; `git log` |

## 2. Repository status vs. the reports
Phase 2 documents match the code (27 migration files, `/ask` fixes present, tools present). Discrepancies found and
corrected: the Supabase advice (D-14), the guide offering demo seeding on production without a guard (D-13).

## 3. Credential exposure remediation
| Item | Status | Finding |
|---|---|---|
| What was exposed | VERIFIED LOCALLY | part of the local `ss_api` password for `127.0.0.1:54400` (container `secondseat-db-alt`), printed by a settings validation error during Phase 2 debugging |
| Is it a secret | VERIFIED LOCALLY | **No.** The value (8 characters) is the repository's public local-development default: it appears verbatim in `.github/workflows/ci.yml`, `docker-compose.yml`, `.env.example`, `README.md` and test defaults, and in 14 commits since the start of the project. It protects only a database bound to 127.0.0.1. Search done without printing the value (counts and paths only) |
| Rotation | not needed for secrecy; optional | Roles are cluster-wide in that container, so a rotation affects every local database in it (`ss_final_v2` and any others) and every local `.env` pointing there. Procedure if wanted: `docker exec -it secondseat-db-alt psql -U postgres -c "\password ss_api"` (prompted, not echoed), then update `DATABASE_URL` in each local `.env` that uses port 54400; `ss_seeder` likewise with `SEED_DATABASE_URL`. Production never uses this value (Supabase generates its own) |
| Where it still appears | VERIFIED LOCALLY | committed files above (intended: public default); git-ignored `__pycache__` files; this session's Claude Code transcripts under `~/.claude/projects` (local, not deleted: they are the user's session history). Stale scratchpad copies were deleted |
| Root cause fixed | VERIFIED LOCALLY | D-12: `Settings` now uses `hide_input_in_errors=True`; a failing setting is named but its value is never printed. Regression test `test_config_redaction.py` fails on the old code, passes on the new. Background job errors were already redacted (`sunday/jobs.py` `_SECRETISH`) |

## 4. GitHub CI
| Item | Status | Detail |
|---|---|---|
| Actions runs for `347e32f` and this commit | **BLOCKED** | private repository; no `gh` CLI or token; reading Actions with the Windows-stored git credential was refused by this environment's permission policy (correctly: it is a credential); Chrome extension not connected. CI has **not** been verified |
| Workflow definitions | VERIFIED LOCALLY | `ci.yml` jobs: `api` (migration integrity, shim, 27 migrations, seeds, pytest), `web`, `sunday-web`, `secrets`; triggers on `hackathon/**`. `sunday-scheduler.yml` and `alert-scan.yml` are schedule/dispatch only and run only from `main` |
| CI-equivalent local run | VERIFIED LOCALLY | §8: the `api` job reproduced step by step on a fresh `postgres:17` container; `web` and `sunday-web` steps run; `secrets` checks inspected (no env files committed) |
| Reproducible workflow defects | none found | |

## 5. Infrastructure
| Service | Status | Finding (read-only checks) | Required action |
|---|---|---|---|
| Supabase | **BLOCKED / REQUIRES APPROVAL** | organisation "EarnByPrompt", plan **free**, active projects `wovenwhale-demo`, `callkaro-production`. Supabase docs: two free active projects **per user across all organisations** where the user is Owner/Admin; a new free organisation therefore does not help (Phase 2 advice corrected, D-14) | choose: A) new organisation on Pro, Sunday only (≈ $25/month); B) another person's account with spare free slots; C) another Postgres 17 (e.g. Neon free; unverified with this schema, trial migration first). Never `callkaro-production`; `wovenwhale-demo` not paused |
| Vercel | **REQUIRES APPROVAL** | connector signed in to team "vikramdevunuri6's projects" (`team_DZmk…`); no project named sunday or linked to `secondseat` | confirm this is the Sunday account, or connect the right one; project config: root `apps/sunday`, env `API_ORIGIN` only |
| Render | **BLOCKED** | Render connector not authenticated in this session | connect Render; Blueprint `deploy/render.sunday.yaml` (free plan, Singapore, autoDeploy off, health `/api/health`, secrets `sync:false`) |
| GitHub | **BLOCKED** | no API access here | secrets `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN`; workflow permissions are already `{}` (least privilege); scheduler needs `sunday-scheduler.yml` on `main` |

## 6. Sarvam
| Item | Status | Detail |
|---|---|---|
| Client vs current official docs | VERIFIED (documentation conformance) | endpoint, multipart, `api-subscription-key`, `saaras:v4` default, `mode` only for v3, `language_code`, 16 kHz mono PCM16 WAV, ≤ 30 s refused not truncated, response fields, error codes, retries on 429/5xx, timeouts (connect 5 s, read 20 s). Details: SARVAM.md "Re-check" |
| `scripts/sarvam_probe.py` | VERIFIED LOCALLY | uses the API's own client; key from the environment, never printed; invalid-key rejection check; accepts 8–48 kHz mono/stereo 16-bit WAV |
| Live request | **BLOCKED** | no `SARVAM_API_KEY`. Not verified live |
| Three-language procedure | ready | SARVAM.md "Live verification procedure" (record, `ffmpeg` to 16 kHz WAV, key via `Read-Host`, probe, keep `sarvam_live.json`) |
| Observation | open (Low, D-15) | linear resampling without low-pass filter; measure before changing |

## 7. Deployment readiness
DEPLOYMENT_APPROVAL_CHECKLIST.md (new). Summary:
| Area | Status |
|---|---|
| Environment variables (names, templates, `env_check.py`) | VERIFIED LOCALLY; production values NOT TESTED (none exist) |
| 27 migrations on an empty Postgres 17 + integrity check | VERIFIED LOCALLY (fresh container, twice) |
| Storage: Sunday stores audio-derived data in Postgres only; uploads are processed in memory (5 min / 25 MB limit) | VERIFIED LOCALLY |
| Backend ↔ frontend: same-origin `/api` rewrite via `API_ORIGIN` | VERIFIED LOCALLY (browser tests through the rewrite) |
| WebSocket authentication | not applicable: Sunday uses no WebSockets (cookie-authenticated HTTP chunk POSTs + long-polling, which Vercel rewrites carry) |
| Health checks `/api/health`, `/api/sunday/health/worker` | VERIFIED LOCALLY |
| Scheduler | configuration VERIFIED LOCALLY; running it REQUIRES APPROVAL (workflow on `main`) |
| Rollback | documented; NOT TESTED on hosted services |
| Tenant isolation | VERIFIED LOCALLY (isolation matrix, RLS, browser 2b/5); hosted NOT TESTED |
| No test data reaching production | VERIFIED LOCALLY: new guards (D-13) refuse non-local hosts in the test suite and `seed_sunday.py` |
| Production deployment | **REQUIRES APPROVAL** (not approved) |

## 8. Regression results (this mission, after all changes)
| Suite | Status | Result |
|---|---|---|
| Backend, CI-equivalent: fresh `postgres:17` container (`sunday-ci-emu`, port 54410, removed afterwards), shim, 27 migrations, all CI seeds, `pytest apps/api/tests` | VERIFIED LOCALLY | **1342 passed, 0 failed, 46 skipped** (5 min 48 s). An earlier run had 1 failure (`test_config_redaction`) because `config.py` was briefly reverted on disk by a stash check during that run; the test passes alone and in the clean re-run |
| Port-pinned files run against the same isolated DB (`test_forecasting`, `test_ledger`, `test_sim_clock_harness`, `test_seed_integrity`) | VERIFIED LOCALLY | 66 passed, 0 skipped |
| Browser (Playwright, 23 specs) against the isolated DB, API with local Whisper, web production build | VERIFIED LOCALLY | **23 passed**, incl. live microphone transcription (synthesized voices) resolving to ₹55 |
| `apps/sunday`: lint / tsc / Vitest / build | VERIFIED LOCALLY | clean / clean / 34 passed / built |
| `apps/web`: lint / tsc / Vitest / build | VERIFIED LOCALLY | clean / clean / 57 passed / built |
| Areas covered | | business intelligence, Ask Sunday, memory retrieval, tenant isolation, action approval, inventory, revenue, alerts, background jobs, security: their test modules are all in the backend run; browser tests cover negotiation → decision → stock/revenue → memory → ask, operations approval, cross-business denial |
| Fixture safety | VERIFIED LOCALLY | isolation fixture scoped to demo businesses and memory-ranking tests independent of DB history (Phase 2, D-06, D-10); the suite now refuses hosted databases (D-13); this run used a database no other process touched |

## 9. Real-world validation readiness
| Item | Status |
|---|---|
| Kirana protocol with complete measurable criteria: per-language incl. code-mixed; speaker ID (customer→shopkeeper 0, shopkeeper→customer ≤ 5%); price ≥ 90%; quantity ≥ 90%; product ≥ 95%; agreement recall ≥ 90%; false transactions 0; stock change without confirmation 0; duplicates 0; latency p95 transcript ≤ 3 s, card ≤ 6 s, confirm→stock ≤ 2 s | ready (thresholds proposed; owner confirms) |
| WovenWhale criteria: CER/WER baseline; wrong-speaker lines ≤ 15%; invented speakers 0; decisions P ≥ 90% / R ≥ 80%; actions P ≥ 85% / R ≥ 75%; owners/deadlines correct ≥ 90% and invented 0; traceability 100%; memory ≥ 80% | ready (proposed) |
| `validate_recordings.py` | VERIFIED LOCALLY (7 tests); measures WER/CER, speaker confusion, product/qty/price/state, extra agreed sales, latency; refuses sessions without consent |
| Real-world results | **NOT TESTED**: no consenting speakers or meetings. Nothing was recorded |

## 10. Outstanding blockers
B-01 database location (Supabase per-user free limit), B-02 Vercel account, B-03 Render/GitHub access (CI unreadable),
B-04 Sarvam key, owner approval for deployment and for the scheduler route, consenting participants.

## 11. Actions required from the owner
1. **CI**: open GitHub → Actions → branch `hackathon/sunday-autonomous-build`; record the result for the latest commit in
   DEPLOYMENT_APPROVAL_CHECKLIST.md A2. (Or connect the Chrome extension / a GitHub connector so it can be read here.)
2. **Database**: pick option A, B or C (FINAL_DEPLOYMENT_GUIDE.md §1). Any paid option needs your explicit approval.
3. **Vercel**: confirm "vikramdevunuri6's projects" is right, or connect the intended account.
4. **Render**: connect the account (claude.ai connector settings or `/mcp`), or create the Blueprint yourself.
5. **Sarvam**: create a key with a usage limit, run the SARVAM.md procedure on three of your own clips.
6. **Scheduler**: decide to merge `sunday-scheduler.yml` to `main` (one-file PR) or pay for always-on.
7. **Backups**: Pro plan, or a daily `pg_dump`.
8. Optional: rotate the local `ss_api` password (§3); not required.
9. Confirm the proposed acceptance thresholds; arrange consenting speakers and meetings.
10. Sign section F of DEPLOYMENT_APPROVAL_CHECKLIST.md.

## 12. Deployment authorisation
**Still gated. Not authorised.** No production deployment was attempted.
