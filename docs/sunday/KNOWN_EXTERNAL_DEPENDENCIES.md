# Kaira: known external dependencies

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

Every item here is outside the code: an account, a credential, a hosted service or a real-world condition. The code
for each is complete; what is missing is listed with what it blocks and how to unblock it.

| # | Dependency | Status | Blocks | To unblock | Workaround until then |
|---|---|---|---|---|---|
| 1 | **Sarvam API key** (`SARVAM_API_KEY`) | Missing | Live Telugu/Hindi/code-mixed speech; batch diarisation of meeting uploads; any live-provider accuracy/latency numbers | Create a key at dashboard.sarvam.ai, set a usage limit, put the key in Render | Local Whisper (English only) or typed input; synthesized fallback demo |
| 2 | Sarvam behaviour not observable without a key | Unverified | 401 vs 403 on a bad key, real rate limits, real latency, Telugu-English code-mix accuracy, exact batch upload flow (taken from the official SDK source) | First real call: run the smoke test and one consented conversation | Mock-tested against the documented API (34 tests) |
| 3 | Supabase project for Kaira | Not created | Hosted database | Create a new project (FINAL_DEPLOYMENT_GUIDE.md §1) | Local Postgres |
| 4 | Render service `sunday-api` | Not created | Hosted API | Blueprint `deploy/render.sunday.yaml` | Local API |
| 5 | Vercel project for `apps/sunday` | Not created | Hosted web app | Root dir `apps/sunday`, env `API_ORIGIN` | Local web on 3200 |
| 6 | GitHub secrets `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN`; workflow on default branch | Not set | Scheduled jobs on a sleeping free instance | Add secrets; merge or run manually | Inline worker runs jobs whenever the API is awake |
| 7 | LLM provider key (optional) | Not configured | Nicer phrasing only | `SUNDAY_LLM_PROVIDER` + key | Deterministic answers (complete) |
| 8 | GitHub Actions results | Not visible from this environment (private repository, no `gh`, no token) | CI verification | Open the Actions tab; CI now triggers on `hackathon/**` and builds `apps/sunday` | Every CI step was run locally |
| 9 | Real people, devices and shop noise | Not tested | Real-world accuracy of speech recognition and voice identification | `docs/LIVE_MEETING_VALIDATION_CHECKLIST.md`, `docs/sunday/VALIDATION_READINESS_CHECKLIST.md` | Synthetic evaluation only (SPEAKER_EVAL.md) |
| 10 | Browsers other than desktop Chromium | Not tested | Safari / iOS / Firefox microphone behaviour | Test on target phones | — |
| 11 | Backups beyond Supabase free tier | Not configured | Point-in-time recovery | Paid Supabase plan or scheduled `pg_dump` | — |
| 12 | Customer consent signage / policy for recording at the counter | Owner decision | Lawful real-world audio capture | Owner's notice to customers; consent toggle exists per conversation | Synthesized or consented recordings only |

Not dependencies by design: object storage (audio is never stored), e-mail/SMS (drafts only; Kaira never sends),
Redis (Postgres queue), vector database (Postgres full-text + trigram).
