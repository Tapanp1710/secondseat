# Kaira video storyboard and feature coverage

Both videos are real recordings of the running app, made on dedicated video stacks with a fresh synthetic seed and
smooth capture (`apps/sunday/e2e/video-kit.mjs`). There is no generated footage, no synthetic narration, no fake
microphone activity and no mock UI. The counter lines are **typed into the box the Speak button fills**, and both
videos say so on screen during the counter scenes.

| Role | Video | File | Length | Timeline |
|---|---|---|---|---|
| **Primary: hackathon submission** | Final main demo (a cut of the main capture) | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4` | **2:52.5** (172.5 s) | `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json` |
| Supporting | Complete feature walkthrough | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4` | 6:15.0 | `artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_timeline.json` |
| Source of the cut (not submitted) | Uncut main master | `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` | 3:26.9 | `artifacts/maargh-video/KAIRA_MAIN_DEMO_timeline.json` |

All three share the same format: 1920×1080, constant 30 fps, H.264 (yuv420p), with a **silent** stereo AAC 48 kHz track
that a human narration replaces.

- **Narration:** KAIRA_VOICEOVER_SCRIPT.md (11 slots, final cut).
- **Subtitles:** `artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt` (22 cues).
- **Shots:** KAIRA_SHOT_LIST.md.
- **Recording the voice:** KAIRA_VOICEOVER_RECORDING_GUIDE.md.
- **Reproducing:** KAIRA_DEMO_RUNBOOK.md.

## How the final cut was made

`docs/hackathon/video/cut_main.py` removes **seven still holds** from the main capture, and nothing else. Each removed
stretch lies inside a period where the screen does not change, after a scene's action has finished. The parts are joined
with 0.2 s dissolves. The finishing is the same as the master: scene captions fade in 0.5 s after each scene start
(except M11), the honesty label shows during M3–M4, the video fades in over 0.8 s and out over 1.2 s, and the audio
track is silent.

| Removed (source s) | Length | Scene | Still image on both sides | Dissolve in the cut |
|---|---|---|---|---|
| 13.5–16.0 | 2.5 s | M1 | Kaira's page, orb idle | 00:13.3–00:13.5 |
| 92.5–98.0 | 5.5 s | M5 | *Business updated* card | 01:29.6–01:29.8 |
| 113.5–117.8 | 4.3 s | M6 | The opened ₹152 order | 01:44.9–01:45.1 |
| 126.5–132.8 | 6.3 s | M7 | Expanded decision with its evidence | 01:53.4–01:53.6 |
| 145.5–150.8 | 5.3 s | M8 | Approved daily report in History | 02:05.9–02:06.1 |
| 174.5–180.8 | 6.3 s | M9 | The refused price change | 02:29.4–02:29.6 |
| 190.0–192.8 | 2.8 s | M10 | Memory list | 02:38.4–02:38.6 |

## Primary: final main video scenes (times in the cut)

