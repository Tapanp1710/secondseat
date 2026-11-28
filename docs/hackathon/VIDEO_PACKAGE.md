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

### Narrated version: prepared, not yet exported

A narrated MP4 is ready to produce from the real app with a **local, offline Windows voice** (Microsoft Heera, en-IN;
no cloud or paid service). Status on 29 Nov 2026: the narration (7 segments, 2:04) was rendered and a paced 2:10
screen recording of the real Docker app was made with segment start times logged; the final mux to MP4 failed because
the C: drive was full (5 MB free). No narrated MP4 exists yet.

Files in `video/`: `narration_segments.txt` (script), `tts_local_voice.ps1` (renders seg1..7.wav),
`apps/sunday/e2e/record-narrated.mjs` (repository root) (records the paced walkthrough, writes `timeline.json` with the start of
each segment), `mux_narrated.sh` (ffmpeg: delays each segment to its start, H.264 720p + AAC MP4).

To finish (about 5 minutes, needs ~300 MB free on C:):

```powershell
# 1. fresh demo shop (stock 55.5 kg)
docker compose -f docker-compose.kaira.yml down -v; docker compose -f docker-compose.kaira.yml up -d
# 2. narration (writes seg1.wav..seg7.wav next to the segments file)
mkdir $env:TEMP\kaira-narr; copy docs\hackathon\video\narration_segments.txt $env:TEMP\kaira-narr\segments.txt
powershell -ExecutionPolicy Bypass -File docs\hackathon\video\tts_local_voice.ps1 -Out $env:TEMP\kaira-narr
copy docs\hackathon\video\durations.json $env:TEMP\kaira-narr\
# 3. paced screen recording of the real app
cd apps\sunday; node e2e\record-narrated.mjs http://localhost:3300 $env:TEMP\kaira-narr\video $env:TEMP\kaira-narr\durations.json
#    rename the .webm in $env:TEMP\kaira-narr\video to screen.webm; put the "starts" it prints into mux_narrated.sh (S=...)
# 4. mux with Debian's ffmpeg in a throwaway container
copy ..\..\docs\hackathon\video\mux_narrated.sh $env:TEMP\kaira-narr\mux.sh
docker run --rm -v "$env:TEMP\kaira-narr:/w" python:3.11-slim sh /w/mux.sh
copy $env:TEMP\kaira-narr\kaira-narrated.mp4 ..\..\docs\hackathon\media\
```

Watch the whole MP4 before publishing. The synthetic voice is clear but not natural; **a human voice-over over the same
screen recording is better for a public submission** (OBS or Clipchamp: import `screen.webm`, record the script in
`narration_segments.txt`, export MP4). Either way the recording types the Telugu lines into the Speak box; a recording
with live speech (steps below) shows the voice input itself.

There is **no public video URL yet**. A narrated version with real speech must be recorded by a person (steps below);
upload it (YouTube unlisted or Drive) and paste the link into SUBMISSION_CHECKLIST.md.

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
