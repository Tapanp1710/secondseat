# Voice: real-device test procedure

**Status: NOT VERIFIED on a physical device.** Voice is covered only by Playwright tests with scripted speech
events (`apps/web/e2e/completion.spec.ts`). Don't describe it as verified until at least one row of the
results table below is filled in from a real run.

## How voice works in production
- **Page:** `/voice` (`apps/web/components/AssistantConsole.tsx`, mode `voice`).
- **Speech to text:**
  - On a microphone tap, the page records with `MediaRecorder` and runs the browser's `SpeechRecognition`
    (`lang = en-IN`) alongside it for a live transcript.
  - Production has no server STT, so `POST /api/voice/transcribe` returns **501**. The page then uses the
    browser transcript and shows *"Server transcription is unavailable; using browser speech recognition."*
  - After that 501, the page uses browser recognition only for the rest of the session.
- **Text to speech:** the server also returns 501, so replies are read aloud with `speechSynthesis`, using an
  `en-IN` voice if the device has one.
- **Answers:** they come from the deterministic planner (`LLM_PROVIDER=none`), the same as the text channel.
  The message is stored with `channel = 'voice'`.
- **Expected browser support:** Chrome or Edge on desktop and Android support `SpeechRecognition`.
  Firefox does not, and should show *"Voice input is not supported in this browser. Please type instead."*
  Safari on iOS or macOS is uncertain: record whatever happens.

## Before you start
- Use a physical device with a working microphone and speakers or headphones, in a quiet room.
- Open https://secondseat-web.vercel.app. If the backend is asleep, the first request can take about 50 s.
- Sign in with a demo account that is **not** `guest.viewer`, e.g. the analyst account.
  - Get the password from the owner out of band. Never write it into this document or the results table.

## Steps and expected results

| # | Step | Expected |
|---|---|---|
| 1 | Open **Voice** in the navigation. | The status line reads *"Ready. Tap the microphone and speak."* |
| 2 | Tap the microphone. | The browser asks for microphone permission. |
| 3 | Allow the permission and say: *"Which supplier is least reliable?"* | The state becomes *listening* and the live transcript appears as you speak. |
| 4 | Stop speaking, or tap stop. | The state becomes *processing*, and a notice says server transcription is unavailable and browser speech recognition is used. |
| 5 | Wait for the reply. | A reply appears with evidence and is read aloud. *Speaking* shows while audio plays. |
| 6 | Tap stop (square) while it is speaking. | Playback stops at once. |
| 7 | Tap the microphone again and ask: *"What is our revenue forecast for next week?"* | The second turn goes to browser recognition directly. The reply cites the ledger forecast and its interval. |
| 8 | Deny microphone permission (site settings), reload, and tap the microphone. | *"Microphone permission was denied… type instead."* is shown. Typing still works. |
| 9 | Look at the **Recent conversations** panel on the same page and open the conversation. | The conversation is listed, and the voice turns are present. |
| 10 | Optional: repeat in Firefox. | The "not supported… type instead" message is shown, with no crash. |

**Pass criteria:** on the device under test, steps 1–9 pass. A wrong transcript caused by accent or noise is
recorded as a note, not a failure, as long as the page shows what it heard and the user can correct it by typing.

## Results (fill in after each real run)

| Date (UTC) | Device / OS | Browser + version | Steps passed | Transcript accuracy notes | Tester | Frontend commit |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — |

The frontend commit is on the Vercel deployment page, or `git rev-parse --short origin/main` at test time.
After a passing row is added, update the voice line in `POST_RELEASE_STABILITY_REPORT.md`
and `TECHNICAL_ROADMAP.md` item 7.