| Scene | Cut time | Shows (real) |
|---|---|---|
| M1 Kaira, your AI business companion | 00:00.0–00:14.3 | Landing page; *Sign in to the demo shop*; demo account filled; *Continue*; *Sharma Kirana Store*; Kaira's own page with the large orb, "Ready. Not listening." |
| M2 Your shop at a glance | 00:14.3–00:33.3 | The orb shrinks into the navigation; Dashboard (revenue today ₹0.00, revenue 7 days ₹10,063.50, orders 0, pending decisions 0, revenue-by-day chart, low stock Ghee 0.5 l, best sellers); Insights and reorder suggestions; analytics tabs *Negotiations & prices*, then *Overview*; scroll back to the top |
| M3 Speak the deal at the counter | 00:33.3–00:53.3 | Counter; consent; *Start counter conversation*; language తెలుగు; lines 1–2 typed into the speech box, each added (Customer, then Me (shopkeeper)); honesty label |
| M4 Kaira follows the negotiation | 00:53.3–01:17.3 | Lines 3–4: correction 3 → 4 kg, counteroffer ₹40 → ₹38, agreement; Negotiations panel: Potatoes 4 kg, Agreed ₹38; orb *Reviewing the conversation*, then *Awaiting owner approval*; *End conversation*; proposal "Record sale: 4 kg Potatoes at ₹38/kg = ₹152", Pending, with four evidence lines |
| M5 You approve. The books update. | 01:17.3–01:29.6 | *Confirm* → "You are about to approve exactly this" → *Yes, record this sale*; "Applied as order 92"; *Business updated*: Potatoes 55.5 kg → 51.5 kg, revenue today ₹152, orders today 1 |
| M6 Stock and orders, traced | 01:29.6–01:45.1 | Inventory: Potatoes 51.5 kg at ₹40/kg; movement −4 kg "Counter sale"; Orders: the ₹152 counter order opened ("Potatoes · 4 kg at ₹38/kg", "Confirmed from a decision") |
| M7 Every decision keeps its evidence | 01:45.1–01:53.6 | Decisions: none pending; the History row opens to its evidence and its history (proposed by Kaira; confirmed and recorded as order 92 by the owner) |
| M8 Operations: prepared, approved, verified | 01:53.6–02:06.1 | Operations: *Daily report* → "Daily report proposed." → *Approve these terms*; the report joins History as Verified / Executed; a Ghee purchase-order draft waits for approval |
| M9 Ask Kaira, answered from your records | 02:06.1–02:29.6 | "How much did I sell today?" → ₹152 from 1 completed order; "ఏ సరుకులు తక్కువగా ఉన్నాయి?" → Ghee and Ginger with days of cover; "set the aloo price to 30" → refused, "Nothing was changed." |
| M10 Kaira remembers, with sources | 02:29.6–02:38.6 | Memory: the sale, the owner decision and the agreed negotiation, each Verified with its source; inferred items marked "Inferred, not verified" |
| M11 Closing (caption-less) | 02:38.6–02:52.5 | The docked orb grows back into Kaira's page; the landing page; fade to black from 02:51.1 |

## Supporting: complete feature walkthrough (6:15)

| Chapter | Time | Shows |
|---|---|---|
| W01 Sign in and Kaira's own page | 00:00.0–00:18.0 | Landing, sign-in, business choice, the large orb |
| W02 Dashboard | 00:18.0–00:40.0 | Insights; every analytics tab (Sales, Products, Negotiations & prices, Bottlenecks, Overview) |
| W03 Counter: consent, language, speech box | 00:40.0–01:02.0 | Consent, start, Telugu, lines 1–2; honesty label |
| W04 Correction, counteroffer, agreement | 01:02.0–01:24.0 | Lines 3–4; Negotiations panel; honesty label |
| W05 Proposed sale with evidence | 01:24.0–01:40.0 | *End conversation*; ₹152 proposal with evidence |
| W06 Owner approval: stock and revenue change | 01:40.0–01:58.0 | Confirm → Yes; order 92; *Business updated* |
| W07 Sample replay (a written sample, not live) | 01:58.0–02:24.0 | *Send lines*; potatoes agreed, onions not agreed |
| W08 Decisions: clarify, and the history | 02:24.0–02:48.0 | *Ask for clarification* on a pending decision; History |
| W09 Inventory: stock and every movement | 02:48.0–03:06.0 | Potatoes; movements |
| W10 Orders: traced to the decision | 03:06.0–03:21.0 | The ₹152 order and its link to the decision |
| W11 Operations: prepare, approve, verify | 03:21.0–03:45.0 | Daily report prepared and approved; execution details |
| W12 Ask Kaira: grounded answers in three languages | 03:45.0–04:25.1 | English, Hindi ("aloo ka stock kitna hai?"), Telugu, "What should I reorder?" |
| W13 Ask only reads: a change is refused | 04:25.1–04:37.1 | "set the aloo price to 30" refused |
| W14 Memory with sources | 04:37.1–04:51.1 | Memory list |
| W15 Store: storefront orders | 04:51.1–05:03.1 | Storefront |
| W16 Notifications | 05:03.1–05:12.1 | Notification bell |
| W17 WovenWhale: a meeting becomes decisions and actions | 05:12.1–06:02.1 | Signed in as the demo founder; a typed meeting transcript analysed into decisions, action items and open questions |
| W18 Closing | 06:02.1–06:15.0 | Orb grows back; landing page |

