# Owner input needed

Nothing below blocks development; each item has a safe default. Details: docs/sunday/KNOWN_EXTERNAL_DEPENDENCIES.md.

| # | What | Why | Default until then |
|---|---|---|---|
| 1 | **Sarvam API key** (`SARVAM_API_KEY`) and a usage limit in the Sarvam dashboard; confirm `saaras:v4` is on your plan | Live Telugu/Hindi/English speech and meeting diarisation; billed per audio | Live audio uses local Whisper (English) locally; refused in production without a key. Never verified live. |
| 2 | Create the hosted accounts: a **new** Supabase project, Render blueprint `deploy/render.sunday.yaml`, Vercel project (root `apps/sunday`) | Deployment (FINAL_DEPLOYMENT_GUIDE.md) | Runs locally only; nothing deployed |
| 3 | GitHub Actions secrets `SUNDAY_API_URL`, `SUNDAY_CRON_TOKEN` (and merge, so the scheduled workflow runs from the default branch) | Scheduled reports/scans while the free instance sleeps | Jobs run whenever the API is awake |
| 4 | Optional LLM (`SUNDAY_LLM_PROVIDER` + key) | Nicer phrasing; numbers always come from the database | Deterministic answers |
| 5 | Customer notice/consent for recording at the counter | Lawful real-world capture | Synthesized or consented recordings only |
| 6 | Paid tiers when scaling (Supabase storage, a paid API instance for > ~4 live streams) | Capacity (FINAL_CAPACITY_AND_COST_ANALYSIS.md) | Free tiers |
| 7 | Check GitHub Actions results | CI was not visible from this environment (private repo) | All CI steps run locally and pass |

Pushing this branch creates Vercel *preview* builds only; production is untouched.
