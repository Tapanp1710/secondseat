# Kaira: environment setup

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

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
| `ALLOWED_ORIGINS` | Your Vercel URL(s) for the Kaira web app | CORS | browser calls from other origins refused (same-origin rewrite still works) |
| `API_ORIGIN` (Vercel only) | Your Render API URL | the web app's `/api` rewrite | web app cannot reach the API |
| `SUNDAY_API_URL` (GitHub secret) | Your Render API URL | the scheduled-jobs workflow | workflow exits with a notice |

Variables that belong to the SecondSeat product in the same API (`LLM_PROVIDER`, `XAI_*`, `GEMINI_*`, `ALERT_SCAN_*`,
`STT_PROVIDER`, `TTS_PROVIDER`) are listed too because the same process reads them; Kaira reuses `XAI_*`, `GEMINI_*` and
`LOCAL_LLM_*` only when `SUNDAY_LLM_PROVIDER` names that provider and the Kaira key/model is blank.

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

## Every API variable (`apps/api/secondseat/config.py`)

Checked against the code on the round-3 merge (341a7ae). `.env.example` and `.env.production.example` list exactly these
keys (plus three tooling keys in `.env.example`, below). "Prod" = what a production host needs: **req** = the API does not
start without it (`DATABASE_URL`, `JWT_SECRET`) or `scripts/env_check.py --production` reports a problem; **cond** =
required only in the stated case; blank = optional (the default is right). Keys marked *secret* are server-side only:
the browser never receives them and `env_check.py` prints them only as `set` / `not set`.

