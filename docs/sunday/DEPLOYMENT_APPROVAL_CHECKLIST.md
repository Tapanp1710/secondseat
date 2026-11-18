# Kaira: deployment approval checklist

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Production deployment happens only after the owner signs section F. Every line says who closes it and how it is
verified. Status as of 2026-11-16 (next execution mission); the procedure itself is FINAL_DEPLOYMENT_GUIDE.md.

Statuses: VERIFIED · VERIFIED LOCALLY · BLOCKED · NOT TESTED · REQUIRES APPROVAL.

## A. Code and CI
| # | Check | Status | Evidence / how to close |
|---|---|---|---|
| A1 | Branch head is the commit being deployed | VERIFIED LOCALLY | `git rev-parse HEAD` equals `origin/hackathon/sunday-autonomous-build` (NEXT_EXECUTION_REPORT.md §1) |
| A2 | GitHub CI green on that commit (api, web, sunday-web, secrets jobs) | BLOCKED | not readable from this environment; owner opens GitHub → Actions and records the run URL here |
| A3 | Backend suite on an isolated database (CI-equivalent) | VERIFIED LOCALLY | NEXT_EXECUTION_REPORT.md §8 |
| A4 | Web lint, type-check, unit tests, build | VERIFIED LOCALLY | NEXT_EXECUTION_REPORT.md §8 |
| A5 | Browser tests | see report §8 | |

## B. Database
| # | Check | Status | Evidence / how to close |
|---|---|---|---|
| B1 | Where the database lives (A Pro org / B other account / C other Postgres) | REQUIRES APPROVAL | FINAL_DEPLOYMENT_GUIDE.md §1 options table. Never `callkaro-production`; never pause `wovenwhale-demo` |
| B2 | All 27 migrations (0001–0030; 0008, 0009, 0023 absent) apply on an empty Postgres 17 | VERIFIED LOCALLY | applied to a fresh `postgres:17` container with the CI shim; `check_migrations.py`: 27 checked, OK |
| B3 | Migrations applied on the production database; `migrate.py` reports 27 | NOT TESTED | owner, after B1 |
| B4 | API connects as `ss_api` only; owner and seeder URLs never on Render | VERIFIED LOCALLY | config + security tests; Render blueprint lists only `DATABASE_URL` |
| B5 | Backups: daily `pg_dump` or a plan with backups | REQUIRES APPROVAL | guide §6 |
| B6 | No test or demo data in production | VERIFIED LOCALLY (guards) | the test suite refuses a non-local `DATABASE_URL`/`TEST_OWNER_URL`; `seed_sunday.py` refuses a non-local host unless `--allow-remote-host <host>`; `simulate_business_week.py`, `build_local_demo_db.py`, `seed_people_work.py` refuse non-local hosts; `create_sunday_business.py` refuses to relabel a demo business as real. Do **not** seed demo data into production |

## C. API (Render) and web (Vercel)
| # | Check | Status | Evidence / how to close |
|---|---|---|---|
| C1 | Render account connected; Blueprint `deploy/render.sunday.yaml` | BLOCKED | Render not authenticated in this environment; owner creates the Blueprint |
| C2 | Secrets entered in Render (`DATABASE_URL`, `JWT_SECRET`, `ALLOWED_ORIGINS`, `SARVAM_API_KEY`, `SUNDAY_CRON_TOKEN`) | NOT TESTED | `python scripts/env_check.py --env-file .env.production --production` passes first (prints names, never values) |
| C3 | Vercel account confirmed (connector shows team "vikramdevunuri6's projects", no Kaira project) | REQUIRES APPROVAL | owner confirms or connects the intended account |
| C4 | Vercel project: root `apps/sunday`, env `API_ORIGIN` only (no secrets in the web project) | NOT TESTED | guide §3 |
| C5 | Health checks: `/api/health` (Render health check), `/api/sunday/health/worker` | VERIFIED LOCALLY | smoke test 12/12 locally (PHASE_2_SMOKE_TEST_REPORT.md) |
| C6 | Live transport through Vercel | VERIFIED LOCALLY (design) | no WebSockets: audio is cookie-authenticated HTTP chunk POSTs plus long-polling through the same-origin `/api` rewrite, which Vercel supports. Hosted run NOT TESTED |
| C7 | Hosted smoke test against web and API URLs | NOT TESTED | `scripts/smoke_sunday.py`, paste output into PHASE_2_SMOKE_TEST_REPORT.md |
| C8 | Tenant isolation on the hosted system | NOT TESTED | locally VERIFIED (isolation matrix, RLS tests); repeat cross-tenant checks against the hosted URL |

## D. Scheduler and speech
| # | Check | Status | Evidence / how to close |
|---|---|---|---|
| D1 | GitHub secrets `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN` | NOT TESTED | owner, Settings → Secrets → Actions |
| D2 | `sunday-scheduler.yml` on the default branch (or paid always-on) | REQUIRES APPROVAL | GitHub runs scheduled workflows only from `main` (D-02); merging is the owner's decision |
| D3 | Sarvam key created with a usage limit; `sarvam_probe.py` passes on Telugu, Hindi, English clips | BLOCKED | no key; procedure in NEXT_EXECUTION_REPORT.md §6 |

## E. Rollback (prepared)
API: Render → Deploys → previous → Rollback. Web: Vercel → previous deployment → Promote. Database: forward-only
migrations (roll back code; never drop tables with real data without a backup). Scheduler: disable the workflow or unset
`SUNDAY_CRON_TOKEN`. Speech: `LIVE_STT_PROVIDER=none`. Status: documented, NOT TESTED on hosted services.

## F. Owner approval (required before any production deployment)
| Decision | Owner answer | Date |
|---|---|---|
| Database option (B1) and any monthly cost | | |
| Vercel account (C3) | | |
| Render account and free plan accepted (sleeps after 15 min) | | |
| Scheduler route (D2) | | |
| Backups (B5) | | |
| Sarvam spend limit (D3) | | |
| **Deploy to production: approved / not approved** | | |

Current state: **NOT APPROVED. Deployment is gated.**
