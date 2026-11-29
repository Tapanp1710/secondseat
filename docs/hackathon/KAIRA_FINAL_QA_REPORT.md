# Kaira final QA report (30 Nov 2026)

Branch `r10-orb-product-completion`, from `r10-hardened-final` (recovery tag `r10-pre-orb-f7996ef`). Synthetic data
only. Logs are in `E:\kaira-r10-logs`.

## Results

| Suite | Command | Result |
|---|---|---|
| Web unit (Vitest) | `cd apps/sunday && npx vitest run` | **223 / 223** (18 files; new: orbVisual 15, micLevel 9, voiceLineController 15, orbState +7) |
| Types / lint | `npx tsc --noEmit` / `npx next lint` | clean / clean |
| Production web build | `next build` inside `deploy/kaira/Dockerfile.web` (kaira-video and kaira-test stacks) | succeeded |
| Browser, full suite, separate Docker stack from this code | `KAIRA_WEB_PORT=3310 docker compose -p kaira-test -f docker-compose.kaira.yml -f docker-compose.kaira.test.yml up -d --build`, then `E2E_BASE_URL=http://127.0.0.1:3310 E2E_PASSWORD=KairaDemo-2026 NEGOTIATION_WAV=<missing> npx playwright test` | **51 passed, 2 skipped, 0 failed** (all 53 ran). Skips: `demo-recording` (the demo WAV is not in the web image) and `live-voice` (needs a real server speech model) |
| New orb / microphone browser tests (**mocked mic**) | `npx playwright test e2e/orb-voice.spec.ts` | **7 / 7** |
| Backend full suite (fresh-seeded Postgres 17 test container) | `cd apps/api && . testenv.sh && python -m pytest -q tests --deselect tests/test_seed_integrity.py`, plus `test_seed_integrity.py` with the seeder URL | **4138 passed, 2 failed, 19 skipped, 6 xfailed** (20.4 min) + seed integrity 33/33. Failures: the known historical `blind5` baseline (unchanged), and `test_kaira_branding` flagging the old product name in two report lines written into the previous release's docs after its backend run (`FINAL_VERIFICATION_REPORT.md:27`, `TEST_RESULTS.md:100`); fixed ("Kaira demo-shop seed") and re-run: `test_kaira_branding.py` 7/7. Net: **4139 passed, 1 known failure**. No backend code changed this round |
| Orb resources (CDP, headless) | `node e2e/orb-perf.mjs` | At rest 5.1% main-thread busy and 60 ms script per 10 s; listening (mocked analyser) 15.3% and 215 ms; after stop 0 live tracks and the AudioContext closed; no animation frames on pages without the orb |
| Video files | ffprobe and full decode, frames viewed | Both OK (KAIRA_VIDEO_QA.md) |

Two first-run failures of the new orb tests were **test** assumptions about a fresh shop (pending decisions left by
other specs; absolute stock numbers). They were fixed to compare against the real shop state and passed in the complete
re-run. No product code was changed for them.

## What the voice tests prove, and what they do not

- **Proven with mocks in a real browser:**
  - no microphone request on page load;
  - the microphone opens only from *Speak*, the orb shows *waiting for permission* until the recogniser reports audio,
    then *listening*;
  - exactly one metering stream, opened after permission;
  - pause and stop release the tracks and close the AudioContext;
  - permission denied gives a clear state, and typing still works;
  - a double click opens one recogniser and adds one line;
  - leaving the page releases the microphone;
  - *approved* is shown only after the server confirms, and *applied* only after the database read-back;
  - reduced motion is honoured;
  - the 390×844 layout has no overflow and the targets are at least 44 px.
- **Not proven:**
  - a physical microphone;
  - the browser's real speech service in Telugu, Hindi or English;
  - Wispr Flow dictation.

  These need the owner's hardware: A2 in FINAL_OWNER_ACTIONS.md, KAIRA_DEMO_RUNBOOK.md.

## Workflows exercised end to end on the real app

The counter haggle through to an approved sale was exercised in the e2e suites and in both video recordings:
- stock 55.5 → 51.5 kg, revenue +₹152;
- a replayed confirmation refused;
- persistence after reload;
- Ask answers from the records;
- a change request refused by Ask.

Also exercised: the decisions flows (clarify, edit, reject), orders traceability, inventory movements, operations,
memory, notifications, the WovenWhale meetings capture, privacy redaction, and security (in the backend suites).

## Known limitations

- Customers, credit, payments, expenses and kirana follow-ups are **not implemented** (KAIRA_FINAL_BASELINE.md). They
  are not shown in the videos.
- Live microphone, the speech service and Wispr Flow have not been tested on real hardware.
- The held-out negotiation accuracy is unchanged (10/25 and 9/30 fully solved), which is why every sale needs the owner's
  approval.
- The known historical `blind5` backend failure is unchanged.
- At rest, the orb loop still wakes about 60 times a second while drawing about 20 frames (measured above).
- Server live capture is off in Docker.
