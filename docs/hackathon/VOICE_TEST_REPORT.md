# Kaira voice input: test report (R10, re-verified at 6287416)

Re-verified 2026-11-29 against release `r10-submission-6287416` (worktree `E:\Kaira-R10-Hardening`, HEAD `6287416`).
The previous round (HEAD `f5ec393`) found defects D1–D8. This round re-reads the code at `6287416` and re-runs the
automated tests that can run without a microphone.

**No physical microphone was used, and Wispr Flow was not run.** Nothing in this report shows that live speech
recognition works with a real voice. Mocked browser recognition is reported as **SIMULATED PASS**. The hardware paths
are listed as **NOT TESTED** until the owner runs section 5.

## 1. Tests run in this round

| Suite | Command | Where | Result |
|---|---|---|---|
| Front-end speech helpers + never-speaks invariant | `npx vitest run tests/voiceflow.test.ts tests/neverSpeaks.test.ts` | `C:\Users\Tarun Pendyala\Desktop\hackathon\secondseat\apps\sunday` (same commit `6287416`. `cmp` confirms that `VoiceLine.tsx`, `MicButton.tsx`, `lib/speech.ts` and both test files are byte-identical to the worktree. The worktree has no `node_modules`.) | **2 files, 13 tests passed, 0 failed** (vitest 4.1.12, 0.8 s) |
| Spoken-counter NLU, DB-free (te/hi native script, romanised, number words, no punctuation, code-mixed) | `python -m pytest -q tests/test_sunday_r10_spoken_counter.py -p no:cacheprovider` | `C:\Users\Tarun Pendyala\Desktop\hackathon\secondseat\apps\api` (the test file is byte-identical to the worktree) | **27 passed, 0 failed** (3.8 s). No database was needed. |

What these tests cover:

- `voiceflow.test.ts` "browser speech input helpers" checks the locales `te-IN`/`hi-IN`/`en-IN` and the hi-IN fallback,
  that the constructor is detected only where the browser has one, the final/interim split, **phrase joining with a
  space (the D1 regression case `नमस्ते`+`जी` → `नमस्ते जी`)**, and the error-message mapping (`aborted` stays silent).
- `neverSpeaks.test.ts` checks that no file under `app/`, `components/` or `lib/` uses `speechSynthesis` or
  `SpeechSynthesisUtterance`, and that the counter page has no speaking path.

The fixes for D2, D3, D4, D6 and D7 are inside React components. **No unit test covers them.** They were verified by
reading the code (section 2). The Playwright fake-recogniser run from the previous round was **not** repeated against
`6287416` in this round, because no browser or Docker run was done.

Wispr Flow integration check: `grep -rniI wispr` over `*.ts, *.tsx, *.py, *.js, *.json` (excluding `node_modules`)
matches only three user-facing strings: `VoiceLine.tsx:105` (placeholder), `VoiceLine.tsx:120` (unsupported-browser
note) and `MicButton.tsx:33` (unsupported note). There is **no Wispr Flow SDK, API call, key or dependency**. Wispr Flow
can only work as OS-level dictation typing into a focused text box.

Server-side transcription: `docker-compose.kaira.yml:53` sets `LIVE_STT_PROVIDER: none`, so faster-whisper and Sarvam
are off in Docker.

## 2. Previous findings re-verified (code at `6287416`, paths under `apps/sunday/`)

