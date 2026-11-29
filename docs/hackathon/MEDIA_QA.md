# Media QA (R10 final, 29 Nov 2026)

> **Update 29 Nov 2026 (re-verification, section 10 at the end):** the external folders `E:\kaira-video` and
> `E:\kaira-qa` referenced in sections 1–9 **no longer exist** (removed during disk recovery). The files in
> `docs/hackathon/media/` and `docs/hackathon/deck/` are now the only masters. Paths to those folders below are
> historical; the v1 MP4, the loudnorm test render, `screen.webm`, the seg*.wav files and the frame/deck renders are gone.

Scope: the narrated walkthrough MP4, its audio levels, sampled frames, new subtitles and poster, and the pitch deck.
Tools: Debian ffmpeg/ffprobe in a throwaway `python:3.11-slim` container (mount `E:\kaira-video`, writes to E: only);
headless Chromium (Playwright from `apps/sunday`) for the deck. Scratch output: `E:\kaira-qa\media\` (both removed since).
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
decode, speech resumes at 100.99 s and 120.71 s. SHA-256 starts `7998e28af996d51f`; the repo copy was identical to
E:\kaira-video\v2\kaira-narrated-v2.mp4, which no longer exists (the repo copy is now the only master). Subtitle cues 20–27 rewritten for v2. The paise tiles visible at ~1:46 in the
footage are from the build before the rupee fix (fixed in code; the footage was not re-shot).

## 10. Re-verification of the release files (29 Nov 2026, worktree `E:\Kaira-R10-Hardening`, release `6287416`)

Independent re-check of the files actually in the repository. Nothing in `media/`, `deck/`, `video/` or elsewhere was
modified. Scratch output (frames, deck renders, logs) went to `E:\kaira-media-qa\` (throwaway, outside the repo).
`E:\kaira-video` and `E:\kaira-qa` were confirmed absent (`Test-Path` → `False`), so there is no external master to
compare against: **the repository copies are the only masters.**

### 10.1 Commands

```powershell
Get-FileHash docs\hackathon\media\*, docs\hackathon\deck\* -Algorithm SHA256
```
```sh
# From Git Bash set MSYS_NO_PATHCONV=1, otherwise /o/qa.sh is rewritten to O:/qa.sh
MSYS_NO_PATHCONV=1 docker run --rm -v "E:/Kaira-R10-Hardening/docs/hackathon/media:/w:ro" \
  -v "E:/kaira-media-qa:/o" python:3.11-slim sh /o/qa.sh