| Variable | Default | Prod | Meaning |
|---|---|---|---|
| `APP_ENV` | `development` | **req** = `production` | `production` hides the API docs, refuses `LIVE_STT_PROVIDER=dev_fixture` and disables `SUNDAY_FAULT_INJECT` |
| `ALLOWED_ORIGINS` | `http://localhost:3000` | **req** (https web origin) | comma-separated CORS origins; browser calls normally arrive same-origin through the `/api` rewrite |
| `COOKIE_SECURE` | `true` | **req** = `true` | `Secure` flag on the session cookie (`false` only for local http) |
| `SESSION_HOURS` | 12 | | session cookie / token lifetime; logout revokes a token earlier (migration 0036) |
| `RATE_LIMIT_PER_MINUTE` | 60 | | SecondSeat assistant chat requests per user per minute |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | 10 | | sign-in attempts per client address per minute (address from `X-Forwarded-For`, spoofable) |
| `LOGIN_ACCOUNT_FAILURES_PER_MINUTE` | 10 (1–1000) | | failed sign-ins per account per minute, any address; successes never count |
| `MAX_REQUEST_BYTES` | 1048576 (64 KiB–64 MiB) | | body cap for ordinary JSON routes → 413 `request_too_large`; upload/audio routes keep their own caps (API.md "Cross-cutting rules"); the reverse proxy must allow 32 MiB on the upload route |
| `DATABASE_URL` *secret* | none | **req** | the `ss_api` role's connection (never the owner); production: Supabase transaction pooler, `?sslmode=require`, not a local host |
| `DATABASE_POOL_SIZE` | 5 | | SQLAlchemy pool size (≤ 4 on Supabase free) |
| `JWT_SECRET` *secret* | none (≥ 32 chars) | **req** | signs session tokens |
| `LLM_PROVIDER` | `auto` | | SecondSeat assistant chain (`none` disables it); also gates the legacy local summary when `SUNDAY_LLM_PROVIDER` is unset |
| `XAI_API_KEY` *secret* / `XAI_MODEL` | none / `grok-4-fast` | | xAI for SecondSeat; reused by Kaira when `SUNDAY_LLM_PROVIDER=xai` and the Kaira key/model is blank |
| `GEMINI_API_KEY` *secret* / `GEMINI_MODEL` | none / `gemini-3.1-flash-lite` | | the same for Gemini |
| `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` | none / `llama3.1:8b` | | a self-hosted OpenAI-compatible endpoint (e.g. Ollama); reused by Kaira `local` |
| `LLM_TIMEOUT_S` / `LLM_MAX_TOOL_ROUNDS` / `LLM_TOTAL_BUDGET_S` | 20 / 4 / 35 | | SecondSeat assistant bounds |
| `STT_PROVIDER` / `TTS_PROVIDER` | `auto` / `auto` | | SecondSeat voice assistant (`browser` = Web Speech API in the browser); not Kaira |
| `LIVE_STT_PROVIDER` | `none` | **req** for live audio: `sarvam` | `none` (live audio refused, 503) \| `sarvam` \| `faster_whisper` (local English, `requirements-stt.txt`) \| `dev_fixture` (development only, refused in production) |
| `LIVE_STT_MODEL` / `LIVE_STT_THREADS` | `tiny.en` / 2 (1–8) | | faster-whisper model and threads |
| `LIVE_MAX_STREAMS` | 2 (1–8) | | live streams receiving audio at once, server-wide |
| `LIVE_CHUNK_MS` | 500 (100–2000) | | audio chunk length the clients send |
| `LIVE_CHUNKS_PER_MINUTE` | 360 (60–2000) | | chunk uploads per user per minute |
| `SARVAM_API_KEY` *secret* | none | **cond**: when `LIVE_STT_PROVIDER=sarvam` | Sarvam speech-to-text key; backend only (never in the web app, never `NEXT_PUBLIC_*`) |
| `SARVAM_STT_MODEL` / `SARVAM_STT_URL` | `saaras:v4` / `https://api.sarvam.ai/speech-to-text` | | REST model and endpoint |
| `SARVAM_LANGUAGE` / `SARVAM_MODE` | `unknown` / empty | | language code or auto-detection; mode only sent with `saaras:v3` |
| `SARVAM_TIMEOUT_S` / `SARVAM_CONNECT_TIMEOUT_S` / `SARVAM_MAX_RETRIES` | 20 / 5 / 1 (0–3) | | read / connect timeouts; retries only when the request never reached Sarvam, 429 or 5xx (SARVAM.md) |
| `SARVAM_WITH_TIMESTAMPS` | `false` | | ask for chunk timestamps |
| `SARVAM_BATCH_DIARIZATION` / `SARVAM_BASE_URL` / `SARVAM_NUM_SPEAKERS` / `SARVAM_BATCH_TIMEOUT_S` | `false` / `https://api.sarvam.ai` (https only) / unset (1–20) / 300 | | diarised batch jobs for uploaded meetings |
| `ALERT_SCAN_TOKEN` *secret* / `ALERT_SCAN_INTERVAL_S` / `ALERT_COOLDOWN_DAYS` | unset (≥ 24) / 900 / 7 | | SecondSeat early warnings (not Kaira) |
| `SUNDAY_LLM_PROVIDER` | unset | | `none` \| `local` \| `openai_compatible` \| `xai` \| `gemini` \| `anthropic`; unset/none = deterministic only (fully functional) |
| `SUNDAY_LLM_API_KEY` *secret* / `SUNDAY_LLM_BASE_URL` | unset | **cond**: per provider (INTELLIGENCE_AND_REASONING.md) | key and base URL of the primary provider; backend only |
| `SUNDAY_LLM_MODEL` / `SUNDAY_LLM_FAST_MODEL` | unset | **cond** | reasoning model; summary / extraction / classification model (defaults to the reasoning model) |
| `SUNDAY_LLM_FALLBACK_PROVIDER` / `_API_KEY` *secret* / `_BASE_URL` / `_MODEL` | unset | | second provider tried when the primary fails |
| `SUNDAY_LLM_TIMEOUT_S` / `SUNDAY_LLM_MAX_TOKENS` / `SUNDAY_LLM_MAX_RETRIES` | 15 / 600 / 1 | | per-request bounds |
| `SUNDAY_ASK_PER_MINUTE` / `SUNDAY_ANALYTICS_PER_MINUTE` | 20 / 60 | | per-user limits of `/ask` and `/analytics` |
| `SUNDAY_WORKER_MODE` | `inline` | | `inline` (worker thread in the API) \| `external` (`python -m secondseat.sunday.worker`) \| `off` |
| `SUNDAY_WORKER_POLL_S` / `SUNDAY_WORKER_BATCH` / `SUNDAY_JOB_LOCK_TIMEOUT_MIN` | 5 / 5 / 10 | | worker poll interval, jobs per iteration, lease expiry |
| `SUNDAY_CRON_TOKEN` *secret* | unset (≥ 24) | **req** | enables `POST /api/sunday/internal/scheduled` (404 without it); same value as the GitHub secret |
| `SUNDAY_SCAN_INTERVAL_MIN` / `SUNDAY_MEMORY_SWEEP_MIN` | 15 / 60 | | proactive scan and memory sweep periods |
| `SUNDAY_DAILY_REPORT_HOUR_IST` / `SUNDAY_PROPOSAL_TTL_HOURS` | 7 / 72 | | daily report hour (IST); proposal expiry |
| `SUNDAY_LIVE_MAX_STREAMS_PER_BUSINESS` | 2 (1–8) | | one business's share of `LIVE_MAX_STREAMS` (503 `business_capacity`) |
| `SUNDAY_TRANSCRIPT_RETENTION_DAYS` | unset (1–36500) | | unset = keep transcripts; N = an hourly job replaces utterance text older than N days in ended conversations (and their decision evidence quotes) with `[redacted after N days]`; amounts, decisions, orders and the stock ledger are kept |

