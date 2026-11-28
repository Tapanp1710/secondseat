# Video walkthrough package

## What exists

- `media/kaira-demo-walkthrough.webm`: a silent screen recording of the **real running app** (Docker stack, synthetic
  demo shop), made with `apps/sunday/e2e/record-demo.mjs`. It shows sign-in, the dashboard, a Telugu counter haggle with
  a quantity correction, the proposed sale with evidence, the confirmation of exact terms, the database-read update of
  stock and revenue, a Telugu question to Ask Kaira, a refused change request, today's briefing, and the labelled sample
  replay in which the onions are never agreed.
- In this recording the counter lines are **typed by the script into the same box the Speak button fills** (the badge
  says *Typed / dictated*): a headless browser has no microphone. It is not a recording of live speech.
- `screenshots/`: stills from the same run (desktop 1280×800, mobile 390×844).

### Narrated version: `media/kaira-narrated-walkthrough.mp4` (v2, exported and checked 29 Nov 2026)

v2 (same real footage as v1) re-voices segment 6 so it no longer over-claims ("Ask Kaira only reads the books; asked to change
a price, it refuses") and says the Telugu question is typed, and replaces the volume boost with loudness normalisation.
Speech resumes at 1:41.0 (segment 6) and 2:00.7 (segment 7). v1 is kept on E:\kaira-video\kaira-narrated.mp4.

| Property | Value |
|---|---|
| Duration | 2:11 (130.6 s) |
| Video | H.264, 1280×720 (16:9), 25 fps, 3227 frames, yuv420p |
| Audio | AAC, 48 kHz, mono |
| Size | 3.7 MB (SHA-256 starts `7998e28af996d51f`); subtitles `media/kaira-narrated-walkthrough.srt`, poster `media/kaira-video-poster.png` |
| Loudness | −16.1 LUFS integrated, true peak −1.4 dBFS (loudness-normalised; v1 clipped at +1.3 dBTP, see MEDIA_QA.md) |
| Narration | Synthetic: the local, offline Windows voice Microsoft Heera (en-IN). No cloud or paid service. Not a human voice |
| Footage | Real screen recording of the release candidate in Docker on a fresh synthetic demo shop |

Checks done: full decode with no errors; speech resumes within about 0.15 s of each logged segment start (silence
detection); frames at 0:08, 0:30, 0:55, 1:10, 1:30, 1:48 and 2:05 inspected and match the narration (landing page,
counter, Telugu lines with the *Typed* badge and Potatoes 4 kg AGREED, the ₹152 proposed sale with evidence, *Business
updated* 55.5 → 51.5 kg and ₹152, Ask refusing a price change, closing page).

What it honestly shows: the Telugu counter lines are **typed** into the box the Speak button fills, and the narration
says so ("In this recording, the Telugu lines are typed into that same box"). It is **not** a live-microphone or Wispr
Flow recording. A human voice-over over the same screen recording, or a live-speech recording (steps below), is still
better for a public submission.

A master copy and the intermediate files are on `E:\kaira-video` (outside the repository, to spare C:).

### Reproducing it

Files in `video/`: `narration_segments.txt` (script), `tts_local_voice.ps1` (renders seg1..7.wav), `mux_narrated.sh` (ffmpeg: delays each segment to its start, H.264 720p + AAC MP4); plus `apps/sunday/e2e/record-narrated.mjs` (relative to
the repository root), which records the paced walkthrough and writes `timeline.json` with the start of each segment.

To regenerate (about 5 minutes; use a drive with free space, e.g. E:):

```powershell
# 1. fresh demo shop (stock 55.5 kg)
docker compose -f docker-compose.kaira.yml down -v; docker compose -f docker-compose.kaira.yml up -d
# 2. narration (writes seg1.wav..seg7.wav next to the segments file)
mkdir E:\kaira-video; copy docs\hackathon\video\narration_segments.txt E:\kaira-video\segments.txt
powershell -ExecutionPolicy Bypass -File docs\hackathon\video\tts_local_voice.ps1 -Out E:\kaira-video
copy docs\hackathon\video\durations.json E:\kaira-video\
# 3. paced screen recording of the real app
cd apps\sunday; node e2e\record-narrated.mjs http://localhost:3300 E:\kaira-video\video E:\kaira-video\durations.json
#    rename the .webm in E:\kaira-video\video to screen.webm; put the "starts" it prints into mux_narrated.sh (S=...)
# 4. mux with Debian's ffmpeg in a throwaway container
copy ..\..\docs\hackathon\video\mux_narrated.sh E:\kaira-video\mux.sh
docker run --rm -v "E:\kaira-video:/w" python:3.11-slim sh /w/mux.sh
copy E:\kaira-video\kaira-narrated.mp4 ..\..\docs\hackathon\media\kaira-narrated-walkthrough.mp4
```

Watch the whole MP4 before publishing. The synthetic voice is clear but not natural; **a human voice-over over the same
screen recording is better for a public submission** (OBS or Clipchamp: import `screen.webm`, record the script in
`narration_segments.txt`, export MP4). Either way the recording types the Telugu lines into the Speak box; a recording
with live speech (steps below) shows the voice input itself.

There is **no public video URL yet**. The narrated MP4 exists (synthetic voice, typed lines, 2:11 against a ~2:00 script;
trim if the official rules set a hard limit). A human-narrated or live-speech version is optional and must be recorded
by a person (steps below). Upload the chosen file (YouTube unlisted or Drive), paste the link into the submission form
and record it in SUBMISSION_CHECKLIST.md.

## Recording the narrated public video (about 2 minutes)

Equipment: a laptop with Chrome, a headset microphone, OBS Studio or the Windows Game Bar (Win + Alt + R) to record
the screen with voice.

1. `docker compose -f docker-compose.kaira.yml down -v` then `up --build` (fresh demo shop, stock 55.5 kg potatoes).
2. Open http://localhost:3300 in Chrome, allow the microphone for localhost, zoom 110 %.
3. Follow DEMO_SCRIPT_2MIN.md shot by shot; speak the counter lines into the *Speak* button in Telugu (or Hindi).
   Check each line in the box before pressing *Add*; correct a misheard word on camera if it happens: that is the point.
4. If speech recognition fails (network, noise), use *Send lines* (sample replay) and say clearly that it is a written sample.

## Shot list

| # | Shot | Duration | Narration (short) |
|---|---|---|---|
| 1 | Landing page, slow scroll over the 4 steps | 0:00–0:10 | The kirana problem: every sale is spoken, almost none is written down |
| 2 | Dashboard, *Start at the counter* | 0:10–0:20 | Kaira turns the counter conversation into verified bookkeeping |
| 3 | Counter: consent, Speak in Telugu, Add ×4 | 0:20–0:55 | Speak, check, add. Wispr Flow dictation works in the same box |
| 4 | *What Kaira understood* + End conversation | 0:55–1:10 | "3 kaadu, 4 kilo": a correction, not a price and not a second sale |
| 5 | Proposed sale: terms, evidence | 1:10–1:20 | Every number has the words behind it |
| 6 | Confirm exact terms → *Business updated* | 1:20–1:40 | Nothing changes until the owner approves; then exactly once |
| 7 | Ask in Telugu, refused change, briefing | 1:40–2:00 | Answers from the shop's own records; the books change only through approved sales |

Close on the landing page with the tagline: *Your business speaks. Kaira understands. Your books stay accurate.*
