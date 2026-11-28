# Submission checklist (Scaler × Wispr Flow, India Runs on Voice, Round 2)

Updated 29 Nov 2026. Release candidate: tag `r10-rc1-084a50d` (code); documentation updates after it are listed in git.

**The official Round 2 problem statement and rubric have not been read** (authenticated dashboard; see
ROUND2_ALIGNMENT.md). Check them before submitting.

## Completed and verified

| Item | Evidence |
|---|---|
| Codebase (local branch `hackathon/sunday-autonomous-build`) | Clean tree; outgoing range reviewed (rounds 7–10 commits only); secret scan of round-10 commits: no hits |
| Docker execution | `docker compose -f docker-compose.kaira.yml up --build` → http://localhost:3300; clean-volume start, setup, health checks, persistence across down/up, end-to-end browser test passed (TEST_RESULTS.md) |
| Core workflow on the real app | Telugu haggle → proposed 4 kg × ₹38 = ₹152 with evidence → confirm → stock 55.5 → 51.5 kg, revenue ₹152 (database-read) → Telugu stock question answered from records; replayed confirmation refused; rejection leaves stock unchanged |
| Tests | Backend 4117 passed / 1 known failure (blind5); web unit 176/176; Playwright 45 passed / 1 skipped |
| Project description | PROJECT_OVERVIEW.md |
| Architecture | ARCHITECTURE.md |
| Two-minute script | DEMO_SCRIPT_2MIN.md |
| Idea deck | `deck/kaira-deck.pdf` (7 slides, real screenshots) + `deck/kaira-deck.html` (editable source) |
| Silent real-app recording | `media/kaira-demo-walkthrough.webm` |

## Completed but not independently verified

| Item | Why not verified |
|---|---|
| Speak button with a live microphone (Telugu / Hindi / English) | No microphone in this environment; only the helpers and the box it fills are tested |
| Wispr Flow dictation into the counter box | Desktop app not available to automation; it types into the focused box like a keyboard |
| Deck fit to the official rubric | Rubric not readable |

## Blocked by missing permissions

| Item | Blocker | What unblocks it |
|---|---|---|
| Official problem statement and rubric | Chrome extension not connected; dashboard needs your session | Connect the Claude Chrome extension (signed in to the dashboard), or paste the statement and rubric |
| Public live link | No authorised backend host: the Render connector is not authorised in this session; the Vercel team visible here has no project for this repository (a push would not deploy there). A Supabase project named "kaira" exists but was not touched (it may be meant for production) | Authorise Render (or provide a small VM), say which database may hold the public demo (a new, separate Supabase project is safest), and **explicitly approve** the push and the public deployment. Procedure below |
| Push of the branch | Not authorised; Render auto-deploy behaviour unverifiable | Your explicit go-ahead after checking Render's branch / auto-deploy settings |
| Narrated MP4 | C: drive full (5–17 MB free); the cleanup of build output this session created (`apps/web/.next`, 280 MB, from the round-8 build) and stopping an orphaned dev server (port 3200) were blocked by the safety classifier | Free ~300 MB on C: (or allow those two actions); then the steps in VIDEO_PACKAGE.md take ~5 minutes |

## Requires your physical action

| Item | Action |
|---|---|
| Live-microphone check | Chrome → http://localhost:3300 → counter → allow microphone → *Speak* in Telugu and Hindi; check the words, *Add*, finish the haggle, confirm |
| Wispr Flow check | Click into the counter box, dictate with Wispr Flow, check, *Add* |
| Narrated video (best quality) | Record your own voice-over over `screen.webm` or a live run (VIDEO_PACKAGE.md), export MP4, upload (YouTube unlisted / Drive), paste the link in the form |
| Submission form | Fill in from PROJECT_OVERVIEW.md; attach / link the deck, video and repository |

## Live link: exact procedure once authorised

1. Database: a new Supabase project (free tier) only for the demo. Run `deploy/kaira/setup.sh` against it from a
   machine with the repository (`MIGRATE_DATABASE_URL` = its owner URL, `SEED_DATABASE_URL` = `ss_seeder`, new
   passwords; `SEED_DB_HOST` = its host so the seed's remote-host guard allows it).
2. API: Render web service from `deploy/kaira/Dockerfile.api` (Docker runtime), env: `DATABASE_URL` (ss_api via the
   Supabase pooler, port 6543, `sslmode=require`), `JWT_SECRET` (≥ 32 random chars), `APP_ENV=production`,
   `COOKIE_SECURE=true`, `ALLOWED_ORIGINS=<web URL>`, `LIVE_STT_PROVIDER=none`, `SUNDAY_LLM_PROVIDER=none`.
   Auto-deploy: off, or limited to a dedicated branch.
3. Web: Vercel project for `apps/sunday` with `API_ORIGIN=<Render URL>`; decide whether to set
   `NEXT_PUBLIC_DEMO_EMAIL/PASSWORD` (makes the synthetic demo password visible in the page; acceptable only for a
   synthetic-only demo database).
4. Acceptance: open the URL in a private window, sign in, run the counter → confirm → Ask flow, reload, check that
   only the demo businesses are visible.
