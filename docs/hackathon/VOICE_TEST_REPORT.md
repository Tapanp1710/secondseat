# Kaira voice input: test report (R10 final)

Branch `hackathon/sunday-autonomous-build`, HEAD `f5ec393`. Tested 2026-11-29 against the local Docker demo
(http://localhost:3300) with headless Chromium (Playwright). **No physical microphone was used, and Wispr Flow was not
tested.** No result below shows that live speech recognition works with a real voice.

## 1. The five input paths (kept apart on purpose)

| Path | What it is | Where | What was tested here |
|---|---|---|---|
| A. Browser Web Speech API | `webkitSpeechRecognition` in Chrome/Edge. The browser's own online service turns speech into text, and Kaira receives only the text the person adds. | `components/VoiceLine.tsx` (Counter "Speak"), `components/MicButton.tsx` (Ask), `lib/speech.ts` | The UI logic, driven by a **fake** recogniser injected with `page.addInitScript`. Real recognition quality and real permission prompts can only be tested with a microphone (section 4). |
| B. Wispr Flow / OS dictation | The OS dictation tool types text into whichever box has focus. Kaira has **no Wispr Flow API integration** and cannot tell dictated text from typed text. | the Counter textarea `#voice-line-text` and the Ask input | Only simulated: Playwright `keyboard.insertText` into the focused box. Wispr Flow itself was not run. |
| C. Keyboard | Typing into the same box, then Add or Ctrl+Enter | same | Tested |
| D. Sample replay | A written script sent line by line as `origin: demo_script` ("A written sample, not a recording and not live") | `app/b/[biz]/counter/page.tsx` (SAMPLE, `runScript`) | Not re-run here: it is covered by `e2e/r10-voice-ledger.spec.ts`, which ends a conversation and confirms a decision, and this agent may do neither |
| E. Server STT (live microphone stream / uploaded audio) | `useLiveCapture` → `/live` → `secondseat/live/stt.py` (dev_fixture / Sarvam / faster-whisper); upload → `sunday/live.py:upload` | Counter "Start listening", DemoRecording panel | In Docker the provider is `none`. "Start listening" returns 503 and the page shows "Speech recognition is not available on this server. Use the scripted input instead." The DemoRecording panel is hidden because `/demo/counter_clear.wav` returns 404. Speaker verification (`speaker.py`) only runs on this path, so it was not exercised. |

## 2. Test matrix

Evidence: `E:\kaira-qa\voice\results.json` (raw PASS/FAIL lines), screenshots in `E:\kaira-qa\voice\*.png`, and the
stored rows in `E:\kaira-qa\voice\utterances.json`. Test conversation: `b9a6db45-e73b-4363-a516-de630da12272`
("Voice QA (agent voice) - do not end"). It was left **active** and was not ended. Utterances 16–21 are this agent's.
Utterances 22–23 (tomato lines) were added later by another process, because this was the only active counter
conversation at the time.

| # | Test | Method | Executed | Result | Evidence |
|---|---|---|---|---|---|
| 1 | te-IN: interim then final | fake recogniser, Counter | yes | PASS. `rec.lang=te-IN`, continuous, interimResults. The interim text shows in italics and the box stays empty until the result is final. The final text lands in the box with the badge "Heard by browser speech". | lang-te-IN.png |
| 2 | hi-IN interim → final | same | yes | PASS | lang-hi-IN.png |
| 3 | en-IN interim → final | same | yes | PASS | lang-en-IN.png |
| 4 | Language select disabled while listening (all three) | same | yes | PASS. Disabled while on, enabled after Stop. | results.json |
| 5 | Two final results in one session | fake: `["नमस्ते जी",final],["आप कैसे हैं",final]` | yes | **FAIL.** The box shows `नमस्ते जीआप कैसे हैं` (no space between the results). See D1. | results.json |
| 6 | Empty result (empty final, zero results) | fake | yes | PASS. Existing text is kept and there are no page errors. | results.json |
| 7 | `not-allowed` | fake onerror + onend | yes | PASS. Shows "Microphone permission was refused…", and the Speak button comes back. | error-not-allowed.png |
| 8 | `no-speech` | same | yes | PASS. "No speech was heard…" | results.json |
| 9 | `network` | same | yes | PASS. "…speech service could not be reached (it needs the internet)…" | results.json |
| 10 | `audio-capture`, `aborted` | same | yes | PASS. "No microphone was found…" for audio-capture. `aborted` stays silent. | results.json |
| 11 | onend interruption (Chrome ends the session itself) | fake: final + pending interim, then onend | yes | PASS with caveat. The final text is kept and the UI leaves listening mode. There is no auto-restart, so the person taps again. The pending interim words are dropped. See D5. | results.json |
| 12 | Stop then restart, three sessions append | fake | yes | PASS. Box reads `first part second part third`, with a new recogniser per start. | results.json |
| 13 | Edit the box while still listening, then a new final arrives | fake | yes | **FAIL.** The edit is overwritten: `base onetwo`. See D2 (and D1). | results.json |
| 14 | Correct the recognised text before Add | fake final, then the text is edited, then Add | yes | PASS. The stored text is the corrected text, `speaker_role=customer`, and the badge switches to "Typed / dictated". | GET conversation, utt 16 |
| 15 | Double-click Add (real mouse dblclick) | Playwright `dblclick` | yes | PASS. Exactly **one** utterance (1→2), verified via `GET /api/sunday/b/kirana/conversations/<id>` | utt 17 |
| 16 | Two activations in the same task | `btn.click(); btn.click()` in one `evaluate` | yes | **FAIL.** Two utterances were created (ids 18, 19). See D3. | utt 18–19 |
| 17 | Ctrl+Enter pressed twice | Playwright `press` ×2 | yes | PASS. One utterance. | utt 20 |
| 18 | Speaker toggle alternation | Add customer → label "Add as Me (shopkeeper)" → Add → "Add as Customer". A manual choice is respected. | yes | PASS | utt 16, 17 |
| 19 | Add while still listening, then a late final arrives after stop() | fake | yes | PASS. "Good evening" is stored once and the box stays empty. | utt 21, add-while-listening.png |
| 20 | `start()` throws | fake throws InvalidStateError | yes | PASS with caveat. The UI does not get stuck, but it shows the raw message "InvalidStateError: already started". See D7. | results.json |
| 21 | OS dictation into the focused box | `keyboard.insertText` (simulation of B) | yes | PASS. Telugu text lands in the box with the badge "Typed / dictated". **Not a Wispr Flow test.** | results.json |
| 22 | Ask MicButton: onFinal auto-asks | fake, te-IN, interim then final then onend | yes | PASS. continuous=false, select disabled while on, the box fills with interim and then final text. No request is sent before onend, then exactly one POST ask `{"question":"ఈరోజు ఎంత అమ్మాను?"}` | ask-mic.png |
| 23 | Ask: Stop with only an interim result | fake | yes | **FAIL.** It auto-asks the fragment `"how much did"`. See D4. | results.json |
| 24 | Ask: `no-speech` | fake | yes | PASS. No request is sent and an alert is shown. | results.json |
| 25 | Ask: `network` error after an interim | fake | yes | **FAIL.** It auto-asks the fragment `"stock of"` even though recognition failed. See D4. | results.json |
| 26 | No Speech API: Counter | init script removes both constructors | yes | PASS. Shows "This browser has no built-in speech recognition (use Chrome or Edge). Typing and OS dictation such as Wispr Flow still work in the box." Speak is disabled and the box stays enabled. | noapi-counter.png |
| 27 | No Speech API: Ask | same | yes | PASS with caveat. The mic button is hidden and typing works, but **no fallback text** is shown. See D6. | results.json |
| 28 | Server STT status | `GET /api/sunday/live/provider` | yes | `{"provider":"none","ready":false,"detail":"Live transcription is not configured on this server."}` | results.json |
| 29 | "Start listening" in Docker (fake media device, mic permission granted) | Playwright, `--use-fake-device-for-media-stream` | yes | PASS (honest failure). `POST …/live` returns 503 and the page shows "Speech recognition is not available on this server…". No utterance is created. | start-listening-503.png |
| 30 | Uploaded audio (DemoRecording) | HEAD `/demo/counter_clear.wav` | yes | 404, so the panel is not rendered in Docker. The upload path is untestable here. | — |
| 31 | No uncaught page errors during the counter run | `pageerror` listener | yes | PASS (0) | results.json |
| 32 | Spoken-counter NLU, 9 forms × 3 tests (te/hi script, romanised, number words, no punctuation) | `python -m pytest apps/api/tests/test_sunday_r10_spoken_counter.py -q -p no:cacheprovider` (venv, DB-free) | yes | **27 passed** in 4.3 s | terminal |
| 33 | Front-end unit tests: voiceflow, audio, audio_lifecycle, neverSpeaks | `npx vitest run …` (already installed, no install or build) | yes | **38 passed** (4 files) | terminal |
| 34 | Real voice, Chrome, te/hi/en | physical microphone | **no** | not tested: no microphone here | section 4 |
| 35 | Real permission prompt and denial | physical browser | **no** | only the error-code handling was tested (#7) | section 4 |
| 36 | Wispr Flow into the Counter and Ask boxes | Wispr Flow on the owner's PC | **no** | not tested | section 4 |
| 37 | Server STT with a real provider (Sarvam / faster-whisper), speaker verification | needs a key or model, outside Docker | **no** | provider is off in Docker | — |

Headless Chromium does expose `webkitSpeechRecognition` (typeof `function`), but it has no microphone, so the
native object was not exercised.

## 3. Defects

| ID | Sev | Location | Repro | Proposed minimal fix |
|---|---|---|---|---|
| D1 | Medium | `apps/sunday/lib/speech.ts:205` (`final += t`) | One session returns two final results, and the second has no leading space (common for te/hi). The box reads `नमस्ते जीआप कैसे हैं`. Words get glued together and the parser may misread quantities or prices. | Join with a space: `if (r.isFinal) final += ' ' + t; else interim += ' ' + t;` (the existing `tidy()` collapses the extra spaces). Add a unit case to `tests/voiceflow.test.ts`. |
| D2 | Medium | `apps/sunday/components/VoiceLine.tsx:36,39,93` | Start Speak, get a final result, then type a correction while still listening. The next result runs `setText(base + final)` and wipes the correction. | On textarea `onChange` while listening, stop the recogniser (`if (listening) stopMic()`). Or, in `onChange`, rebase `base.current = e.target.value + ' '` and count already-consumed results from `e.resultIndex`. |
| D3 | Low | `apps/sunday/components/VoiceLine.tsx:51,55` | Two activations of Add in the same task create two utterances (ids 18 and 19). `busy` is React state and is not yet true for the second call, and each call uses a new `client_key`, so the server cannot dedupe. A real mouse double-click and Ctrl+Enter twice were fine. | Add a `sending = useRef(false)` guard checked and set synchronously at the top of `add()`. Better still, keep one `client_key` per pending text (regenerate it only after a successful send) so the server's `on conflict (conversation_id, idempotency_key)` dedupes retries. |
| D4 | Medium | `apps/sunday/components/MicButton.tsx:137,139` | On Ask, tap the mic and say part of a question. If you tap Stop before it is final, or a `network` error occurs, `onend` auto-submits the interim fragment ("how much did", "stock of"). | Set `last.current = final` (never the interim text). Set a `failed` ref in `onerror` (any code except `aborted`) and skip `onFinal` when it is set. Leave the interim text in the box for the person to send by hand. |
| D5 | Low | `apps/sunday/components/VoiceLine.tsx:43` | Chrome ends a continuous session by itself (silence or time limit) while interim words are pending, and those words disappear. There is also no auto-restart. | In `onend`, if `interim` is not empty, append it to the box (marked as unconfirmed). Optionally show "Microphone stopped, tap Speak to continue". |
| D6 | Low | `apps/sunday/components/MicButton.tsx:144` | In a browser without the Speech API, the Ask page silently has no mic button. The Counter page explains why. | Return a short note instead of `null`: "Voice input needs Chrome or Edge; typing or OS dictation (Wispr Flow) works here." |
| D7 | Low | `apps/sunday/components/VoiceLine.tsx:45` | If `start()` throws, the raw text "InvalidStateError: already started" is shown, and `rec.current` keeps the failed instance. | Show "The microphone could not start. Tap again or type." (as MicButton does) and set `rec.current = null` in the catch. |
| D8 | Low (provenance) | `apps/sunday/components/VoiceLine.tsx:55`; `apps/api/secondseat/routers/sunday.py:177`; `database/migrations/0021_sunday.sql:131` | Lines recognised by browser speech are stored as `transcript_origin = 'typed'`, so the database cannot tell spoken lines from typed ones. Only the transient UI badge can. Claims about spoken lines cannot be audited from the data. | Add `'browser_speech'` to the API `Literal` and the DB check (new migration), and send `origin: viaMic ? 'browser_speech' : 'typed'`. Until then, the docs must not say "spoken" for stored lines. |

No defect was found in the server-side NLU for the five spoken forms (test #32).

## 4. Owner procedure: physical microphone and Wispr Flow (not yet done)

Prerequisites: Windows PC with a working microphone, an internet connection (Chrome's recogniser is an online service),
Google Chrome (current), and the Docker demo running at http://localhost:3300. `localhost` counts as a secure context,
so the microphone is allowed over http. Use a **fresh** counter conversation. Ending it and confirming decisions is the
owner's choice, but it changes the demo's stock and revenue, so do that last or on a reset database.

### 4.1 Browser speech: Counter (path A)

1. In Chrome, open http://localhost:3300/login and sign in as `ravi.kirana@demo.sunday.app`. Open Kirana, then Counter.
2. Tick the consent box and click **Start counter conversation**. The "Speak a line" card appears.
3. **Permission test.** Select **Customer**, Language **తెలుగు (Telugu)**, then tap **Speak**. Chrome asks to use
   the microphone. Click **Block**.
   - Expected: the red alert "Microphone permission was refused…" appears, and the button returns to **Speak**.
   - Then click the padlock icon in the address bar, open Site settings, set Microphone to **Allow**, and reload.
4. **Telugu.** Language: Telugu, speaker: Customer. Tap **Speak** and say clearly: *"ఆలుగడ్డలు మూడు కిలోలు ఇవ్వండి, ఎంత?"*
   - Expected: grey italic interim words while you speak, then Telugu script in the box (digits or number words are
     both fine), the badge **Heard by browser speech**, and "● Microphone on" while listening. The Language select is
     greyed out while listening.
   - Tap **Stop**, correct any wrong word in the box, and click **Add as Customer**. The line appears once in the
     Transcript and the button changes to **Add as Me (shopkeeper)**.
5. **Hindi.** Language **हिन्दी**, speaker: Shopkeeper (auto-selected). Say: *"आलू चालीस रुपये किलो।"* Then Stop, check
   the text, and Add.
6. **Code-mixed English.** Language **English (India)**, speaker: Customer. Say: *"Not three, make it four kilo. Do it
   for thirty eight."* Then Stop and Add.
7. **Acceptance.** Shopkeeper, Hindi. Say: *"ठीक है, अड़तीस।"* Then Stop and Add.
   - Expected after step 7: the Negotiations card shows one potato deal, 4 kg at ₹38/kg (₹152), and no sale exists
     until the conversation is ended **and** you confirm.
8. **Silence.** Tap **Speak** and say nothing for about 10 s. Expected: the alert "No speech was heard…" or the
   microphone simply turns off (Chrome behaviour varies), and nothing is added.
9. **Offline.** Turn Wi-Fi off, tap **Speak**, and talk. Expected: the alert "…speech service could not be reached…".
   Turn Wi-Fi back on.
10. **Long pause.** Speak one sentence, stay silent for about 15 s, then speak again. Write down whether Chrome
    stopped by itself (expected: it may stop, and you tap Speak again; see D5).
11. Write down, for each line: what you said, what appeared in the box, whether you corrected it, and the stored
    transcript text.

### 4.2 Browser speech: Ask (path A)

1. Open **Ask**, select **తెలుగు** next to the mic, tap the mic, and say *"ఈరోజు ఎంత అమ్మాను?"*. Then stay silent.
   - Expected: the question box fills in, and when Chrome finishes the question is asked automatically **once**. The
     answer shows figures with evidence.
2. Repeat in Hindi (*"आज कितना बिका?"*) and English (*"How much did I sell today?"*).
3. Known issue (D4): if you tap Stop mid-sentence, the partial sentence is asked. Write down whether this happens.

### 4.3 Wispr Flow (path B, OS dictation; Kaira has no Wispr Flow integration)

1. Start Wispr Flow on Windows and confirm that it dictates into Notepad.
2. Counter: click inside the "Speak, type, or dictate…" box so it has focus. **Do not** tap Kaira's Speak button.
   Use Wispr Flow's hotkey and say *"Aloo teen kilo dena, kitne ka hai?"*
   - Expected: the text appears in the box with the badge **Typed / dictated**. Kaira receives text only. Check it,
     then click **Add as …**. The line appears once.
3. Repeat with Telugu or Hindi if Wispr Flow is set to those languages. Write down which language setting was used
   and what text came out (Wispr Flow may output romanised or English text).
4. Ask: click in "Your question" and dictate *"How much did I sell today?"*. Then press Enter. Wispr Flow does not
   auto-submit; Enter or the Ask button does.
5. Record the result as "Wispr Flow dictation into the text box worked / did not work". Do not describe it as an
   integration.

### 4.4 What to record

For each step: date, Chrome version, OS, microphone model, language, what was said, what was recognised, the correction
made, pass/fail, and a screenshot. Update the matrix rows #34–36 only with what was actually observed.
