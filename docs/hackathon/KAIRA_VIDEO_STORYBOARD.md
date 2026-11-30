# Kaira video storyboard and feature coverage

Two silent masters, both from real recordings of the running app (dedicated video stacks, fresh synthetic seed, smooth capture: e2e/video-kit.mjs). There is
no generated footage, no synthetic narration, no fake microphone activity, and no mock UI. In this recording the counter
lines are **typed into the box the Speak button fills**, and both videos say so on screen during the counter scenes.

| Video | File | Length | Format |
|---|---|---|---|
| Main submission demo | `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` | 3:27 | 1920×1080, 30 fps, H.264 + silent stereo AAC (replaceable) |
| Complete feature walkthrough | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` | 6:15 | same |

Narration: KAIRA_VOICEOVER_SCRIPT.md (main video). Subtitles: `artifacts/maargh-video/KAIRA_MAIN_DEMO.srt`. Exact scene
times: `artifacts/maargh-video/*_timeline.json`. Shots: KAIRA_SHOT_LIST.md.

## Main video scenes

| Scene | Starts | Shows (real) |
|---|---|---|
| M1 Kaira, your AI business companion | 0:00 | Landing page; demo sign-in; business choice; Kaira's own page with the large orb |
| M2 Your shop at a glance | 0:17 | Dashboard (the orb shrinks into the navigation); analytics tabs: Negotiations & prices, Overview |
| M3 Speak the deal at the counter | 0:36 | Consent; Start; Telugu; two lines in the speech box; honesty label |
| M4 Kaira follows the negotiation | 0:56 | Correction 3 → 4 kg, counteroffer 40 → 38, agreement; Negotiations panel; End conversation; proposed sale with evidence |
| M5 You approve. The books update. | 1:20 | Confirm → Yes, record; Business updated 55.5 → 51.5 kg, ₹152 |
| M6 Stock and orders, traced | 1:38 | Inventory Potatoes and the −4 kg counter sale; the ₹152 order opened |
| M7 Every decision keeps its evidence | 1:58 | Decisions: the history row opens to evidence and audit trail |
| M8 Operations: prepared, approved, verified | 2:13 | Daily report prepared by Kaira, terms approved, executed and verified |
| M9 Ask Kaira, answered from your records | 2:31 | Today's sales; the Telugu low-stock question; "set the aloo price to 30" refused |
| M10 Kaira remembers, with sources | 3:01 | Memory with sources |
| M11 Closing | 3:13 | The docked orb grows back into Kaira's page; landing page; fade out |

## Feature-to-video mapping

| Feature (KAIRA_FINAL_BASELINE.md) | Main | Walkthrough | Note |
|---|---|---|---|
| Sign-in, business selection, demo workspace | M1 | W01 | |
| Dashboard | M2 | W02 | |
| Voice orb with real states | M1, M3–M5, M11 | W01, W03–W06, W18 | idle, reviewing, awaiting approval, approved / applied |
| Speak / Pause / Resume / Stop controls, mic indicator | visible, not pressed | W03 (visible) | **Live microphone is not shown**: there is none in headless recording. Lifecycle proven by mocked browser tests (e2e/orb-voice.spec.ts) |
| Typed / dictated lines (Telugu) | M3–M4 | W03–W04 | Labelled "typed" |
| Correction, counteroffer, agreement, not agreed | M4 | W04, W07 | W07 sample replay includes onions "not agreed" |
| Proposed sale with evidence, nothing changes yet | M4 | W05 | |
| Owner approval, exactly once, stock and revenue | M5 | W06 | |
| Sample replay (written sample) | — | W07 | Labelled as not live |
| Decisions: clarify, defer, reject, history | M7 | W08 | |
| Inventory, history, restock, price | M6 | W09 | |
| Orders, traceability to the decision | M6 | W10 | |
| Operations: reorder, owner-approved purchase orders | M8 | W11 | |
| Ask Kaira (en / hi / te), grounded answers | M9 | W12 | |
| Ask refuses changes; daily briefing | M9 | W13 | |
| Memory | M10 | W14 | |
| Store | — | W15 | |
| Notifications | — | W16 | |
| WovenWhale meetings: typed transcript analysed into decisions, action items, open questions | — | W17 | Signed in as the demo founder (owner of both businesses) |
| Server live capture (faster-whisper / Sarvam) | — | — | **Excluded:** off in the Docker demo |
| Speaker enrolment, transcript redaction | — | partly (W06 page) | Visible on the counter page; not exercised |
| Customers, credit, payments, expenses, kirana follow-ups | — | — | **Excluded: not implemented** (KAIRA_FINAL_BASELINE.md) |
| Physical microphone, Wispr Flow | — | — | **Excluded:** needs the owner's hardware test |

## Adding the human narration

See KAIRA_VOICEOVER_SCRIPT.md (recording checklist). Per-slot takes go at the scene start times in
`KAIRA_MAIN_DEMO_timeline.json`, for example
`ffmpeg -i KAIRA_MAIN_DEMO_SILENT.mp4 -i s1.wav -i s2.wav ... -filter_complex "[1]adelay=1200|1200[a1];[2]adelay=17240|17240[a2];...;[a1][a2]...amix=inputs=11:normalize=0,loudnorm=I=-16:TP=-1.5[a]" -map 0:v -map "[a]" -c:v copy -c:a aac KAIRA_MAIN_DEMO.mp4`.