| ID | Finding (f5ec393) | Status | Evidence at 6287416 |
|---|---|---|---|
| D1 | Final phrases glued together without a space (`नमस्ते जीआप कैसे हैं`) | **FIXED** | `lib/speech.ts:39-48`: `joinResults` collects each result separately and returns `tidy(final.join(' '))`. Both `VoiceLine.tsx:45` and `MicButton.tsx:25` use it. Unit-tested at `tests/voiceflow.test.ts:56`, which passes. |
| D2 | Editing the box while listening was overwritten by the next result | **FIXED** (code read) | `VoiceLine.tsx:103`: in `onChange`, if listening, it sets `edited.current = true` and calls `stopMic()`. `VoiceLine.tsx:44`: `onresult` returns early when `edited.current` is set, so late results of that session are ignored. `startMic` resets the flag (`:42`). |
| D3 | Two activations in one task created two utterances | **FIXED** (code read) | `VoiceLine.tsx:29,58-59,70`: the `sending` ref is checked and set synchronously at the top of `add()` and cleared in `finally`. `:30,61,65`: one `client_key` is kept per pending text and regenerated only when the text changes or after a successful send, so a retry reuses the key and the server can dedupe it. |
| D4 | Ask auto-submitted a half-heard fragment on Stop or a `network` error | **FIXED** (code read) | `MicButton.tsx:25`: `finalText` holds only final text. `:26`: any `onerror` sets `failed` (this includes `aborted`, which is stricter than proposed). `:27`: `onFinal` runs only if `finalText && !failed`. Interim text stays in the box through `onText`. |
| D5 | Chrome ending a continuous session drops the pending interim words, and there is no auto-restart | **OPEN** (known, documented) | `VoiceLine.tsx:50`: `onend` calls `setInterim('')` without appending the pending interim text to the box. Workaround: the person taps Speak again (or types). |
| D6 | Ask page in a browser without the Speech API had no explanation | **FIXED** | `MicButton.tsx:32-34` renders "Voice questions need Chrome or Edge. Type, or dictate with Wispr Flow." (`data-testid="mic-unsupported"`). |
| D7 | `start()` throwing showed the raw `InvalidStateError` and kept the failed instance | **FIXED** | `VoiceLine.tsx:52`: the catch sets `rec.current = null` and shows "The microphone could not start. Try again, or type / dictate into the box." `MicButton.tsx:29` does the same. |
| D8 | Lines recognised by browser speech are stored as `transcript_origin = 'typed'` | **OPEN** (known, documented) | `VoiceLine.tsx:64` still sends `origin: 'typed'` even when `viaMic` is true. `apps/api/secondseat/routers/sunday.py:177` allows only `Literal["typed", "demo_script"]`. `database/migrations/0021_sunday.sql:131` has no browser-speech value. Consequence: stored data cannot prove that a line was spoken. Docs and pitch must say "added through the counter box" rather than "stored spoken lines". |

New observation from this round:

