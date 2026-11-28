# Media QA (R10 final, 29 Nov 2026)

Scope: the narrated walkthrough MP4, its audio levels, sampled frames, new subtitles and poster, and the pitch deck.
Tools: Debian ffmpeg/ffprobe in a throwaway `python:3.11-slim` container (mount `E:\kaira-video`, writes to E: only);
headless Chromium (Playwright from `apps/sunday`) for the deck. Scratch output: `E:\kaira-qa\media\`.
No application code, repository MP4, deck or other agent's file was changed.

## 1. Integrity

| File | SHA-256 |
|---|---|
| `media/kaira-narrated-walkthrough.mp4` (repo) | `03d3724dc67c5657f12c6ab1a8ac490495b96bc1312b1e65764976345b61e383` |
| `E:\kaira-video\kaira-narrated.mp4` (master) | `03d3724dc67c5657f12c6ab1a8ac490495b96bc1312b1e65764976345b61e383` |

**Identical.** Matches the prefix recorded in VIDEO_PACKAGE.md.

## 2. ffprobe

| Property | Value |
|---|---|
| Container / size | MP4 (faststart), 3,651,720 bytes, overall 226 kb/s |
| Duration | 129.102 s (2:09) |
| Video | H.264 High, 1280×720, yuv420p, 25/1 fps (constant), 3227 frames, ~105 kb/s |
| Audio | AAC-LC, 48 kHz, mono, ~115 kb/s |
| Decode | Full decode, no errors (verified again on the re-render below) |

The low video bitrate is expected: mostly static UI screens; text is sharp in every sampled frame.

## 3. Loudness

| Measure | Repo MP4 | Web target |
|---|---|---|
| Integrated loudness (EBU R128) | **−15.3 LUFS** | −14 to −16 LUFS: fine |
| Loudness range | 3.1 LU | fine for speech |
| True peak | **+1.3 dBTP** | ≤ −1 dBTP |
| volumedetect max / samples at 0 dBFS | **0.0 dB / 1069 samples** | no samples at full scale |

Verdict: the level is right, but the **peaks clip** (the mux applied `volume=1.6` after `amix` with no limiter;
the source WAVs peak at −2.2 to −4.4 dBFS, so the clipping was introduced in the mix). It is short and probably
inaudible on laptop speakers, but it is a real defect, so a corrected file was rendered **on E: only**:

`E:\kaira-video\kaira-narrated-loudnorm.mp4`, SHA-256 `8f7c16ab93d0320b73aa5c91258e36c8461cd3a2f7aba3aed9ff10c935ba10ff`
(3,643,381 bytes, 129.102 s). Same seg1..7.wav, same `adelay` starts, `amix` → `loudnorm=I=-16:TP=-1.5:LRA=11`,
AAC 128k mono 48 kHz, **video stream copied** (video MD5 identical to the repo MP4: `55be6d4f6df4fd0622f7668c244997a6`).
Result: **−16.1 LUFS, true peak −1.5 dBTP, max −1.5 dB, no full-scale samples**, decode clean, speech onsets
unchanged (1.15, 19.24, 44.33, 63.54, 79.37, 100.99, 119.27 s vs logged starts 1.04 … 119.14 s, all within 0.13 s).

Recommendation for the coordinator: replace the repo MP4 with this file (and update the size/SHA in VIDEO_PACKAGE.md),
or keep the current one if the release is frozen; the difference is audio-only. The repo MP4 was **not** overwritten.
Reproduce: `E:\kaira-video\qa2.sh` (the mux line is the same as `video/mux_narrated.sh` with `volume=1.6` replaced by
`loudnorm=I=-16:TP=-1.5:LRA=11`); `video/mux_narrated.sh` should get that change too if the video is re-rendered.

## 4. Frame review (25 full-resolution frames extracted, 23 inspected by eye; 0:05 and 0:06 are the landing → sign-in transition)

Frames at 0:03, 0:05–0:10 (every second), 0:12, 0:25, 0:35, 0:40, 0:48, 0:58, 1:02, 1:08, 1:16, 1:25, 1:32, 1:38,
1:40, 1:46, 1:54, 1:58, 2:02, 2:07 in `E:\kaira-qa\media\f_*.png`.

| Check | Result |
|---|---|
| Personal information | **None.** Only the synthetic demo shop (Sharma Kirana Store, "Ravi Sharma (Kirana owner)", order 92). The sign-in frame (0:08) shows the demo e-mail `ravi.kirana@demo.sunday.app` with the password masked; *Fill the demo shop owner account (synthetic demo data)* is visible. No real names, phone numbers, tokens, file paths or desktop |
| Synthetic labelling | *Demo data* badge on every app screen; *DEMO WORKSPACE · SYNTHETIC DATA* banner on dashboard and Ask; *Illustrative: synthetic demo data* on answers; landing: *Demo workspace with synthetic data only* |
| False live-mic implication | **None on screen.** Every transcript line has a *Typed* badge, the input shows *Typed / dictated*, the counter says *Idle. Not listening* and *Server listening: Not available*. The narration discloses typing at 0:38. Soft point: at 1:41 the narration says "the owner asks, in Telugu"; the question is typed (no badge on Ask) and the Ask language selector shows **हिन्दी**, not తెలుగు. Not false, but a human re-voice should say "types" (done in HUMAN_NARRATION_SCRIPT.md) |
| Branding | "Kaira / Your AI Business Companion" and the tagline throughout. The only legacy name visible is the domain `demo.sunday.app` in the demo e-mail at 0:08 (≈1 s). Cosmetic; acceptable for a demo account |
| Story vs narration | Matches: landing → sign-in → dashboard (₹0.00 today) → counter with four Telugu lines → Potatoes 4 kg AGREED (₹40 offered, ₹38 countered) → proposed 4 kg × ₹38 = ₹152 with evidence → Confirmed, *Business updated: sale recorded once (order 92)*, 55.5 → 51.5 kg, ₹152 → Ask: 51.5 kg in stock → "Set the aloo price to 30" refused, *Nothing was changed* → landing |
| Timing | The proposed sale and the *Proposed* step are already visible at 0:58, about 5 s before the narration says "When the conversation ends, Kaira proposes…". Harmless |

Minor UI polish visible in the footage (report only; no code changed): raw state label `CONVERSATION_ACTIVE` next to
*Active* (0:35); Ask fact tiles show `4,000 paise` / `33,200 paise` instead of rupees (1:46); the refusal carries the
badge *Computed from your records* and *Intent: unknown* (1:54).

## 5. Subtitles: `media/kaira-narrated-walkthrough.srt`

27 cues, UTF-8, CRLF, ≤ 2 lines, ≤ 42 characters per line. Text = `video/narration_segments.txt`, split at sentence
(and, for long sentences, comma/colon) boundaries; each segment spans its logged start (`timeline.json`) for its WAV
duration (17.36, 24.40, 18.52, 15.11, 20.92, 17.55, 9.96 s; ffprobe confirms the WAVs within 2 ms); time inside a
segment is shared in proportion to the spoken characters. Numbers are shown as digits (₹40, ₹38/kg, ₹152,
55.5 → 51.5 kg). First cue 00:00:01,040, last ends 00:02:09,063 (< 129.102 s). Checked against silence detection:
each segment's first cue starts within 0.13 s of the measured speech onset. Generator: `E:\kaira-qa\media\mksrt.py`.
Usable as a YouTube caption upload or a `<track>` (convert to VTT) for the MP4; valid for both the repo MP4 and the
loudnorm re-render (identical timing).

## 6. Poster: `media/kaira-video-poster.png`

1280×720 PNG, 116,230 bytes (< 300 KB). A real frame of the MP4 at 1:32 (the *Business updated: sale recorded once*
moment: 55.5 kg → 51.5 kg, Revenue today ₹152, proposed sale 4 kg × ₹38 = ₹152 with the Telugu evidence, *Typed*
badges visible). Quantised to a 256-colour palette without dither; checked visually, no visible banding.
SHA-256 `8ad1e5f15ef556ccacea2bdb9341fd8a37a5d0a89b08b07f040a911fa94e99c7`.

## 7. Deck (`deck/kaira-deck.html`, 7 slides; PDF has 7 pages)

Rendered each slide at 1280×720 in headless Chromium (`E:\kaira-qa\media\deck_slide1..7.png`) and checked every
element's box against the slide and the footer.

**Overflow: none.** No element outside its slide, nothing overlapping the footer, no clipped scroll containers; all 4
images load (`../screenshots/…`). Telugu and Devanagari render in the slide 3 heading.

Claims checked against TEST_RESULTS.md and PROJECT_OVERVIEW.md (ARCHITECTURE.md where noted):

| Slide | Claim | Support |
|---|---|---|
| 1 | Telugu, Hindi and English; synthetic data only | Supported |
| 2 | Problem framing, "Aloo 3 kaadu, 4 kilo. 38 mein do" = 4 kg + counteroffer | Supported (OVERVIEW; r10 tests) |
| 3 | "Tap Speak … the browser's speech recognition writes the words into an editable box" | **Implemented, not tested with a live microphone** (TEST_RESULTS: "Not tested with a live microphone in this environment"). Slide states it as fact without that qualifier |
| 3 | "Wispr Flow or the phone keyboard's microphone dictate into the same box" | **Not tested** (TEST_RESULTS: "Wispr Flow dictation: Not tested here"). OVERVIEW lists it as "Working", which TEST_RESULTS does not back. Wording is not an integration claim, but it is unverified |
| 3 | Never speaks back | Supported (OVERVIEW; ARCHITECTURE: enforced by a test) |
| 3 | Tested: Telugu/Hindi native, romanised, number words, no punctuation, English | Supported (`test_sunday_r10_spoken_counter.py`, 27 passed, nine forms) |
| 4 | Captured → … → Applied; 4 kg × ₹38 = ₹152; once with audit trail | Supported (e2e r10 spec; OVERVIEW) |
| 5 | Table and stack (Next.js 15, React 19, FastAPI, PostgreSQL 17 + RLS, Docker Compose); optional number-grounded LLM, off | Supported by ARCHITECTURE.md (not in TEST_RESULTS/OVERVIEW, which do not list the stack) |
| 6 | Consent (database constraint); raw audio never stored; redaction; unknown voices cannot accept; replayed confirmation records nothing; RLS isolation; price-change refusal | Supported (ARCHITECTURE trust guarantees; TEST_RESULTS r10 tests and e2e). "Raw audio never stored" and "redaction" are design statements in OVERVIEW/ARCHITECTURE, not test results listed in TEST_RESULTS |
| 7 | "Working (local / Docker): Voice counter → …" | Partly: the typed/dictated counter path and replay are tested; live voice input is not (see slide 3) |
| 7 | "About a third of hard haggles" on sealed sets | Supported (OVERVIEW: 9/30 and 10/25; 10/25 is 40 %, so "about a third" is slightly conservative on one set) |
| 7 | Next: hosted pilot, Sarvam server speech, Telugu/Hindi replies, purchase orders | Plans, labelled "Next"; fine |
| 7 | No customers, revenue or partnerships claimed | Supported |

**Unsupported / under-qualified claims (deck not edited):** slide 3 (live Speak recognition and Wispr Flow dictation
stated without "not yet tested with a live microphone / not tested"), slide 7 ("Voice counter" under *Working*).
Suggested wording if the coordinator edits: slide 3 add a muted line "Live microphone and Wispr Flow not yet tested
in this build; the demo video types the lines into the same box"; slide 7 "Typed / dictated counter (live voice
untested) → …".

## 8. Human narration

`HUMAN_NARRATION_SCRIPT.md`: (A) a truthful voice-over keyed to the seven logged cue windows of the existing footage
(says the lines are typed; avoids "live"/"listening"; 11–57 words per window at ~140 wpm), and (B) a shot list for a
re-recording with live speech, including what to do on a recognition failure.

## 9. Files

Written: `docs/hackathon/MEDIA_QA.md`, `docs/hackathon/HUMAN_NARRATION_SCRIPT.md`,
`docs/hackathon/media/kaira-narrated-walkthrough.srt`, `docs/hackathon/media/kaira-video-poster.png`.
On E: only: `E:\kaira-video\kaira-narrated-loudnorm.mp4` (corrected audio), `E:\kaira-video\qa.sh`, `qa2.sh`,
`E:\kaira-qa\media\` (frames, deck renders, generator scripts).

## Coordinator follow-up (29 Nov 2026): v2 installed

Acting on the clipping finding and the narration-claim findings (JUDGE_PREPARATION.md C12; "asks in Telugu" at 1:41), the
coordinator rendered v2 from the same footage: segment 6 re-voiced with the same local voice ("Now the owner types a
question in Telugu … Ask Kaira only reads the books; asked to change a price, it refuses. The books change only through
an approved sale."), segment 7 moved to 2:00.578 to fit it, and `volume=1.6` replaced by `loudnorm=I=-16:TP=-1.5:LRA=11`
(`video/mux_narrated.sh`). Result: 130.6 s, H.264 1280×720 25 fps + AAC 48 kHz, −16.1 LUFS, true peak −1.4 dBFS, clean
decode, speech resumes at 100.99 s and 120.71 s. SHA-256 starts `7998e28af996d51f`; repo copy =
E:\kaira-video\v2\kaira-narrated-v2.mp4. Subtitle cues 20–27 rewritten for v2. The paise tiles visible at ~1:46 in the
footage are from the build before the rupee fix (fixed in code; the footage was not re-shot).