Not `Settings` fields (read elsewhere):

| Variable | Where | Meaning |
|---|---|---|
| `SUNDAY_FAULT_INJECT` | `sunday/faults.py` (`os.environ`) | **Local tests and drills only.** Arms injected faults in a worker process (OPERATIONS_ENGINE.md "Fault injection"); ignored when `APP_ENV=production`. Deliberately absent from both templates: never set it on a deployed host |
| `MIGRATE_DATABASE_URL` *secret* | `scripts/migrate.py` | owner role for migrations; tooling only, never on the API host (in `.env.example` only) |
| `SEED_DATABASE_URL` *secret* | seed scripts | `ss_seeder` role (in `.env.example` only) |
| `DEMO_USER_PASSWORD` *secret* | `create_demo_users.py`, `seed_sunday.py` | local demo users' password (in `.env.example` only) |
| `API_ORIGIN` | `apps/sunday/next.config.mjs` | the web app's `/api` rewrite target (default `http://127.0.0.1:8010`); `apps/sunday/.env.local` / Vercel |
| `E2E_BASE_URL`, `E2E_PASSWORD`, `SUNDAY_REAL_STT`, `NEGOTIATION_WAV`, `ENROL_WAV` | `apps/sunday/e2e/*` | Playwright only (below) |
| `TEST_OWNER_URL`, `TEST_DATABASE_URL`, `TEST_OWNER_DATABASE_URL`, `SIM_HARNESS_DATABASE_URL`, `TEST_ALLOW_REMOTE_DB`, `TEST_DEMO_PASSWORD` | `apps/api/tests` | backend tests only (below) |

## Local quick start
```
cp .env.example .env                      # fill JWT_SECRET (and SARVAM_API_KEY to try Telugu/Hindi speech)
cp apps/sunday/.env.local.example apps/sunday/.env.local
python scripts/env_check.py --env-file .env
```
Then follow "Local development and testing" below (or docs/DEMO_GUIDE.md for the demo walk-through).

## Local development and testing

Everything here is local, synthetic and free: no cloud service, no paid API, no real recording. Commands are bash (Git Bash
on Windows) from the repository root unless a `cd` says otherwise; `PY` is the virtualenv's Python. Use `127.0.0.1`, not
`localhost`, in database URLs on Windows (an IPv6 attempt adds about 2 s to every new connection). Checked against
`package.json`, `.github/workflows/ci.yml`, `scripts/` and the tests on the round-3 merge (341a7ae).

```bash
PY=.venv/Scripts/python.exe            # Linux/macOS: .venv/bin/python
python -m venv .venv && $PY -m pip install -r apps/api/requirements-dev.txt
# optional, for real local speech recognition (English): $PY -m pip install -r apps/api/requirements-stt.txt
```