## Feature-to-video mapping

| Feature (KAIRA_FINAL_BASELINE.md) | Final main (cut time) | Walkthrough | Note |
|---|---|---|---|
| Sign-in, business selection, demo workspace | M1 00:00–00:14 | W01 | |
| Kaira's own page; orb docks in the navigation and grows back | M1, M2 (00:14), M11 (02:38) | W01, W18 | |
| Dashboard, insights, analytics tabs | M2 00:14–00:33 | W02 | Main shows two tabs; the walkthrough shows all five |
| Voice orb with real states | M1, M3–M4, M11 | W01, W03–W05, W18 | On screen: *Ready. Not listening.*, *Processing what it heard*, *Reviewing the conversation*, *Awaiting owner approval*. The page is scrolled to the proposal during approval, so the approved / applied orb states are not on screen in either video |
| Speak / Pause / Resume / Stop controls, mic indicator | M3–M4: visible, not pressed | W03: visible | **No live microphone is shown**: there is none in headless recording. The lifecycle is covered by mocked browser tests (`e2e/orb-voice.spec.ts`) |
| Typed / dictated lines (Telugu) | M3–M4 00:33–01:17 | W03–W04 | Labelled on screen as typed |
| Correction, counteroffer, agreement, not agreed | M4 | W04, W07 | Onions "not agreed" appears only in the W07 sample replay |
| Proposed sale with evidence; nothing changes yet | M4 01:09–01:17 | W05 | |
| Owner approval, recorded exactly once; stock and revenue | M5 01:17–01:30 | W06 | 55.5 → 51.5 kg; revenue today +₹152 |
| Sample replay (written sample) | — | W07 | Labelled as not live |
| Decisions: clarify, defer, reject, history | M7 01:45–01:54 (history and evidence) | W08 (clarify, history) | The Defer (*Not now*) and *Reject* buttons are visible on the M4 proposal but not pressed |
| Inventory: stock, movements, restock, price | M6 01:30–01:39 | W09 | *Edit price* / *Restock* are visible, not used |
| Orders, traceability to the decision | M6 01:39–01:45 | W10 | |
| Operations: daily report, owner-approved purchase-order drafts | M8 01:54–02:06 | W11 | The purchase-order draft is shown waiting, not approved |
| Ask Kaira (en / hi / te), grounded answers | M9 02:06–02:30 (en, te) | W12 (en, hi, te) | |
| Ask refuses changes; daily briefing | M9 (refusal) | W13 | *Today's briefing* button visible in M9, not pressed |
| Memory with sources | M10 02:30–02:39 | W14 | |
| Store | — | W15 | |
| Notifications | — | W16 | |
| WovenWhale meetings: typed transcript analysed into decisions, action items, open questions | — | W17 | Signed in as the demo founder (owner of both businesses) |
| Server live capture (faster-whisper / Sarvam) | — | — | **Excluded:** off in the Docker demo (`LIVE_STT_PROVIDER: none`) |
| Speaker enrolment, transcript redaction | — | partly (counter page) | Visible on the counter page ("Shopkeeper voice", "Remove this conversation"); not exercised |
| Customer credit, payments, expenses, kirana follow-ups | — | — | **Excluded: not implemented** (KAIRA_FINAL_BASELINE.md) |
| Physical microphone, Wispr Flow | — | — | **Excluded:** needs the owner's hardware test |

## Adding the human narration

Follow KAIRA_VOICEOVER_RECORDING_GUIDE.md. Per-slot takes go at the scene starts in
`KAIRA_MAIN_DEMO_FINAL_timeline.json`: 0.0, 14.302, 33.303, 53.316, 77.317, 89.621, 105.124, 113.627, 126.135,
149.638 and 158.639 s. The guide has the full `adelay` + `amix` + `loudnorm` command.