| ID | Sev | Location | Note |
|---|---|---|---|
| N1 | Low | `VoiceLine.tsx:56-66` | If **Add** is pressed while still listening, `add()` calls `stopMic()` but does not set `edited.current`. If Chrome delivers a late final result after the API call has already returned and cleared the box, `onresult` (`:46`) would put that text back. The line would not be stored twice, but it would reappear in the box. The previous run (test #19, f5ec393) did not show this, because the late result arrived before the response. Minimal fix: set `edited.current = true` in `add()` before calling `stopMic()`. Not fixed. |

## 3. Input-kind matrix

Legend: **SIMULATED PASS** = passed with a mocked recogniser or simulated typing (Playwright fake at f5ec393 and/or unit
test at 6287416). **CODE-VERIFIED** = fix confirmed by reading the code at 6287416, with no executed test this round.
**AUTOMATED PASS** = a real test of that path (no hardware involved). **NOT TESTED** = needs the owner. **N/A** = the
path cannot do this. **OFF** = disabled in Docker.

Columns:

- **Simulated recognition**: fake `webkitSpeechRecognition` or `joinResults` unit test.
- **Typed text**: keyboard into the counter box.
- **Wispr Flow**: OS dictation into the box.
- **Live browser mic**: Chrome Web Speech API with a real voice.
- **Server STT**: faster-whisper / Sarvam via `/live` or upload.

| Case | Simulated recognition | Typed text | Wispr Flow dictation | Live browser mic | Server STT |
|---|---|---|---|---|---|
| Telugu (te-IN) | SIMULATED PASS (f5ec393 #1). Locale unit test passes. | AUTOMATED PASS (NLU pytest, 27/27) | NOT TESTED (only `keyboard.insertText` was simulated, f5ec393 #21) | NOT TESTED | OFF |
| Hindi (hi-IN) | SIMULATED PASS (#2) | AUTOMATED PASS (NLU) | NOT TESTED | NOT TESTED | OFF |
| English (en-IN) | SIMULATED PASS (#3) | AUTOMATED PASS | NOT TESTED | NOT TESTED | OFF |
| Native script | SIMULATED PASS | AUTOMATED PASS (NLU, te/hi script) | NOT TESTED | NOT TESTED | OFF |
| Romanised | N/A (Chrome te/hi output is native script) | AUTOMATED PASS (NLU, romanised forms) | NOT TESTED (Wispr Flow may output romanised or English) | N/A | OFF |
| Code-switching | SIMULATED PASS (fake text only) | AUTOMATED PASS (NLU, code-mixed forms) | NOT TESTED | NOT TESTED (one locale per session, so mixed speech quality is unknown) | OFF |
| Transcript correction before Add | SIMULATED PASS (#14). CODE-VERIFIED for edit-while-listening (D2 fixed). | AUTOMATED PASS (it is the same box) | NOT TESTED | NOT TESTED | OFF |
| Empty recognition | SIMULATED PASS (#6: existing text kept, no error) | N/A (Add is disabled when the box is empty, `VoiceLine.tsx:112`) | NOT TESTED | NOT TESTED | OFF |
| Mic denied (`not-allowed`) | SIMULATED PASS (#7). Message mapping is unit-tested. | N/A (typing still works) | N/A (OS permission, not Kaira's) | NOT TESTED (real prompt and Block) | OFF |
| Recognition failure (`network`, `no-speech`, `audio-capture`, start throws) | SIMULATED PASS (#8–10). Start-throw CODE-VERIFIED (D7 fixed). Ask does not auto-submit on error: CODE-VERIFIED (D4 fixed). | N/A | NOT TESTED | NOT TESTED | AUTOMATED PASS for the honest failure (503 message, f5ec393 #29) |
| Session ended by the browser | SIMULATED PASS with caveat: interim words are lost (**D5 OPEN**) | N/A | N/A | NOT TESTED | OFF |
| Stop / restart | SIMULATED PASS (#12, three sessions append) | N/A | N/A | NOT TESTED | OFF |
| Rapid double-click on Add | SIMULATED PASS (#15, dblclick, one row). Same-task double activation CODE-VERIFIED (D3 fixed). | same as simulated | same box, same guard | NOT TESTED | OFF |
| Duplicate utterance prevention | CODE-VERIFIED: `sending` ref plus one idempotency key per text (`VoiceLine.tsx:58-65`) | same | same | NOT TESTED | OFF |
| Origin recorded in the database | Stored as `typed` (**D8 OPEN**) | `typed` (correct) | `typed` (Wispr Flow cannot be told apart from typing) | `typed` (**D8**) | `live_stt`/`sarvam`/`upload` (OFF) |
| Kaira never speaks | AUTOMATED PASS (`neverSpeaks.test.ts`, 2/2) | same | same | same (static check of all sources) | same |

## 4. Input paths (unchanged from f5ec393 and confirmed at 6287416)

- **A. Browser Web Speech API**: `components/VoiceLine.tsx` (counter, continuous), `components/MicButton.tsx` (Ask,
  single phrase), `lib/speech.ts`. The browser's online service produces the text. Kaira receives only text and never
  receives audio.
- **B. Wispr Flow / OS dictation**: types into `#voice-line-text` or the Ask input. There is no integration (section 1
  grep), and Kaira cannot tell dictated text from typed text.
- **C. Keyboard**: the same box, then **Add** or Ctrl+Enter.
- **D. Sample replay**: `origin: demo_script`, labelled as a written sample.
- **E. Server STT**: `LIVE_STT_PROVIDER: none` in Docker. "Start listening" honestly returns 503. Speaker verification
  runs only on this path and is not exercised.

## 5. Owner physical test checklist (about 5 minutes, Chrome, http://localhost:3300)

Use a fresh database (`docker compose -f docker-compose.kaira.yml down -v && ... up --build`), because step 9 changes
stock and revenue. You need a working microphone and internet (Chrome's recogniser is online). Record pass/fail and the
recognised text for each step, then update the "Live browser mic" and "Wispr Flow" columns above with only what you
observed.

1. Open http://localhost:3300 in Chrome, sign in as the demo owner, and go to Kirana → **Counter**. Tick consent, then
   click **Start counter conversation**.
2. **Mic denial.** Language **తెలుగు**, tap **Speak**, and click **Block** in Chrome's prompt.
   - Expected: the red alert "Microphone permission was refused…". The button returns to **Speak**, and typing still
     works.
   - Then use padlock → Site settings → Microphone → **Allow**, and reload.
3. **te-IN line 1.** Speaker **Customer**, Language **తెలుగు**. Tap Speak and say *"ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?"*
   - Expected: grey interim words, then Telugu text in the box, the badge **Heard by browser speech**, and the language
     select greyed out.
   - Tap Stop, fix any word, and click **Add as Customer**. The line appears once.
4. **te-IN line 2.** The speaker switches to **Me** automatically. Say *"కిలో 40 రూపాయలు."*, then Stop, check and Add.
5. **te-IN line 3.** Customer: *"3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి."* While the mic is still on, type one correction
   in the box.
   - Expected: the mic stops and your edit is **not** overwritten (D2 fix). Then Add.
6. **te-IN line 4.** Me: *"సరే, 38."*, then Stop and Add. Double-click **Add** quickly.
   - Expected: exactly one new line (D3 fix).
7. **Check.** The Potatoes card shows **4 kg, agreed ₹38**. Nothing is recorded yet.
8. **hi-IN line.** Language **हिन्दी**. Speak *"आलू 40 रुपये किलो।"* and check that Devanagari text appears with a space
   between phrases (D1 fix).
   - Then **clear the box without adding it**, so the deal stays as it is.
9. Click **End conversation**.
   - Expected: the proposed sale is **4 kg × ₹38 = ₹152**, with Evidence lines.
   - Click **Confirm**, then **Yes, record this sale**. Expected: **Potatoes in stock 55.5 kg → 51.5 kg**, and Revenue
     today ₹152.
10. **Wispr Flow.** Start a new counter conversation. Click inside the text box, and **do not** tap Speak. Use Wispr
    Flow's hotkey and say *"Aloo teen kilo dena, kitne ka hai?"*
    - Expected: the text appears with the badge **Typed / dictated**. Add it, and it appears once. Record which language
      Wispr Flow output.
11. **Ask.** Go to Ask, select **తెలుగు**, tap the mic and say *"ఆలుగడ్డ స్టాక్ ఎంత ఉంది?"*
    - Expected: it is asked once, automatically, and the answer reads 51.5 kg.
    - Then tap the mic, start a sentence, and tap Stop mid-sentence. Expected: the fragment stays in the box and is
      **not** auto-asked (D4 fix).
12. **Long pause.** On the counter, tap Speak, say one phrase, and stay silent for about 15 s. Write down whether Chrome
    stopped by itself and whether any trailing words were lost (D5, known open).

## Voice orb (round 10, 30 Nov 2026)

The counter's orb shows what Kaira is really doing, and only that. The states are: idle, waiting for microphone
permission, listening, paused, processing, reviewing the conversation, awaiting owner approval, approved, sale applied,
microphone blocked, and error. The status line under the orb always matches it.

- **When the microphone turns on:** only after the owner presses *Speak this line* (and has given consent at the start
  of the conversation). There is no background listening, no wake word and no auto-start.
- **While it is on:** "● Microphone on mm:ss" is shown. *Pause* and *Stop* turn it off and release it at once, and so
  does leaving the page or ending the conversation.
- **Audio reactivity:**
  - After the browser's speech recognition reports that audio has started, one metering stream feeds a Web Audio
    analyser.
  - The orb moves with the loudness. Nothing is recorded, stored or uploaded for it.
  - Without Web Audio, the orb pulses without reacting.
- **Correcting the transcript:** the words land in an editable box. Edit, then *Add*. Editing while listening stops the
  microphone so later results cannot overwrite the edit.
- **Approval:**
  - Proposed sales wait for *Confirm* → *Yes, record this sale*.
  - The orb shows *approved* only after the server confirmed it, and *sale applied* only after stock and revenue were
    read back from the database.
- **What the orb does not do:** speak, listen in the background, record audio, or show success before the server
  confirms it.

Tested with a **mocked** microphone in a real browser (`e2e/orb-voice.spec.ts`, 7/7). A physical microphone is not yet
tested (owner action A2). Details: PRODUCT_COMPLETION_REPORT.md.
