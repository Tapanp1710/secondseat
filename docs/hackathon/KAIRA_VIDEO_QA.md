# Kaira video QA (30 Nov 2026)

Both masters were checked with ffprobe (format), a full ffmpeg decode, and extracted frames viewed one by one.

| | Main demo | Feature walkthrough |
|---|---|---|
| File | `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` |
| Size, SHA-256 prefix | 7,355,031 B, `a56ae59ff8e2e238` | 19,608,327 B, `1259e31639a56e2d` |
| Duration | **2:47.4** (167.37 s; the brief targets about 2:45, under 3:00) | **7:52.8** (472.8 s; brief 5–8 min) |
| Video | H.264, 1920×1080, 30 fps, yuv420p | same |
| Audio | AAC stereo 48 kHz, **silent** (replace with the human narration) | same |
| Full decode | no errors | no errors |
| Poster | `KAIRA_MAIN_DEMO_SILENT_poster.png` (landing page at 0:04) | `…_WALKTHROUGH_SILENT_poster.png` |
| Subtitles | `KAIRA_MAIN_DEMO.srt`: 26 cues from KAIRA_VOICEOVER_SCRIPT.md, timed to the measured scene starts | none (no narration script was supplied for it) |
| Scene times | `KAIRA_MAIN_DEMO_timeline.json`: 9 scenes, all completed without errors | `…_timeline.json`: 18 chapters, all completed without errors |

## Frames checked (main)

| Time | Frame shows | Check |
|---|---|---|
| 0:26 | Counter: new orb with status "Reviewing the conversation"; Telugu line typed into the Speak box; "Typed / dictated" badge; honesty label "Lines typed into the Speak box for this recording (no live microphone)" | Correct and honest |
| 0:48 | Transcript (4 lines, *Typed*); Negotiations: Potatoes 4 kg AGREED, ₹40 → ₹38; proposal "Record sale: 4 kg Potatoes at ₹38/kg = ₹152", evidence, Pending | Matches the scenario |
| 1:10 | Inventory: Potatoes **51.5 kg**; movement **−4 kg counter_sale** | Database read |
| 2:05 | Ask: the Telugu low-stock question answered with computed days of cover and suggested orders (Ghee, Ginger) | Grounded |
| 2:26 | Decisions: no pending; history "Record sale: 4 kg Potatoes … Confirmed · Applied as order 92" | Exactly once |

## Frames checked (walkthrough)

| Time | Frame shows |
|---|---|
| 3:00 | Counter after the sample replay: amber orb "Awaiting owner approval", "2 decisions waiting for you"; flow steps Captured → Understood → Proposed |
| 3:25 | Decisions: onions "Not agreed", "Needs clarification", the clarification note; the potato sale in history, applied as order 92 |
| 7:25 | WovenWhale meetings (signed in as the demo founder) |

## Honesty checks

- No synthetic narration, no generated or mock UI, no slideshow. All footage is the running app.
- **No live microphone is shown.** The counter lines are typed into the box *Speak* fills, and an on-screen label says
  so in every counter scene. The microphone lifecycle (permission, listening, pause, stop, denial) is proven only by
  **mocked** browser tests (`e2e/orb-voice.spec.ts`), and the videos do not claim otherwise.
- Every number on screen comes from a real backend operation on the fresh synthetic seed (55.5 → 51.5 kg, ₹152).
- No personal data: synthetic shop, synthetic accounts.

## Known weaknesses

- **WovenWhale meetings** appear only as an empty list (W17). The meeting capture flow exists (backend and browser tests)
  but was not recorded.
- **Main video length:** 2:47 against an approximately 2:45 target; it ends with 12 s on the dashboard and landing
  page, which can be trimmed if a hard limit applies.
- **Ask answers:** the Telugu low-stock answer is dense. Pause on it in the narration rather than reading it aloud.
