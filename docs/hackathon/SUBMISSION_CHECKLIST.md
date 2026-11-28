# Submission checklist (Scaler × Wispr Flow, India Runs on Voice, Round 2)

**Read this first.** The official Round 2 problem statement and judging rubric are published only on the authenticated
participant dashboard (released 27 Nov 2026). They could not be read from this environment. The public hackathon page
lists the dates (problem live 27 Nov, submit 29 Nov), the themes (civic, healthcare, education, **small business**,
everyday access) and says each round's rules and evaluation criteria are shared when the round goes live. Before
submitting, compare the statement with PROJECT_OVERVIEW.md and adjust the story if the emphasis differs.

The deliverables below are the ones named in the build brief (codebase, Docker, live link, video, deck, description).
Check the dashboard for any additional field (team details, problem-statement answers, form text).

| Deliverable | Status | Where / what is missing |
|---|---|---|
| Codebase | ✅ Ready locally | Branch `hackathon/sunday-autonomous-build` of `Tapanp1710/secondseat`. **Not pushed**: the remote branch is behind by the round-8 to round-10 commits. Push only after checking what your hosting does on a push (see below) |
| Docker execution | ✅ Verified | `docker compose -f docker-compose.kaira.yml up --build` → http://localhost:3300 (clean-volume build, setup, health checks and the end-to-end browser test passed). Guide: DOCKER.md |
| Working live link | ❌ Not available | No hosting this environment can safely deploy to: the Vercel connector is signed in to a different account's team with no project for this repository, and the Render connector is not authorised. No URL has been created or claimed. Options in "Live link" below |
| Public video walkthrough | ⚠️ Partly | Silent screen recording of the real app: `media/kaira-demo-walkthrough.webm` (lines typed into the speech box, see VIDEO_PACKAGE.md). A narrated video with live speech still has to be recorded and uploaded by a person; no public URL exists yet |
| Idea / technical deck | ✅ Ready | `deck/kaira-deck.html` (7 slides, real screenshots) and `deck/kaira-deck.pdf` |
| Project description | ✅ Ready | PROJECT_OVERVIEW.md (problem, user, why voice, how it works, differentiation, limitations) |
| Two-minute demo script | ✅ Ready | DEMO_SCRIPT_2MIN.md |
| Architecture | ✅ Ready | ARCHITECTURE.md |
| Test evidence | ✅ Ready | TEST_RESULTS.md |
| Official rubric mapping | ❌ Not possible here | Rubric not accessible; see the first paragraph |

## Live link: what it would take

1. A hosting account you control and have authorised: e.g. Render (web service from `deploy/kaira/Dockerfile.api`
   plus a Postgres) and Vercel or Render for `apps/sunday` with `API_ORIGIN` set; or one small VM running
   `docker-compose.kaira.yml` behind HTTPS.
2. A separate demo database (never production) seeded with `deploy/kaira/setup.sh`.
3. `COOKIE_SECURE=true`, a real `JWT_SECRET`, `ALLOWED_ORIGINS` set to the public web origin, and new values for every
   `KAIRA_*` password. Do **not** build the web image with the demo-fill button for a public site unless you accept
   that the synthetic demo password is visible in the page.
4. Before any `git push`: the repository's `ci.yml` runs tests only, but connected Vercel / Render projects may
   auto-deploy the pushed branch. Check their settings first.

## Claims check

Every capability in PROJECT_OVERVIEW.md was exercised in this repository on 28 Nov 2026 (browser end-to-end test on the
dev stack and on the Docker stack; API probes; unit and backend tests). Accuracy figures come from the sealed
evaluation records in docs/sunday/FINAL_TEST_REPORT.md. No user numbers, partnerships or benchmarks are claimed.
