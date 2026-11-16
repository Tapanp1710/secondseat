# Sunday: environment setup

You never need to edit source code to add credentials. Every setting is an environment variable read by
`apps/api/secondseat/config.py`; the templates list all of them, grouped by section, with a comment on each.

| File | Purpose | Committed? |
|---|---|---|
| `.env.example` | Local development template for the API (copy to `.env`) | yes (no secrets) |
| `.env.production.example` | Production values for the API host (Render) | yes (no secrets) |
| `apps/sunday/.env.local.example` | The web app's only variable, `API_ORIGIN` (copy to `apps/sunday/.env.local`) | yes |
| `.env`, `.env.production`, `apps/sunday/.env.local`, `.secrets/` | Your real values | **never** (git-ignored; CI fails if one is committed) |

A blank value means "not set": the default applies (so you can leave optional keys empty).

## Check your configuration
```
python scripts/env_check.py --env-file .env                 # local
python scripts/env_check.py --env-file .env.production --production
cd apps/sunday && npm run env:check                         # same check, uses the repo .env
```
It lists every variable (secrets only as `set` / `not set`, never their values), then each service's state:
ready, demo mode, off, or BLOCKED with the missing variable named. Exit code 1 if anything required is missing or invalid.
With `--production` it also enforces: `APP_ENV=production`, `COOKIE_SECURE=true`, https `ALLOWED_ORIGINS`, a non-local
database, no development transcription adapter, and a cron token.

## Where each credential comes from

| Variable | Where to get it | Needed for | Without it |
|---|---|---|---|
| `DATABASE_URL` | Supabase → Project settings → Database → Connection pooling (Transaction, port 6543). User `ss_api.<project-ref>`, password = the ss_api role password you set (see FINAL_DEPLOYMENT_GUIDE.md §2). Append `?sslmode=require`. | everything | API does not start |
| `JWT_SECRET` | Generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"` | sign-in sessions | API does not start |
| `SARVAM_API_KEY` | dashboard.sarvam.ai → API keys | live Telugu/Hindi/English speech, meeting uploads | live audio refused (typed input still works) |
| `SARVAM_STT_MODEL` | Default `saaras:v4`; confirm the model your plan includes | speech | — |
| `SUNDAY_LLM_PROVIDER` + `SUNDAY_LLM_API_KEY` (+ `SUNDAY_LLM_BASE_URL` for OpenAI-compatible / local, `SUNDAY_LLM_MODEL`, `SUNDAY_LLM_FAST_MODEL`) | Your LLM provider's console (Anthropic, OpenAI-compatible, Gemini, xAI) or a self-hosted Ollama URL | nicer phrasing of answers and summaries | deterministic answers (fully functional) |
| `SUNDAY_LLM_FALLBACK_*` | A second provider | resilience | primary only, then deterministic |
| `SUNDAY_CRON_TOKEN` | Generate (≥ 24 chars). Put the SAME value in GitHub → repo → Settings → Secrets → Actions as `SUNDAY_CRON_TOKEN` | scheduled jobs on a sleeping free instance | `/api/sunday/internal/scheduled` is disabled (404) |
| `ALLOWED_ORIGINS` | Your Vercel URL(s) for the Sunday web app | CORS | browser calls from other origins refused (same-origin rewrite still works) |
| `API_ORIGIN` (Vercel only) | Your Render API URL | the web app's `/api` rewrite | web app cannot reach the API |
| `SUNDAY_API_URL` (GitHub secret) | Your Render API URL | the scheduled-jobs workflow | workflow exits with a notice |

Variables that belong to the SecondSeat product in the same API (`LLM_PROVIDER`, `XAI_*`, `GEMINI_*`, `ALERT_SCAN_*`,
`STT_PROVIDER`, `TTS_PROVIDER`) are listed too because the same process reads them; Sunday reuses `XAI_*`, `GEMINI_*` and
`LOCAL_LLM_*` only when `SUNDAY_LLM_PROVIDER` names that provider and the Sunday key/model is blank.

## Sections (what each group controls)
- **Application**: environment, origins, cookies, sessions, rate limits.
- **Database**: the `ss_api` connection (never the owner role) and pool size (keep ≤ 4 on Supabase free).
- **Authentication**: `JWT_SECRET`, `SESSION_HOURS`.
- **Speech and audio**: `LIVE_STT_PROVIDER` (`sarvam` in production; `faster_whisper` local English; `dev_fixture`
  development only and refused in production; `none` refuses live audio), capacity (`LIVE_MAX_STREAMS`), chunking, and
  Sarvam options (timeouts, retries, timestamps, batch diarisation for uploaded meetings).
- **LLM**: optional providers, per-task models, fallback, timeouts, `SUNDAY_ASK_PER_MINUTE`.
- **Background processing**: `SUNDAY_WORKER_MODE` (`inline` default; `external` with a separate worker; `off`), poll and
  batch sizes, lock timeout, cron token, scan/sweep intervals, daily report hour (IST), proposal expiry. Security settings
  added by the final security pass (per-business live capacity, transcript retention) are documented in
  FINAL_SECURITY_REVIEW.md and present in both templates.

## Local quick start
```
cp .env.example .env                      # fill JWT_SECRET (and SARVAM_API_KEY to try Telugu/Hindi speech)
cp apps/sunday/.env.local.example apps/sunday/.env.local
python scripts/env_check.py --env-file .env
```
Then follow docs/DEMO_GUIDE.md (database, seed, API on 8010, web on 3200).

## Account-specific settings outside env files
- **Vercel** (Sunday web project): Root Directory `apps/sunday`, Framework Next.js, env `API_ORIGIN` (Production and Preview).
- **Render** (API): created from `deploy/render.sunday.yaml`; secrets entered when the Blueprint is created; health check
  `/api/health`.
- **Supabase**: run migrations with the owner connection (`MIGRATE_DATABASE_URL`, never put it on Render); set the
  `ss_api` / `ss_seeder` role passwords.
- **GitHub** → Actions secrets: `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN`.
- **Sarvam**: set a spending/usage limit in the Sarvam dashboard; Sunday also records per-business usage
  (`GET /api/sunday/b/{biz}/live/usage`, owner only).
