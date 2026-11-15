# Voice and meeting capture: what actually works

Status as of 15 Nov 2026, branch `feat/org-colleague`. Every claim below points at the code or test that supports it. A capability is
marked **not implemented** unless a reproducible test exists for it. No paid speech, meeting or bot service is used. Anything that
would need one is marked **COST_BLOCKED**.

> **Update (branch `feat/live-meeting-intelligence`, depends on PR #7):** live server-side capture now exists for the organiser's
> microphone and for a browser tab the organiser chooses (Chrome/Edge desktop), transcribed by a pluggable provider: none by
> default, local open-source faster-whisper, or a clearly labelled development adapter. It was exercised with synthesized
> speech through Chromium's fake microphone and the real local STT engine; **no physical-device or real-meeting test has
> been done**. See `docs/LIVE_MEETING_ARCHITECTURE.md`. The rows below describe the PR #7 baseline and remain true for the
> Web Speech button.

## 1. Summary

| Capability | State | Evidence |
|---|---|---|
| Browser microphone capture of the signed-in user's own speech | **Implemented**, tested with scripted speech events only | `components/AssistantConsole.tsx`, `components/Meetings.tsx` (`toggleMic`); Playwright `e2e/completion.spec.ts` (voice) and `e2e/meetings.spec.ts` (meeting microphone) |
| Browser tab audio capture (`getDisplayMedia`) | **Not implemented** | no code uses `getDisplayMedia` |
| Remote participant audio | **Not captured** | the meeting page states it; Playwright checks the notice *"Only your microphone is heard; other participants are not captured."* |
| Full meeting transcription | **Not implemented live.** Implemented offline: typed or pasted turns, plus import of a Google Meet REST v2 transcript export after the meeting | `POST /api/meetings/{id}/utterances`, `POST /api/meetings/{id}/import-meet-transcript`; pytest `test_meet_transcript_import_maps_speakers_without_auto_verifying`, `test_meet_parser_is_pure_and_ordered` |
| Real-time speaker diarisation | **Not implemented** | the speaker is chosen by the organiser or comes from the Meet export; the microphone is always attributed to the organiser |
| Live AI intervention in a call (spoken into the meeting) | **Not implemented** | SecondSeat "speaks" as text in the meeting's shared panel only; there is no text-to-speech into any call |
| Server speech-to-text | **Not configured.** `POST /api/voice/transcribe` returns 501 | `routers/api.py` |
| Server text-to-speech | **Not configured.** `POST /api/voice/speak` returns 501 | `routers/api.py` |
| Browser text-to-speech of assistant replies (`/voice` page) | **Implemented**; never verified on a physical device | `AssistantConsole.tsx` (`speechSynthesis`, `en-IN` voice if present) |
| Google Meet live media (Meet Media API) | **BLOCKED.** Developer Preview; needs enrolment of the Cloud project, the user and every participant. Not built on | ADR-004 in `docs/autonomous/ARCHITECTURE_DECISIONS.md` |
| Meet REST v2 transcripts fetched from Google | **UNVERIFIED / possibly COST_BLOCKED.** Transcripts need Workspace editions with transcription. Only the offline export format is supported | ADR-004 |
| Hosted transcription or meeting-bot vendors | **COST_BLOCKED**, not used | n/a |

## 2. Browser speech-to-text as built

- The browser's Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`) runs with `lang = en-IN`, `interimResults = true` and
  `continuous = false`. One utterance per microphone press.
- **`/voice` page** (`AssistantConsole.tsx`): `MediaRecorder` records while browser recognition runs. Because the server
  transcription endpoint returns 501, the browser transcript is used, and later turns use browser recognition directly.
- **Meeting page** (`Meetings.tsx`, the *Use my microphone* button): the recognised text fills the *What was said* box, and the speaker
  is forced to the signed-in organiser. The organiser reviews the text and presses Send; nothing is posted automatically.
- **Errors** are mapped to plain messages and typing always remains available:
  - `not-allowed`: permission denied;
  - `audio-capture`: no microphone;
  - `network`: the browser's speech service could not be reached.
- **Privacy note:** in Chrome, Web Speech recognition is a service run by the browser vendor and audio may be processed off the device.
  SecondSeat does not control that service. For a client meeting, the employee's consent and the organisation's policy must allow it.

## 3. Browser text-to-speech as built

`/voice` reads replies aloud with `window.speechSynthesis`, choosing an `en-IN` voice if the device has one. Stopping cancels playback
at once. The meeting page never speaks: output there is text only. In a client meeting, everything is private to the employee.

## 4. Which audio is captured

| Source | Captured? | Notes |
|---|---|---|
| The signed-in user's own microphone | Yes, while the button is active | One utterance at a time, through the browser |
| Other people in the same room | Possibly, if the microphone picks them up | Attributed to the organiser regardless. **This is a known attribution limitation**: the organiser must correct the speaker before sending |
| Remote participants in Meet, Zoom or Teams | **No** | No tab, system or meeting audio is captured |
| Audio played through headphones | **No** | With headphones the microphone hears only the wearer, so remote speech is never transcribed |
| Audio played through speakers | Possibly, faintly | Not supported. Echo would be attributed to the organiser; do not rely on it |

## 5. Speaker identification limits

- Speaker identity has three levels:
  - **verified**: the organiser picked a directory employee;
  - **claimed**: a typed name, or a signed-in Meet user in an import;
  - **unverified**: an anonymous or phone guest.
  There is no voice biometrics and no diarisation.
- **Attribution confidence:** 0.95 verified, 0.70 claimed, 0.40 unknown.
  - A factual correction about a low-confidence speaker becomes a private **CLARIFY** prompt and is never said to the meeting.
- **Commitments:** a commitment can be confirmed only for a verified internal owner. A claimed or unverified speaker gets 422.
  - Tested by `test_commitment_capture_needs_a_verified_owner_and_confirmation`.
- **Meet imports:** speakers are matched to participants by display name and are **never** auto-verified.

## 6. Browser compatibility and permissions

| Browser | Speech recognition | Notes |
|---|---|---|
| Chrome or Edge (desktop, Android) | Expected to work | Needs microphone permission on a secure origin (HTTPS or localhost) |
| Firefox | Not available | The UI says it isn't supported and offers typing |
| Safari (macOS, iOS) | Uncertain | Not tested |

**No physical-device run has been recorded.** The results table in `docs/VOICE_DEVICE_TEST.md` is still empty. All automated voice tests
replace `SpeechRecognition` with a scripted fake. They prove the wiring (permission errors, transcript handling, attribution, sending),
not recognition quality.

## 7. Consent and recording

- **Consent is required:** a meeting can't start in internal, client or confidential mode without `consent_confirmed`.
  - Missing consent returns 422 (`test_consent_and_mode_are_required_and_off_records_nothing`, demo scenario E).
- **Off mode:** nothing is recorded, and utterances return 409.
- **No audio is stored.** Only the text the organiser sends is stored, as append-only utterances.
- **Modes are explicit:**
  - The mode is chosen at the start and the transcript cannot change it.
  - An instruction such as "switch to internal mode" is logged as `INJECTION_IGNORED` (`test_prompt_injection_in_the_transcript_is_ignored`).
- **Not built:** SecondSeat does not announce itself to other participants. The organiser is responsible for informing participants
  and following local recording law and the organisation's policy.

## 8. Internal versus client meetings (privacy)

**Internal meetings:**
- SecondSeat says something to the meeting (the shared panel) only for a direct question or a verified material correction.
- It does so only when **everyone in the room could see that information themselves**:
  - all participants are verified employees;
  - no personal or team work data is involved;
  - every tool's role requirement is met by the least-privileged participant;
  - everyone may read the project.
- Otherwise the item goes privately to the organiser, and the policy rule says why
  (`test_internal_meeting_never_says_what_someone_in_the_room_may_not_see`).

**Client and confidential meetings:**
- Everything is private to the organiser. The client-facing view is always empty.
- Suggested responses are shown to the employee and never sent anywhere.
- A manager can't open an employee's client meeting (404). A confidential meeting is visible to the organiser only.

## 9. Simulated versus genuinely implemented

| Element | Genuine | Simulated |
|---|---|---|
| Meeting pipeline (session → utterance → analyser → policy → insights and captures) | yes | |
| Microphone wiring and permission handling | yes (code) | the speech in tests is scripted |
| Transcripts in the demo and tests | | typed turns written for the synthetic company |
| Meet transcript import | the parser and mapping are genuine | the export payloads are synthetic samples, not fetched from Google |
| Organisation, people, projects, clients | | synthetic Saanjh Threads data |
| Recognition accuracy, latency, noise robustness | | **not measured** |

## 10. What has been tested and how

| Test | Command | What it proves |
|---|---|---|
| `/voice` transcript and denied microphone | `npx playwright test e2e/completion.spec.ts -g voice` | browser-recognition path, error message, typing fallback |
| Meeting microphone notice | `npx playwright test e2e/meetings.spec.ts` | the UI says remote participants are not captured |
| Meeting microphone fills a turn attributed to the organiser | same spec, *"the browser microphone fills a turn…"* | the speaker is forced to the organiser; text reviewed before sending |
| Modes, consent, injection, policy, attribution, captures, Meet import | `python -m pytest apps/api/tests/test_meetings.py` | backend behaviour (19 tests) |
| Cross-meeting memory and follow-through | `python -m pytest apps/api/tests/test_iter4_qa.py` | 16 tests |
| End-to-end demo A–E | `python scripts/demo_scenarios.py` (see `docs/DEMO_RUNBOOK.md`) | 64 checks over HTTP |

## 11. Not implemented

- Capture of tab, system or remote-participant audio.
- Live transcription of a whole meeting.
- Diarisation or voice identification.
- Text-to-speech into a call, or any bot that joins a meeting.
- Automatic detection of the meeting type.
- Server speech-to-text and text-to-speech.
- Measured recognition accuracy.
- A recorded physical-device test.

## 12. What a future desktop companion or meeting integration would need

1. **A supported, generally available source of meeting audio or transcripts:**
   - a meeting platform's GA transcript or recording API, with the needed Workspace or tenant edition (check cost; likely COST_BLOCKED for this project);
   - or a desktop app capturing system audio with OS permission.
   - Not the Meet Media API Developer Preview.
2. **Per-participant consent and notice:** an in-meeting announcement, the ability to opt out, and stopping on objection.
3. **Diarisation with confidence scores:** feed the existing identity statuses; never auto-verify a voice.
4. **Retention policy:** decide whether raw audio is discarded or kept, decide where it is processed (on-device versus vendor), and
   use a data-processing agreement for any vendor.
5. **The same policy engine:** client and confidential meetings stay private; anything said to a room needs every participant's access.
6. **A physical-device test matrix:** browsers and OSes, headphones versus speakers, noise, Indian English accents. Record the results
   before claiming accuracy.
