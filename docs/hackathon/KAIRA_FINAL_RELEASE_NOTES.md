# Kaira final release notes (30 Nov 2026)

## Release

| Item | Value |
|---|---|
| Branch | `r10-orb-product-completion` (on top of `r10-final-hardening`) |
| Local release tag | `r10-product-complete` (the final commit of this round) |
| Local `main` | fast-forwarded to the release commit (it is not checked out anywhere) |
| `origin/main` | **unchanged at `e0d2880`: NOT pushed** (blocker below) |
| Preserved | the original checkout (`6287416`); every earlier tag (`r10-hardened-final`, `r10-submission-6287416`, `r10-final-f5ec393`, `r10-rc2-c95041b`, `r10-rc1-084a50d`, `r10-start-c8fd446`, `r10-pre-orb-f7996ef`); the retained demo volume; other projects |

## What is new

- **Voice orb:** an original, layered, state-driven orb with 11 real states and an audio-reactive listening state. The
  status text always matches the orb (PRODUCT_COMPLETION_REPORT.md).
- **Truthful microphone lifecycle:**
  - the microphone opens only from *Speak*;
  - Pause, Resume and Stop controls, and a "Microphone on mm:ss" indicator;
  - the meter opens after permission and is released on pause, stop, unmount or a track ending;
  - no audio is stored and Kaira has no voice.
- **Orb outcomes:** *approved* is shown only after the server confirms, and *applied* only after the database read-back.
- **Public demo:** a single public container with a private API (closes the direct-API rate-limit risk by topology).
  Verified locally (DEPLOYMENT_RUNBOOK.md §0).
- **Videos:** two silent 1080p30 masters from the real app, plus subtitles, storyboard, shot list, voice-over script and
  runbook.
- **Docs:** baseline with feature coverage matrix, QA report, video QA.

## Tests

See KAIRA_FINAL_QA_REPORT.md:
- web 223/223;
- browser 51 passed, 2 skipped, 0 failed;
- the new orb browser tests 7/7 (mocked mic);
- backend: see the QA report.

## Release blocker: push to `main` (not done)

You authorised the push to `main`, and it would be a clean fast-forward (`e0d2880` is an ancestor). It was **not** done,
because the push **is** a production deployment. `main`'s own release documents record:

- `docs/RELEASE_HANDOFF.md` (on `main`): the backend `secondseat-api` (https://secondseat-api.onrender.com, Render
  service `srv-dbs56ae7bikc73ekk6ng`) is on **branch `main`, auto-deploy on commit**.
- `docs/MORNING_HANDOFF.md` (on `main`): the frontend at https://secondseat-web.vercel.app is "Live (auto-deploys on push
  to `main`)".

A push would redeploy the **live SecondSeat production** frontend and API with roughly 255 commits of new code. That
includes schema migrations the production database has never applied (the services do not run migrations on deploy).
This could break the live service. Your brief says a public deployment or a production database migration is not
automatically authorised by the push permission, and earlier rounds forbade overwriting production. So the push is held.

**To release safely, choose one:**

1. **Turn off auto-deploy first.**
   - In Render (service `secondseat-api` → Settings → Auto-Deploy: Off) and in Vercel (project → Settings → Git →
     Ignored Build Step, or disconnect).
   - Then tell Claude "auto-deploy is off": it runs `git push origin main` (fast-forward, no force) and checks the CI
     status.
2. **Accept the production redeploy explicitly.** Say so, and it plans the production database migration first.
3. **Push the feature branch only:** `git push origin r10-orb-product-completion`. This triggers neither CI nor any
   deploy, and gives judges a link.

The local `main` already points at the release, so option 1 or 2 is a single `git push origin main`.

## CI

Nothing was pushed, so no CI run exists. CI (`.github/workflows/ci.yml`) would run on a push to `main`.
