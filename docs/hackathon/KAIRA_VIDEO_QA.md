# Kaira video QA (30 Nov 2026, orb-page UI, build 4cbbdb5)

Both masters were re-recorded on the final glass UI with Kaira's own orb page, each on a freshly seeded synthetic stack
(`kaira-video-orb` for the main demo, `kaira-video-orbw` for the walkthrough). Checked with ffprobe (format), a full
ffmpeg decode, and extracted frames viewed one by one. The previous-UI masters are kept in
`artifacts/maargh-video/previous-ui/`.

| | Main demo | Feature walkthrough |
|---|---|---|
| File | `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` |
| Size, SHA-256 prefix | 7,099,587 B, `bf0b3a6890b49d03` | 19,133,074 B, `a2bf56d1c82b8d04` |
| Duration | **2:54.4** (174.37 s; under 3:00, about 9 s over the ~2:45 target) | **7:55.2** (475.17 s; brief 5–8 min) |
| Video | H.264, 1920×1080, 30 fps, yuv420p | same |
| Audio | AAC stereo 48 kHz, **silent** (replace with the human narration) | same |
| Full decode | no errors | no errors |
| Poster | `KAIRA_MAIN_DEMO_SILENT_poster.png` | `…_WALKTHROUGH_SILENT_poster.png` |
| Subtitles | `KAIRA_MAIN_DEMO.srt`: 26 cues, timed to the measured scene starts | none (no narration script exists for it) |
| Scene times | `KAIRA_MAIN_DEMO_timeline.json`: 9 scenes, all completed without errors | `…_timeline.json`: 18 chapters, all completed without errors |

## The orb transition (checked frame by frame, 2–4 fps contact sheets)

| Video | Time | Shows |
|---|---|---|
| Main S1 | 0:10–0:14 | After sign-in: Kaira's page, large orb, "Ready. Not listening."; Dashboard clicked: the orb is caught mid-flight shrinking toward the sidebar, then sits docked beside KAIRA |
| Main S9 | 2:42–2:44 | The docked orb is clicked: it grows from the sidebar back to the large orb on Kaira's page |
| Walkthrough W02 | 0:23–0:24 | Same shrink into the dock on leaving Kaira's page |
| Walkthrough W18 | 7:42–7:44 | Grow back from the dock; the orb is amber, "Awaiting owner approval, 2 decisions waiting", because the walkthrough left two real decisions pending |

## Frames checked (content)

| Video, time | Frame shows | Check |
|---|---|---|
| Main 0:52 | Counter: amber orb "Awaiting owner approval"; Telugu transcript (Typed); Potatoes 4 kg agreed ₹40 → ₹38; proposal ₹152; honesty label | Correct and honest |
| Main 1:15 | Inventory: Potatoes **51.5 kg**; movement **−4 kg** counter sale; small orb docked in the navigation | Database read |
| Walkthrough 7:25 | WovenWhale meetings (signed in as the demo founder) | |

## Honesty checks

- No synthetic narration, no generated or mock UI, no slideshow. All footage is the running app.
- **No live microphone is shown.** Counter lines are typed into the box *Speak* fills; an on-screen label says so in
  every counter scene. The orb page never requests the microphone (asserted in `e2e/orb-page.spec.ts`).
- The orb's colour on Kaira's page is the real state from the server (pending decisions → amber; none → idle).
- Every number on screen comes from a real backend operation on the fresh synthetic seed (55.5 → 51.5 kg, ₹152).

## Known weaknesses

- **WovenWhale meetings** appear only as an empty list (W17); the capture flow exists but was not recorded.
- **Main length** 2:54 against ~2:45: the sign-in and orb page in S1 took 22 s. Trim S9's landing-page tail if a hard
  limit applies.
- The dashboard shows a skeleton for about half a second after the orb shrinks (real loading, not edited out).
