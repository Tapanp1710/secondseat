# Kaira video storyboard and feature coverage

Two silent masters, both from real recordings of the running app (`kaira-video` stack, fresh synthetic seed). There is
no generated footage, no synthetic narration, no fake microphone activity, and no mock UI. In this recording the counter
lines are **typed into the box the Speak button fills**, and both videos say so on screen during the counter scenes.

| Video | File | Length | Format |
|---|---|---|---|
| Main submission demo | `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` | ≈2:47 | 1920×1080, 30 fps, H.264 + silent stereo AAC (replaceable) |
| Complete feature walkthrough | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` | ≈7–8 min | same |

Narration: KAIRA_VOICEOVER_SCRIPT.md (main video). Subtitles: `artifacts/maargh-video/KAIRA_MAIN_DEMO.srt`. Exact scene
times: `artifacts/maargh-video/*_timeline.json`. Shots: KAIRA_SHOT_LIST.md.

## Main video scenes

| Scene | Slot | Shows (real) |
|---|---|---|
| S1 The problem | 0:00–0:22 | Landing page; demo sign-in; Kaira's own page with the large orb; Dashboard in the navigation: the orb shrinks into its dock |
| S2 Voice-first counter | 0:22–0:40 | Counter, orb idle → reviewing; consent; Start; Telugu; two lines in the speech box; honesty label |
| S3 Negotiation intelligence | 0:40–1:02 | Correction 3 → 4 kg, counteroffer 40 → 38, agreement; Negotiations panel; End conversation; proposed sale with evidence |
| S4 Sale and inventory | 1:02–1:24 | Confirm → Yes; Business updated 55.5 → 51.5 kg, revenue; Inventory row and −4 kg movement |
| S5 Traceable records | 1:24–1:42 | Orders: ₹152 counter order, confirmed from a decision; Decisions history |
| S6 Operations and alerts | 1:42–1:56 | Operations: reorder suggestions and owner-approved actions |
| S7 Ask Kaira | 1:56–2:21 | "How much did I sell today?", "aloo ka stock kitna hai?", the Telugu low-stock question, with computed evidence |
| S8 Trust and control | 2:21–2:39 | "set the aloo price to 30" refused (Ask only reads); Decisions: confirmed once, applied as an order |
| S9 Closing | 2:39–2:54 | Dashboard; the docked orb is clicked and grows back into Kaira's page; then the landing page |

## Feature-to-video mapping

| Feature (KAIRA_FINAL_BASELINE.md) | Main | Walkthrough | Note |
|---|---|---|---|
| Sign-in, business selection, demo workspace | S1 | W01 | |
| Dashboard | S1, S9 | W02 | |
| Voice orb with real states | S2–S4 | W03–W06 | idle, reviewing, awaiting approval, approved / applied |
| Speak / Pause / Resume / Stop controls, mic indicator | visible, not pressed | W03 (visible) | **Live microphone is not shown**: there is none in headless recording. Lifecycle proven by mocked browser tests (e2e/orb-voice.spec.ts) |
| Typed / dictated lines (Telugu) | S2–S3 | W03–W04 | Labelled "typed" |
| Correction, counteroffer, agreement, not agreed | S3 | W04, W07 | W07 sample replay includes onions "not agreed" |
| Proposed sale with evidence, nothing changes yet | S3 | W05 | |
| Owner approval, exactly once, stock and revenue | S4, S8 | W06 | |
| Sample replay (written sample) | — | W07 | Labelled as not live |
| Decisions: clarify, defer, reject, history | S5, S8 | W08 | |
| Inventory, history, restock, price | S4 | W09 | |
| Orders, traceability to the decision | S5 | W10 | |
| Operations: reorder, owner-approved purchase orders | S6 | W11 | |
| Ask Kaira (en / hi / te), grounded answers | S7 | W12 | |
| Ask refuses changes; daily briefing | S8 | W13 | |
| Memory | — | W14 | |
| Store | — | W15 | |
| Notifications | — | W16 | |
| WovenWhale meetings | — | W17 | Signed in as the demo founder (owner of both businesses) |
| Server live capture (faster-whisper / Sarvam) | — | — | **Excluded:** off in the Docker demo |
| Speaker enrolment, transcript redaction | — | partly (W06 page) | Visible on the counter page; not exercised |
| Customers, credit, payments, expenses, kirana follow-ups | — | — | **Excluded: not implemented** (KAIRA_FINAL_BASELINE.md) |
| Physical microphone, Wispr Flow | — | — | **Excluded:** needs the owner's hardware test |

## Adding the human narration

See KAIRA_VOICEOVER_SCRIPT.md (recording checklist). Per-slot takes go at the scene start times in
`KAIRA_MAIN_DEMO_timeline.json`, for example
`ffmpeg -i KAIRA_MAIN_DEMO_SILENT.mp4 -i s1.wav -i s2.wav ... -filter_complex "[1]adelay=1200|1200[a1];[2]adelay=17240|17240[a2];...;[a1][a2]...amix=inputs=9:normalize=0,loudnorm=I=-16:TP=-1.5[a]" -map 0:v -map "[a]" -c:v copy -c:a aac KAIRA_MAIN_DEMO.mp4`.