### 1. Postgres 17, migrations, seed
```bash
docker compose up -d                   # postgres:17 on 127.0.0.1:54330 (password localdev); the Supabase shim
                                       # (database/local/00_supabase_shim.sql) is applied on first start
MIGRATE_DATABASE_URL=postgresql://postgres:localdev@127.0.0.1:54330/postgres $PY scripts/migrate.py
$PY scripts/check_migrations.py        # numbering / checksum integrity (CI adds --against <ref>)
docker compose exec -T db psql -U postgres -c "alter role ss_api password 'localdev'; alter role ss_seeder password 'localdev';"
SEED=postgresql://ss_seeder:localdev@127.0.0.1:54330/postgres
# Full seed, in the CI order (the backend test suite needs all of it; the Kaira app alone needs only the last line):
$PY database/seed/generate.py --database-url $SEED
SEED_DATABASE_URL=$SEED DEMO_USER_PASSWORD='LocalDemo-2026!' $PY scripts/create_demo_users.py
$PY scripts/replay_predictions.py --database-url postgresql+psycopg://ss_api:localdev@127.0.0.1:54330/postgres --live
SEED_DATABASE_URL=$SEED DEMO_USER_PASSWORD='LocalDemo-2026!' $PY scripts/seed_people_work.py
SEED_DATABASE_URL=$SEED DEMO_USER_PASSWORD='LocalDemo-2026!' $PY scripts/seed_sunday.py   # Kirana + WovenWhale, demo logins
```
A second, throw-away database (another port or a `create database` in the same container) works the same way; DEMO_GUIDE.md
§1 shows the `create database` variant. `seed_sunday.py` and the test suite refuse a non-local host.

### 2. Run the API and the Kaira web app
```bash
cd apps/api
DATABASE_URL=postgresql://ss_api:localdev@127.0.0.1:54330/postgres JWT_SECRET=$(python -c "print('x'*48)") COOKIE_SECURE=false \
  LLM_PROVIDER=none ALERT_SCAN_INTERVAL_S=0 LIVE_STT_PROVIDER=faster_whisper LIVE_STT_MODEL=tiny.en \
  ../../$PY -m uvicorn secondseat.main:app --port 8010
# LIVE_STT_PROVIDER=none refuses live audio; dev_fixture = scripted lines (development only, labelled in the UI).
# The job worker runs inline (SUNDAY_WORKER_MODE=inline). Separate worker instead:
#   SUNDAY_WORKER_MODE=external ../../$PY -m secondseat.sunday.worker [--once] [--no-schedule] [--batch N]

cd apps/sunday && npm ci
API_ORIGIN=http://127.0.0.1:8010 npm run dev            # http://localhost:3200 (development server)
# or a production build: API_ORIGIN=http://127.0.0.1:8010 npm run build && npm run start
```
Accounts (password `LocalDemo-2026!`, local only): `founder@demo.sunday.app` (both businesses),
`ravi.kirana@demo.sunday.app`, `ananya.wovenwhale@demo.sunday.app`. Health: `curl 127.0.0.1:8010/api/health`;
configuration check: `$PY scripts/env_check.py --env-file .env`.

### 3. Backend tests
Run the suite with the database to itself: an API with an inline worker on the same database consumes the jobs the tests
create (PHASE_2_DEFECT_REGISTER.md D-11).
```bash
DB=127.0.0.1:54330/postgres
env -u SARVAM_API_KEY DATABASE_URL=postgresql://ss_api:localdev@$DB TEST_OWNER_URL=postgresql://postgres:localdev@$DB \
  PYTHONIOENCODING=utf-8 $PY -m pytest apps/api/tests -q -p no:cacheprovider
```
`DATABASE_URL` (ss_api) and `TEST_OWNER_URL` (owner) default to `localhost:54330`; a non-local host stops the run
(`TEST_ALLOW_REMOTE_DB=<exact host>` overrides, for a disposable database only). Four files do not read them and skip
unless their own database is reachable, by default on port 54330; for a database elsewhere run them separately:
```bash
P=55555   # your port
TEST_DATABASE_URL=postgresql+psycopg://ss_api:localdev@127.0.0.1:$P/postgres \
TEST_OWNER_DATABASE_URL=postgresql+psycopg://postgres:localdev@127.0.0.1:$P/postgres \
SIM_HARNESS_DATABASE_URL=postgresql://postgres:localdev@127.0.0.1:$P/postgres \
  $PY -m pytest apps/api/tests/test_forecasting.py apps/api/tests/test_ledger.py apps/api/tests/test_sim_clock_harness.py -q
TEST_DATABASE_URL=postgresql://ss_seeder:localdev@127.0.0.1:$P/postgres \
  $PY -m pytest apps/api/tests/test_seed_integrity.py -q          # as ss_seeder, plain postgresql:// URL
```
(`test_seed_integrity.py` reads `TEST_DATABASE_URL` as the seeder role, the other two as `ss_api`: never one shared value.)

