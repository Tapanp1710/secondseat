# Sunday Phase 2: verification of the development state

Date 2026-11-16. Method: read the repository, git metadata and the documents listed below, then checked claims against
the code and by running it. Nothing here was taken from the earlier report without a check.

## Repository
| Item | Found |
|---|---|
| Branch | `hackathon/sunday-autonomous-build` |
| Latest commit at start | `fb6b8bf` (the previously reported final commit; it was still the latest) |
| Remote | `origin/hackathon/sunday-autonomous-build` = `fb6b8bf` (local and remote equal) |
| Working tree | clean |
| Documents | all nine requested files exist in `docs/sunday/` (FINAL_BUILD_REPORT, FINAL_BUILD_AUDIT, FINAL_ARCHITECTURE, FINAL_DEPLOYMENT_GUIDE, ENVIRONMENT_SETUP, FINAL_SECURITY_REVIEW, FINAL_CAPACITY_AND_COST_ANALYSIS, VALIDATION_READINESS_CHECKLIST, KNOWN_EXTERNAL_DEPENDENCIES) |
| Deployment configuration | `deploy/render.sunday.yaml` (separate `sunday-api` service, free plan, `autoDeploy: false`, secrets `sync:false`); `.github/workflows/ci.yml` (triggers on `hackathon/**`, includes `sunday-web`); `.github/workflows/sunday-scheduler.yml`; `apps/sunday` for Vercel (root directory) |
| Migrations | 27 files, numbered 0001–0030 (0008, 0009, 0023 absent); the runner applies `sorted(glob)` |

## Claims checked against the code
| Claim (source) | Check | Result |
|---|---|---|
| Every route the smoke test uses exists (FINAL_DEPLOYMENT_GUIDE §5) | grep of routers: `/health/worker`, `/live/provider/health`, `/b/{biz}/operations`, `/memories`, `/notifications`, `/ask`, `/analytics`, `/internal/scheduled`, `/live/usage` | all present |
| Worker health is unauthenticated but leaks nothing | `sunday_ops.worker_health`: counts and heartbeat age only, rate-limited | as documented |
| Cron endpoint is off without a token; token compared in constant time | `hmac.compare_digest`, 404 when unset | as documented |
| Sunday never sends anything externally | only outbound HTTP in `sunday/` is the LLM client; Sarvam client lives in `live/stt.py`; no mail/SMS/WhatsApp code | as documented |
| Development transcription adapter never runs in production | `get_provider` returns None for `dev_fixture` when `APP_ENV=production` | as documented |
| Sarvam REST contract (header `api-subscription-key`, multipart `file`, `model`, `language_code`; ≤30 s; silence refused; retries on 429/5xx) | `live/stt.py` SarvamProvider | as documented; **not live-verified** (no key) |
| Provider health never claims live verification | `verified_live` is hard-coded `False` | true, even after a success (D-07, enhancement) |
| "fresh database built from all 30 migrations" (FINAL_BUILD_REPORT) | file count | **inaccurate: 27 files** (D-01) |
| Scheduler can be started manually before merge (FINAL_DEPLOYMENT_GUIDE §4) | GitHub behaviour: scheduled and "Run workflow" only for workflow files on the default branch | **incorrect** (D-02); guide corrected |
| Unknown speaker never makes a sale executable | `negotiation._finalise`: decisive unknown turn → confidence ≤ 0.5 + uncertainty note; decisions always need a human confirm | as documented |
| `/ask` answers only from records and says what it doesn't know | controlled-business run (BUSINESS_INTELLIGENCE_VALIDATION.md) | mostly true; **two defects found and fixed** (D-03 false "nothing about to run out", D-04 misrouted "sell today") |

## Environment (Phase 2 of the mission)
`npm run env:check` / `python scripts/env_check.py` (prints no secret values):
| | Local `.env` | `.env.production.example` with `--production` |
|---|---|---|
| Database | configured (local, role `ss_api`) | **BLOCKED**: `DATABASE_URL` missing |
| Authentication | ready | **BLOCKED**: `JWT_SECRET` missing |
| Speech-to-text | local Whisper (English only) | **BLOCKED**: `LIVE_STT_PROVIDER=sarvam` but `SARVAM_API_KEY` missing |
| LLM | deterministic mode (none configured) | deterministic mode |
| Worker | inline | inline |
| Scheduled jobs endpoint | enabled (token set locally) | disabled until `SUNDAY_CRON_TOKEN` is set |

No Sarvam, LLM, Supabase, Render, Vercel or GitHub credential exists in any `.env*` or `.secrets/` file (checked by
pattern count only; no value was read out). Templates: every variable is derived from `Settings.model_fields` and
documented with purpose, source, required/optional status and scope in ENVIRONMENT_SETUP.md (unchanged; verified by
`test_env_files.py`). Demo mode: the `kirana` and `wovenwhale` businesses are synthetic and labelled `synthetic_demo`;
businesses created with `create_sunday_business.py` are labelled `live`.

## External accounts reachable from this session (read-only checks)
| Service | What was found | Consequence |
|---|---|---|
| Supabase (claude.ai connector) | organisation on the free plan with 2 active projects (`wovenwhale-demo`, `callkaro-production`); no Sunday or SecondSeat project | a new Sunday project likely cannot be created without pausing one or using another organisation/plan (B-01) |
| Vercel (claude.ai connector) | team "vikramdevunuri6's projects", 13 unrelated projects, no Sunday project; so pushes create no preview | owner must confirm the account (B-02) |
| Render | plugin and MCP not authenticated in this session | owner action (B-03) |
| GitHub | no `gh` CLI or token; repository private | CI runs cannot be read from here (B-03) |

## Verification runs in Phase 2
See PHASE_2_FINAL_REPORT.md for the final numbers (backend suite, web checks, harness tests, local smoke test,
controlled-business BI and action checks).
