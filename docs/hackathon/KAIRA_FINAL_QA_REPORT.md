# KAIRA: final QA report (Round 2 submission release)

Date: 30 Nov 2026. Branch `r10-glass-ui`. App code at `286cd4b` (head of the release commits `4cbbdb5`, `38b426f`,
`b3b784b`, `5d0e0c7`, `286cd4b` on top of `origin/main` `99e1f80`). The documentation and video tooling in this release
change no application code. The tag `r10-product-complete` (`1df03f7`) is unchanged. The previous round's report is in
git history.

All tests ran locally against the Docker test stack or the local test database. **No test ran against production, and
nothing was deployed.**

## Results

| Area | Command | Result |
|---|---|---|
| Type check (web) | `npx tsc --noEmit` (apps/sunday) | clean |
| Lint (web) | `npm run lint` (apps/sunday) | clean |
| Unit tests (web) | `npx vitest run` | **228 / 228 passed** (19 files) |
| Production build (web) | `npx next build` | succeeded |
| End-to-end (web, Playwright) | `npx playwright test` against the test stack (port 3310, image built from `5d0e0c7`, app code identical to `286cd4b`) | **55 passed, 2 skipped, 0 failed** (57 tests, 16 files) |
| Orb page stability | `npx playwright test e2e/orb-page.spec.ts --repeat-each=4` | **16 / 16 passed** |
| API security | `pytest tests/test_api_security.py` | **39 passed** |
| Backend full suite | `pytest -q tests --deselect tests/test_seed_integrity.py -o faulthandler_timeout=300` (local test DB `kaira_r10`, 127.0.0.1:54410) | **4124 passed, 2 failed, 33 skipped, 33 deselected, 6 xfailed** (1 h 15 min) |

### The two skipped end-to-end tests
- `demo-recording.spec`: needs the server-side speech recognition provider, which is off in the local demo (`LIVE_STT_PROVIDER=none`).
- `live-voice.spec`: needs recorded WAV files and a live speech provider.

### The two backend failures (neither is caused by this release: the release range changes no backend code)
1. `test_sunday_r5_blind5_eval.py::test_blind5_negotiations_no_more_failures`: the known evaluation baseline. It was
   also the failure in the previous release's run (4138 passed, 2 failed).
2. `test_sunday_r7_ask.py::test_a_pending_decision_whose_price_was_never_accepted_is_labelled_not_agreed_in_ask`: also
   fails when run alone. The cause is **data left in the reused local test database**, not a code change. Ask lists the
   oldest 8 open decisions (`reasoning.py`, `order by created_at` and `op[:8]`); that code was last changed on 19 Nov.
   After many suite runs the test database holds 10 open soap decisions, so the decision the test creates falls outside
   the 8 shown. The answer still states the full count ("10 sale decision(s) are still waiting for you"). The test
   database was **not** wiped, because existing data must be preserved. Product note: when more than 8 decisions are
   open, Ask names only the oldest 8.

`test_seed_integrity.py` is deselected: it checks the pristine seed and doesn't apply to a test database used for many runs.

## Video checks

| File | Duration | Format | Checks |
|---|---|---|---|
| `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` | 2:52.5 | 1920×1080, 30 fps, H.264, AAC 48 kHz stereo | decodes without errors; audio is genuine silence (mean −91 dB), ready for human narration; captions fade; the counter scenes carry "Lines typed into the Speak box for this recording (no live microphone)" |
| `artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt` | 22 cues, ends 02:51.26 | SRT | inside the video length; timings come from the cut's own timeline |
| `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` | 6:15 | 1920×1080, 30 fps | supporting walkthrough, kept unchanged |

The cut removes only still holds (`docs/hackathon/video/cut_main.py`, `CUTS`). Each cut lies inside a stretch where the
screen doesn't change, which was checked frame by frame on both sides. Every frame is the real app rendered by
Chrome. There is no generated footage and no synthetic voice.

The ₹152 result shown in the video was checked on screen: 4 kg × ₹38/kg = ₹152; Potatoes 55.5 kg → 51.5 kg; revenue today +₹152.

## Project document

`artifacts/submission/KAIRA_Project_Description_Submission.pdf` was built from `KAIRA_PROJECT_DESCRIPTION.md` by
`docs/hackathon/pdf/build_pdf.mjs`. Each page was rendered to an image and inspected.

## Not tested (must not be claimed)

- **Physical-device microphone tests** in Telugu, Hindi or English were **not** run. In the video, the counter lines are
  typed into the Speak box.
- **Wispr Flow** usage evidence: only the owner can provide it.
- **Live deployment** of this release: not deployed, not authorised.
- Customer credit, payments and expenses are **not implemented**.

## Deployment safety

- No deployment was triggered. No environment variables, database settings, migrations or production data were touched.
- Repository files: `vercel.json` (root and apps/web) sets `main` deploymentEnabled false; `render.yaml` sets
  `autoDeployTrigger: "off"`. CI on push to `main` runs tests only. The scheduled workflows are unchanged.
- **The live platform settings could not be verified** (the Render dashboard/API is not reachable from this environment,
  and the connected Vercel account doesn't show the project). Per the release instructions, the release has **not** been
  pushed to `main`. See KAIRA_SUBMISSION_CHECKLIST.md.