### 4. Evaluation reports (synthetic, text only)
```bash
cd apps/api
PYTHONPATH=. ../../$PY tests/test_sunday_meetings_eval.py          # meeting extraction P/R per set; per-item misses only for
                                                                   # development sets (held-out sets print aggregates only)
../../$PY -m pytest tests/test_sunday_meetings_eval.py -q          # the same sets as assertions (floors)
../../$PY -m pytest tests/test_sunday_kirana_fixtures.py -q -s -k accuracy   # Kirana fixtures: accuracy per language
../../$PY -m pytest tests/test_sunday_r3_lang.py tests/test_sunday_r3c_lang.py -q -s -k accuracy   # Ask dev sets (needs the DB)
```
Blind floor tests (held-out sets: never open, grep or print the fixtures, never tune against them; read only the
aggregates the tests print):
```bash
../../$PY -m pytest tests/test_sunday_h2_blind_eval.py tests/test_sunday_r3_blind3_eval.py -q   # question floors need the DB
```
The measured numbers live in the docstring of `tests/test_sunday_r3_blind3_eval.py` and the round-3 reports
(FINAL_TEST_REPORT.md, FINAL_PRODUCT_STATUS.md).

### 5. Frontend checks
```bash
cd apps/sunday
npm ci && npm run lint && npx tsc --noEmit && npm test && npm run build      # the same steps as CI (Vitest: npm test)
```
If Vitest reports a missing rolldown native binding (npm optional-dependency bug), install the platform package without
saving it, e.g. `npm i --no-save @rolldown/binding-win32-x64-msvc@<rolldown version>` (README.md "Tests").

### 6. Playwright (API on 8010 and web on 3200 running, demo data seeded)
```bash
cd apps/sunday && npx playwright install chromium                  # once
E2E_BASE_URL=http://127.0.0.1:3200 E2E_PASSWORD='LocalDemo-2026!' npm run e2e   # = playwright test, all specs in e2e/
```
Tests that need speech recognition or the demo recordings skip themselves (and say so) when they are missing. With real
local speech recognition:
1. Generate the synthesized demo WAVs (Windows, offline SAPI voices; nobody is recorded):
   `powershell -ExecutionPolicy Bypass -File scripts/make_demo_audio.ps1` → `apps/sunday/public/demo/shopkeeper_enrol.wav`,
   `counter_clear.wav`, `counter_ambiguous.wav` (git-ignored). Generate them before `npm run build` (a production build
   serves only the `public/` files present at build time).
2. Start the API with `LIVE_STT_PROVIDER=faster_whisper LIVE_STT_MODEL=tiny.en` (first run downloads the model; then
   `HF_HUB_OFFLINE=1`).
3. Run the microphone test with absolute Windows paths (Chromium plays the file as a fake microphone):
   ```bash
   W=$(pwd -W)/public/demo     # Git Bash; in PowerShell use "$PWD\public\demo"
   SUNDAY_REAL_STT=1 NEGOTIATION_WAV="$W/counter_clear.wav" ENROL_WAV="$W/shopkeeper_enrol.wav" \
     E2E_BASE_URL=http://127.0.0.1:3200 E2E_PASSWORD='LocalDemo-2026!' npx playwright test e2e/live-voice.spec.ts
   ```
   `e2e/demo-recording.spec.ts` and the upload step in `e2e/workflows.spec.ts` use the same WAVs (`NEGOTIATION_WAV`
   overrides the latter).

### 6b. Optional local encoder and trained heads (rounds 5-6)
The Ask model layer and the opt-in meeting proposer use a local sentence encoder (multilingual-e5, MIT, int8 ONNX) plus
small trained heads. Both are optional. Without them, Kaira uses its rules. The test suite gives the same results in
all three modes (encoder on with heads built, `SUNDAY_EMBED=off`, heads absent), except for mode-specific skips. One
known red test fails identically in every mode: the sealed blind5 negotiation floor (12 against a limit of 11). It is an
expected incompatibility with the round-6 unidentified-voice policy; see FINAL_TEST_REPORT.md Part R6.1 and
`tests/test_sunday_r61_blind5_policy_compat.py`.
**No model weights are kept in git** (round 6): the heads are built locally by a committed, deterministic script.

