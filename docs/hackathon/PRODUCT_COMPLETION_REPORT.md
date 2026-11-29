# Product completion report: voice orb and voice experience (30 Nov 2026)

**Status: PRODUCT_ENGINEERING_COMPLETE_WITH_DISCLOSED_LIMITATIONS**

This covers **local product completion** only. Competition submission is separate and is still not done
(FINAL_SUBMISSION_REPORT.md, FINAL_OWNER_ACTIONS.md).

| Item | Value |
|---|---|
| Start | `f7996ef` on `r10-final-hardening` (release `r10-hardened-final`); recovery tag `r10-pre-orb-f7996ef` |
| Branch | `r10-orb-product-completion` |
| Final commit and tag | see KAIRA_FINAL_RELEASE_NOTES.md |
| Agents | Orb visual, voice lifecycle, UX audit (stopped by an account usage limit before reporting), tests (stopped by the same limit; the coordinator wrote the browser tests). The coordinator owned the contract (`lib/orbState.ts`), integration, regression, video and docs |

## Orb design

The orb (`components/Orb.tsx`, pure maths in `lib/orbVisual.ts`) is a canvas-2D sphere built in layers:
- core highlight, body and rim light;
- inner energy that drifts;
- outer rings and a halo;
- while listening, a waveform ring and particles.

It uses no WebGL and adds no dependency. Each state has its own colour **and** a shape or glyph, so colour is never the
only signal:

| State | Look | Set only when |
|---|---|---|
| idle | calm blue, slow breathing | nothing is happening; mic off |
| requesting_permission | ring pulsing outward, mic glyph | *Speak* was pressed and the browser has not answered |
| listening | waveform ring and particles that follow the smoothed audio level | the browser recogniser reported audio (or server capture is live) |
| paused | grey, pause glyph, no motion | the user paused; mic released |
| processing | violet, orbiting comet arcs | a request or server job is in flight |
| understanding | teal ripple | the server just returned more negotiations or decisions (1.5 s) |
| confirmation | steady amber halo, dashed ring | decisions are pending on the server ("Awaiting owner approval") |
| approved | green burst, check glyph | the confirm request returned success (2 s) |
| applied | calm green double ring | stock and revenue were read back from the database |
| permission_denied | red broken ring, slashed mic, no motion | the browser refused the microphone |
| error | red, warning glyph, gentle flicker | a real error; the message and Retry are shown |

The status line under the orb (`role=status`) and the orb are rendered from the same state
(`lib/orbState.ts` `ORB_STATUS_TEXT`).

## Audio reactivity and microphone privacy

- **Browser *Speak* path:** the microphone opens **only** when *Speak* is pressed (`lib/voiceLine.ts`).
  - After the recogniser reports that audio has started (so permission is already granted, and there is no second
    prompt), `lib/micLevel.ts` opens one metering stream into an `AnalyserNode`.
  - The orb reads the smoothed RMS level inside its own animation frame.
  - Nothing is recorded, stored or uploaded for the orb.
  - Pause, stop, the end of the conversation, unmount and a track ending all stop the tracks and close the AudioContext.
- **Server live-capture path:** the orb reuses the existing level from `LiveCaptureSession`, with no second stream.
- **Without Web Audio:** the orb shows a gentle non-reactive listening pulse.
- **Not added:** wake word, background listening, auto-start and text-to-speech. Kaira never speaks.
- **Controls:**
  - *Speak this line*, *Pause the microphone*, *Resume the microphone*, *Stop the microphone*;
  - "● Microphone on mm:ss" shown only while the mic is on.

## Accessibility, mobile and performance

- **Accessibility:**
  - the orb canvas has `role=img` with a state-specific name, and the status text is announced;
  - with reduced motion each state change draws one still frame (a browser test checks this);
  - touch targets are at least 44 px.
- **Mobile 390×844:** no horizontal overflow, the orb fits, and the Speak target is at least 44 px (browser test).
- **Performance, measured** (KAIRA_FINAL_QA_REPORT.md):
  - at rest 5.1% main-thread busy in headless Chromium, and listening 15.3%;
  - after stop, 0 live tracks and the context is closed;
  - no animation frames off the counter.
  - **Limitation:** at rest the loop still wakes about 60 times a second while drawing about 20 frames.

## Tests

- **Added:**
  - `tests/orbVisual.test.ts` (15);
  - `tests/micLevel.test.ts` (9);
  - `tests/voiceLineController.test.ts` (15);
  - `tests/orbState.test.ts` (+7);
  - `e2e/orb-voice.spec.ts` (7, **mocked mic**).
- **Executed:** see KAIRA_FINAL_QA_REPORT.md. Web 223/223, browser 51 passed / 2 skipped / 0 failed, backend in that
  report.

## Still needing the owner

These are physical checks, not engineering:
- a real microphone with *Speak* in Telugu, Hindi and English;
- Wispr Flow;
- the orb's reaction to a real voice.

Deployment, the repository push and submission were deliberately not done in this round (see
KAIRA_FINAL_RELEASE_NOTES.md for the `main` push blocker).