# qa.sh: apt-get install ffmpeg, then
ffprobe -v error -show_entries format=duration,bit_rate,format_name:stream=codec_name,profile,width,height,r_frame_rate,sample_rate,channels,pix_fmt,duration,nb_frames <file>
ffmpeg -v error -i kaira-narrated-walkthrough.mp4 -f null -          # and the same for the .webm
ffmpeg -nostats -i kaira-narrated-walkthrough.mp4 -vn -af ebur128=peak=true -f null -
ffmpeg -nostats -i kaira-narrated-walkthrough.mp4 -vn -af volumedetect -f null -
ffmpeg -nostats -i kaira-narrated-walkthrough.mp4 -vn -af silencedetect=noise=-40dB:d=0.35 -f null -
ffmpeg -v error -ss T -i kaira-narrated-walkthrough.mp4 -frames:v 1 /o/f_T.png   # T = 5 30 60 90 106 125
# deck: poppler-utils in the same image (deck folder mounted read-only)
pdfinfo kaira-deck.pdf; pdffonts kaira-deck.pdf; pdftotext -layout kaira-deck.pdf; pdftoppm -r 50 -png kaira-deck.pdf
# metadata: ffprobe -show_entries format_tags:stream_tags; exiftool on the poster and the PDF
```

### 10.2 Integrity

| File | Bytes | SHA-256 |
|---|---|---|
| `media/kaira-narrated-walkthrough.mp4` | 3,687,159 | `7998e28af996d51f234687095e05c3c7725e133cab0208b5001cb6893aa9c07a` |
| `media/kaira-narrated-walkthrough.srt` | 2,270 | `184b90a7e483e6b09a6f905fe2f3623229e4ba0df93eebf6f8957bdda4be7649` |
| `media/kaira-video-poster.png` | 116,230 | `8ad1e5f15ef556ccacea2bdb9341fd8a37a5d0a89b08b07f040a911fa94e99c7` (same as section 6) |
| `media/kaira-demo-walkthrough.webm` | 9,275,374 | `64928cfa6a5301cbee1989a06cb62ec6f4e8bc6495463e8bfdc8751062d48aff` |
| `deck/kaira-deck.pdf` | 267,159 | `201565366cb21a8f15cb356a5443431d151830d17fe8f5dcf9f5119e9d2a801d` |
| `deck/kaira-deck.html` | 10,225 | `0ce8f49c19995e40704229d1101245f449b4a10f03af6fb47d491d1589cb09b7` |

MP4 prefix `7998e28af996d51f` **matches** the v2 claim.

### 10.3 Streams and decode

| File | Measured |
|---|---|
| Narrated MP4 | MP4 (isom), **130.600 s**, 225.9 kb/s overall. Video: H.264 High, **1280×720**, yuv420p, **25/1 fps** constant, **3,265 frames** (130.6 × 25; the 3,227 in older text was v1). Audio: **AAC-LC, 48,000 Hz, mono**, 130.600 s |
| Demo WebM (silent) | Matroska/WebM, VP9 Profile 0, 1280×800, 25 fps, 74.720 s, 993 kb/s, no audio stream |
| Poster PNG | 1280×720, 8-bit palette (pal8) |
| Decode | `ffmpeg -v error … -f null -`: **no output, exit 0** for both the MP4 and the WebM |
| Metadata | MP4: only `Lavf61.7.103` / `libx264` / handler tags. WebM: libvpx-vp9 tags and `creation_time=2026-11-28T18:48:56Z`. PNG: no text chunks. PDF: Title, Creator Chromium, Producer Skia/PDF m158; no Author. **No names, user paths or machine data** |

### 10.4 Loudness (EBU R128, `ebur128=peak=true`)

| Measure | Value | Verdict |
|---|---|---|
| Integrated | **−16.1 LUFS** (threshold −26.6) | matches claim; within the −14…−16 web target |
| Loudness range | 3.1 LU (−18.6 … −15.5 LUFS) | fine for speech |
| True peak | **−1.4 dBFS** | matches claim; ≤ −1 dBTP, no clipping |
| volumedetect | mean −16.1 dB, **max −1.4 dB**; no `histogram_0db` bin | no full-scale samples |

### 10.5 Subtitles vs speech onsets

SRT: **27 cues**, UTF-8 (no BOM), **LF** line endings (section 5 said CRLF; it is LF; YouTube and VTT conversion
accept both), max 42 characters per line, ≤ 2 lines per cue, first cue 00:00:01,040, last ends 00:02:10,498
(< 130.600 s; last speech ends at 129.91 s).

Speech onsets after each segment gap (silencedetect −40 dB, ≥ 0.35 s) vs the first cue of each segment:

| Segment | First cue | Cue start (s) | Measured onset (s) | Offset |
|---|---|---|---|---|
| 1 | 1 | 1.040 | 1.153 | +0.11 s |
| 2 | 4 | 19.111 | 19.239 | +0.13 s |
| 3 | 9 | 44.212 | 44.328 | +0.12 s |
| 4 | 12 | 63.440 | 63.543 | +0.10 s |
| 5 | 15 | 79.265 | 79.370 | +0.11 s |
| 6 | 20 | 100.888 | 100.992 | +0.10 s |
| 7 | 24 | 120.578 | 120.705 | +0.13 s |

All seven within 0.13 s (cues lead the voice slightly, the normal direction). Long gaps (1.3–1.5 s) occur only at
segment boundaries, matching the cue gaps.

### 10.6 Frames (extracted at 1280×720 and viewed by eye)

| t | Content | Values / checks |
|---|---|---|
| 0:05 | Landing: Kaira, tagline, 4 steps, *Demo workspace with synthetic data only* | — |
| 0:30 | Counter: *Idle. Not listening.*, *Server listening: Not available*, Speak button, empty box *Speak, type, or dictate (Wispr Flow / keyboard mic) here*, language తెలుగు | raw label `CONVERSATION_ACTIVE` (cosmetic, known) |
| 1:00 | Transcript: four Telugu lines, each with the **Typed** badge; *Potatoes · 4 kg AGREED*, shopkeeper ₹40, customer ₹38, agreed ₹38; Captured/Understood/Proposed ticked | consistent |
| 1:30 | *Record sale: 4 kg Potatoes at ₹38/kg = ₹152*, evidence, *Applied as order 92*, *Business updated: sale recorded once (order 92)*, **55.5 kg → 51.5 kg**, revenue **₹152**, orders 1, *Read back from the database* | consistent with narration |
| 1:46 | Ask: *DEMO WORKSPACE · SYNTHETIC DATA*, Telugu question in the box, answer *51.5 kg in stock*, list price ₹40 | **51.5 kg consistent**; selector shows हिन्दी; tiles `4,000 paise` / `33,200 paise` (old build, known) |
| 2:05 | Closing landing page | — |

Personal data: **none**. Only the synthetic shop (Sharma Kirana Store, "Ravi Sharma (Kirana owner)", order 92). No
real names, phone numbers, tokens, file paths or desktop. Every app frame carries a *Demo data* badge.

### 10.7 Voice claims in the narration and on screen

- Typed input is disclosed: cue 8 (0:38) "In this recording, the Telugu lines are typed into that same box"; cue 20
  (1:41) "Now the owner types a question in Telugu"; every transcript line shows *Typed*. No line says "live",
  "listening" or "speak now". Supported.
- Voice: `video/tts_local_voice.ps1` selects the offline Windows OneCore voice matching `*Heera*` (silently falling back
  to the default voice if Heera is missing). The MP4 carries no voice metadata, so "Heera" cannot be confirmed from the
  file itself; by ear it is a synthetic en-IN female voice. Not presented as human.
- **Soft over-claim (cues 6–7, 0:27–0:38):** "Each line is spoken with the Speak button, or dictated with Wispr Flow,
  into this editable box". Both paths are **untested** (TEST_RESULTS.md: Speak button "Not tested with a live
  microphone"; Wispr Flow "Not tested here"; FINAL_VERIFICATION_REPORT.md "Not verified"). The next sentence discloses
  typing, so it is not deceptive, but it states untested paths as fact. No Wispr API integration is claimed.
- On-screen confidence figures (*Customer · 100%*, *100% sure* on typed lines, *Confidence 80%* on the deal) are UI
  confidence scores for this conversation, not measured accuracy; neither the narration nor the deck cites them.

### 10.8 Deck (`kaira-deck.pdf`, `kaira-deck.html`)

PDF: **7 pages**, 960×540 pt (16:9), PDF 1.4, not encrypted, all fonts embedded and subset (Segoe UI family, Nirmala UI
Bold for Telugu/Devanagari, Segoe UI Symbol). All 7 pages rendered with `pdftoppm` and viewed; text extracted and
compared with the HTML: same wording, including the qualifiers. HTML: 7 slides, 4 images
(`../screenshots/03,04,06,07-*.png`) all resolve, no external URLs.

| Slide | Claim | Source | Verdict |
|---|---|---|---|
| 1 | Telugu, Hindi, English; synthetic data only | OVERVIEW | Supported |
| 2 | "Aloo 3 kaadu, 4 kilo. 38 mein do" = 4 kg + ₹38 counteroffer | OVERVIEW, TEST_RESULTS r10 | Supported |
| 3 | Speak → browser recognition into an editable box; Wispr Flow / phone mic dictate "(OS dictation; **no Wispr API integration**)"; "**Live microphone not yet tested**" | TEST_RESULTS 72–74, OVERVIEW 61–62, 80–81 | Supported and qualified (the section-7 finding is fixed) |
| 3 | Never speaks back | OVERVIEW 53, 83 | Supported |
| 4 | Captured → Applied; 4 kg × ₹38 = ₹152; once, with audit trail | OVERVIEW, e2e; matches the video frames | Supported |
| 5 | Stack; Ask only reads; optional number-grounded LLM, off in the demo | ARCHITECTURE / OVERVIEW | Supported |
| 6 | Consent constraint, raw audio never stored, redaction, unknown voices, replay records nothing, RLS, Ask read-only | OVERVIEW 53, FINAL_VERIFICATION_REPORT | Supported (raw audio / redaction are design statements) |
| 7 | "Lines typed or dictated; the Speak button still needs a live-microphone test" | TEST_RESULTS 73 | Supported, qualified |
| 7 | "Held-out haggles fully solved: 10 of 25 (round 8) and 9 of 30 (round 9)" | OVERVIEW 75–76 | Supported; exact counts, no percentage |
| 7 | No customers, revenue or partnerships; Next items labelled as plans | — | Supported |

No unsupported accuracy metric, no Wispr API claim and no "live microphone tested" claim in the deck.

### 10.9 Defects and recommended small fixes (none applied to media)

| # | Severity | Defect | Recommended fix |
|---|---|---|---|
| M1 | Low (claim wording) | Narration / cues 6–7 say "Each line **is spoken** with the Speak button, or dictated with Wispr Flow" although both are untested | Change `video/narration_segments.txt` and SRT cue 6 to "Each line **can be** spoken with the Speak button, or dictated with Wispr Flow (not yet tested live)" and re-voice segment 2 only; or use HUMAN_NARRATION_SCRIPT.md, which avoids it. Acceptable as-is because cue 8 discloses typing |
| M2 | Doc (fixed here) | VIDEO_PACKAGE.md said 3,227 frames (v1) and pointed to `E:\kaira-video` masters | Corrected: 3,265 frames; the repo is the only master |
| M3 | Reproducibility | The paced footage `screen.webm`, seg*.wav and the v1 MP4 are lost | For a human re-voice over identical footage, strip the audio from the repo MP4 (lossless video copy): `ffmpeg -i kaira-narrated-walkthrough.mp4 -an -c:v copy screen-from-mp4.mp4`; otherwise re-record per VIDEO_PACKAGE.md |
| M4 | Doc (other owners) | Stale references to removed folders: HUMAN_NARRATION_SCRIPT.md line 6 (`E:\kaira-video\video\screen.webm`), PRODUCT_QA.md (`E:\kaira-qa\product-qa\`), SECURITY_RELEASE_AUDIT.md (`E:\kaira-qa\security\`); FINAL_VERIFICATION_REPORT.md line 19 still summarises v1 ("identical to master; audio clipped") | One-line notes that those evidence folders were removed; line 19 → "v2: −16.1 LUFS, TP −1.4 dBFS, no clipping" |
| M5 | Cosmetic (known; footage not re-shot) | 1:46 Ask selector shows हिन्दी for a Telugu question; paise tiles; `CONVERSATION_ACTIVE` label at 0:30 | None needed for submission (paise fixed in code) |
| M6 | Info | Duration 2:10.6 vs ~2:00 script | Trim the closing tagline (2:00.6–2:10.5) only if the rules set a hard 2:00 limit |

**Verdict:** the v2 MP4 matches every technical claim (130.6 s, 1280×720, 25 fps, H.264 + AAC 48 kHz, −16.1 LUFS,
−1.4 dBFS true peak, SHA-256 `7998e28af996d51f…`), decodes cleanly, has no clipping and no personal data, and its UI
values are consistent (4 kg × ₹38 = ₹152; 55.5 → 51.5 kg; Ask 51.5 kg). Subtitles are in sync within 0.13 s. Deck
claims are supported by FINAL_VERIFICATION_REPORT.md, TEST_RESULTS.md and PROJECT_OVERVIEW.md. The only claim issue is
the soft wording in cues 6–7 (M1).

## 11. v3: segment 2 re-voiced (29 Nov 2026)

Fixes defect M1. Segment 2 (0:19.1) previously said each line "is spoken with the Speak button, or dictated with Wispr
Flow"; frames at 0:21–0:42 show the counter with an empty box, and the lines are typed later. New segment-2 text:

> Kaira turns that conversation into verified bookkeeping. The owner records consent and starts the counter. In this
> recording, the Telugu lines are typed into this editable box, and each can be corrected before it is added. The Speak
> button and Wispr Flow can fill the same box, but neither has been tested live yet.

Method: same offline voice (Microsoft Heera, `tts_local_voice.ps1`), 24.54 s clip. The v2 audio was silenced over
19.0–44.1 s, the new clip mixed in at 19.111 s, then loudnorm I=−16:TP=−1.5:LRA=11, AAC 48 kHz mono; video `-c:v copy`.
v2 archived at `E:\kaira-media-archive\kaira-narrated-walkthrough-v2.mp4` (SHA-256 `7998e28af996d51f…`, verified).

| Check | v3 result |
|---|---|
| Streams / duration | H.264 1280×720 25 fps + AAC 48 kHz mono; 130.600 s (container, video and audio) |
| Video stream | Packet MD5 identical to v2 (`c87a2cf3…`) |
| Decode | Full decode, no errors |
| Loudness | −15.9 LUFS integrated, true peak −1.3 dBFS (v2: −16.1 / −1.4) |
| Speech onsets (silencedetect −45 dB) | 1.15, 19.24, 44.31, 63.54, 79.37, 100.98, 120.69 s; v2 identical within 4 ms (segment 2: 19.236 → 19.240) |
| Segment-2 end | Speech ends 42.98 s; 1.33 s silence before segment 3 (44.31 s) |
| Subtitles | Still 27 cues; cues 4–8 retimed to the new speech (19.111–42.977 s), text matches narration |
| File | 3,687,467 bytes, SHA-256 `a9268c80c261ac0390ca0065e3a780d96f604d5c1f921deae7b545c9a9bb51cf` |

M1 is closed. The v2 section-10 verdict holds for v3 except the SHA-256, size and loudness above.