1. Install the packages: `pip install -r apps/api/requirements-intel.txt` (onnxruntime, tokenizers, huggingface_hub).
2. Fetch the encoder once, using the command in that file (e5-small, pinned revision 614241f, 136 MB; e5-base d128750,
   296 MB, only if you set `SUNDAY_EMBED_MODEL=base`). It lands in the Hugging Face cache. You can instead put the files in
   a folder and set `SUNDAY_EMBED_MODEL_DIR`.
3. Build the trained heads (one command, from the repo root; 1-3 minutes per encoder):
   ```bash
   python scripts/build_kaira_models.py                 # the configured encoder (default small)
   python scripts/build_kaira_models.py --encoder all   # small and base
   ```
   This writes `ask_intent.<encoder>.npz` and `meeting_acts.<encoder>.npz`, each with a `.manifest.json` (training files
   and their sha256, encoder repo / revision, script version, metrics), to `apps/api/.kaira-models/` (git-ignored) or
   `SUNDAY_MODEL_DIR`. Same data + same script + same encoder files = byte-identical artifacts on the same machine.
4. Nothing is ever downloaded at run time. At start-up each artifact is checked against its manifest (sha256, format,
   script version, encoder identity); a missing, corrupt or mismatched artifact means rules-only behaviour for that
   component, logged once (`kaira model artifact ... unavailable: ...`), never an error.

Settings:

| Variable | Default | Meaning |
|---|---|---|
| `SUNDAY_EMBED` | `on` | `off` forces rules-only mode |
| `SUNDAY_EMBED_MODEL` | `small` | `small` (e5-small, 384-d) or `base` (e5-base, 768-d); heads must be built for the chosen one |
| `SUNDAY_EMBED_THREADS` | `2` | CPU threads for the encoder |
| `SUNDAY_EMBED_MODEL_DIR` | — | folder holding `onnx/model_qint8_avx512_vnni.onnx` and `onnx/tokenizer.json` |
| `SUNDAY_MODEL_DIR` | `apps/api/.kaira-models` | where the built heads live |
| `SUNDAY_MEETING_ACTS` | `off` | `on` enables the learned meeting proposer; it did not meet its acceptance bar, so it is off by default |

Cost (measured, see docs/sunday/MEETING_CLASSIFIER.md, Round 6): e5-small about 450 MB extra memory per process and a
few ms per sentence; e5-base roughly double the memory and latency.

Run the rules-only test pass with `SUNDAY_EMBED=off python -m pytest ...`. Tests that need built heads skip when they are
absent; the build and manifest tests train small artifacts in a temporary folder.

### 7. Sarvam probe (owner only; billed; needs a real key and consented or self-recorded clips)
Never part of the automated suite (every Sarvam test uses a mocked transport). Procedure: SARVAM.md "Live verification
procedure": set the key for one PowerShell window only (`$env:SARVAM_API_KEY = Read-Host "Sarvam key"`), then
`.venv\Scripts\python scripts\sarvam_probe.py te.wav hi.wav en.wav --json sarvam_live.json` (16-bit WAV, 8–48 kHz,
≤ 30 s each; `--language te-IN` forces a language; `--timestamps`; `--skip-invalid-key-check`). Pass = it prints
`LIVE SARVAM OK`; keep the JSON (transcripts and latency, never the key), then `Remove-Item Env:SARVAM_API_KEY`. Only after
that may a document say "Sarvam verified live".

## Account-specific settings outside env files
- **Vercel** (Kaira web project): Root Directory `apps/sunday`, Framework Next.js, env `API_ORIGIN` (Production and Preview).
- **Render** (API): created from `deploy/render.sunday.yaml`; secrets entered when the Blueprint is created; health check
  `/api/health`.
- **Supabase**: run migrations with the owner connection (`MIGRATE_DATABASE_URL`, never put it on Render); set the
  `ss_api` / `ss_seeder` role passwords.
- **GitHub** → Actions secrets: `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN`.
- **Sarvam**: set a spending/usage limit in the Sarvam dashboard; Kaira also records per-business usage
  (`GET /api/sunday/b/{biz}/live/usage`, owner only).
