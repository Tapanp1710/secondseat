# Kaira: human voice-over script (final submission cut, 2:52.5)

> **No separate narration script was supplied for this task.** The brief asked for "the exact human narration script
> supplied for this task", but no script text came with it. This document therefore keeps the existing 11-slot narration
> (one slot per scene), checked against the final cut. Only slot 1 was shortened (see *Changes* below). Nothing was added.

- **Video:** `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4`. It runs 172.5 s (2:52.5) at 1920×1080 and 30 fps,
  in H.264 with a silent stereo AAC 48 kHz track.
- **Slot times:** `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json` (`start_s` / `end_s` per scene, in the cut).
  Each slot starts when its scene starts, and the scene's caption fades in 0.5 s later.
- **Subtitles:** `artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt`, generated from the *Narration* column below by
  `docs/hackathon/video/make_srt.py`. That script reads the first table that has a *Narration* column, so keep exactly
  11 numbered rows in scene order.
- **Pace:** read naturally at about 140–150 words per minute. *Seconds available* is the scene length in the cut. The
  subtitles use the scene minus 0.9 s (0.6 s lead-in, 0.3 s tail), and every slot below fits that window at 140 wpm.
- **Shots:** KAIRA_SHOT_LIST.md. **Recording and mixing:** KAIRA_VOICEOVER_RECORDING_GUIDE.md.

| Slot | Scene | Cut time | On screen | Narration | Words | Seconds available |
|---|---|---|---|---|---|---|
| 1 | M1 | 00:00.0–00:14.3 | Landing page; *Sign in to the demo shop*; demo account filled, *Continue*; *Sharma Kirana Store*; Kaira's own page with the large orb, "Ready. Not listening." | "Running a small business means juggling customers, suppliers, stock and daily decisions. KAIRA brings that everyday work into one calm workspace, and its orb shows what KAIRA is really doing." | 30 | 14.3 |
| 2 | M2 | 00:14.3–00:33.3 | The orb shrinks into the navigation; Dashboard (revenue today ₹0.00, revenue 7 days ₹10,063.50, low stock Ghee 0.5 l, best sellers); Insights; analytics tabs *Negotiations & prices*, *Overview* | "The dashboard shows the shop at a glance: today's revenue, what is running low, and what sells. Deeper analysis waits in tabs, like how negotiations end and where prices drift from the list." | 33 | 19.0 |
| 3 | M3 | 00:33.3–00:53.3 | Counter: consent ticked; *Start counter conversation*; language తెలుగు; lines 1–2 typed into the speech box and added; label "Lines typed into the Speak box for this recording (no live microphone)" | "At the counter, the owner taps Speak or dictates, in Telugu, Hindi or English. Each line lands in an editable box before it is added. In this recording, the lines are typed into that same box." | 36 | 20.0 |
| 4 | M4 | 00:53.3–01:17.3 | Lines 3–4 (3 → 4 kg, ₹40 → ₹38, "సరే, 38."); Negotiations: Potatoes 4 kg, Agreed ₹38; orb "Awaiting owner approval"; *End conversation*; proposal "Record sale: 4 kg Potatoes at ₹38/kg = ₹152", Pending, four evidence lines | "Here the customer corrects three kilos to four and bargains forty down to thirty-eight. KAIRA follows the negotiation, proposes the sale with the exact words behind every number, and changes nothing yet." | 32 | 24.0 |
| 5 | M5 | 01:17.3–01:29.6 | *Confirm*; "You are about to approve exactly this" (4 kg, ₹38/kg, ₹152); *Yes, record this sale*; "Applied as order 92"; *Business updated*: Potatoes 55.5 kg → 51.5 kg, revenue today ₹152, orders today 1 | "Only when the owner approves does KAIRA record it: four kilos at thirty-eight rupees, one hundred fifty-two. Stock and revenue update exactly once." | 23 | 12.3 |
| 6 | M6 | 01:29.6–01:45.1 | Inventory: Potatoes 51.5 kg; movement −4 kg "Counter sale"; Orders: the ₹152 counter order opened, "Potatoes · 4 kg at ₹38/kg", "Confirmed from a decision" | "Every change is traceable. Inventory shows the four-kilo counter sale, and the order links back to the decision that created it." | 21 | 15.5 |
| 7 | M7 | 01:45.1–01:53.6 | Decisions: no pending decisions; the history row opens to its evidence and history (proposed by Kaira; confirmed and recorded, order 92, by the owner) | "Each decision keeps its evidence and its history: what was proposed, who approved it, and when." | 16 | 8.5 |
| 8 | M8 | 01:53.6–02:06.1 | Operations: *Daily report* → "Daily report proposed."; *Approve these terms*; the report joins History as Verified / Executed; a Ghee purchase-order draft still waits for approval | "Operations work the same way. KAIRA prepares a daily report or a purchase-order draft, and nothing runs until the owner approves the exact terms." | 24 | 12.5 |
| 9 | M9 | 02:06.1–02:29.6 | Ask: "How much did I sell today?" → ₹152 from 1 order; the Telugu low-stock question → Ghee and Ginger with days of cover; "set the aloo price to 30" → "I can't do that … Nothing was changed." | "With Ask KAIRA, owners ask in their own language: today's sales, which items are running low. Answers are computed from the shop's own records. Ask only reads, so it refuses to change a price. Changes happen only through decisions the owner confirms." | 42 | 23.5 |
| 10 | M10 | 02:29.6–02:38.6 | Memory: the counter sale, the owner decision and the agreed negotiation, each Verified with its source; customer preferences marked "Inferred, not verified" | "KAIRA remembers what happened, and every memory shows where it came from." | 12 | 9.0 |
| 11 | M11 | 02:38.6–02:51.6 | The docked orb grows back into Kaira's page; the landing page; fade to black (video ends 02:52.5) | "KAIRA: one intelligent companion for the everyday work of a local business." | 12 | 13.0 |

Total: 281 words over 2:52.5, about 98 words per minute overall. The slack sits in the scenes where the screen does the
talking (M4 proposal, M6, M10, M11).

### Speaking time per slot (words ÷ rate)

| Slot | Words | At 140 wpm | At 145 wpm | At 150 wpm | Subtitle window (scene − 0.9 s) |
|---|---|---|---|---|---|
| 1 | 30 | 12.9 s | 12.4 s | 12.0 s | 13.4 s (tightest slot) |
| 2 | 33 | 14.1 s | 13.7 s | 13.2 s | 18.1 s |
| 3 | 36 | 15.4 s | 14.9 s | 14.4 s | 19.1 s |
| 4 | 32 | 13.7 s | 13.2 s | 12.8 s | 23.1 s |
| 5 | 23 | 9.9 s | 9.5 s | 9.2 s | 11.4 s (spoken numbers take longer than the word count suggests) |
| 6 | 21 | 9.0 s | 8.7 s | 8.4 s | 14.6 s |
| 7 | 16 | 6.9 s | 6.6 s | 6.4 s | 7.6 s (tight) |
| 8 | 24 | 10.3 s | 9.9 s | 9.6 s | 11.6 s |
| 9 | 42 | 18.0 s | 17.4 s | 16.8 s | 22.6 s |
| 10 | 12 | 5.1 s | 5.0 s | 4.8 s | 8.1 s |
| 11 | 12 | 5.1 s | 5.0 s | 4.8 s | 12.1 s |

## Changes, and why

- **Slot 1 was shortened from 32 to 30 words.** At 140 wpm the old wording took about 13.7 s, longer than the 13.4 s
  subtitle window of the 14.3 s scene. "handling … at once. KAIRA brings those everyday operations into one calm workspace.
  The orb always shows …" became "juggling … KAIRA brings that everyday work into one calm workspace, and its orb shows …".
  The meaning is unchanged.
- **Other slots are unchanged.** Each one fits its slot in the cut, and each still matches what the cut shows: the cut
  only removed still holds after a scene's action had finished.
- **Only implemented features are named** (KAIRA_FINAL_BASELINE.md). Kaira has **no customer credit, payments or
  expenses**, and the narration does not mention them. Slot 5 says *revenue*: today's revenue rises by ₹152 (₹0.00 →
  ₹152). It does not say payment, collection or profit.
- **No live speech.** The counter lines are **typed into the box the Speak button fills**. The on-screen label says so
  throughout M3–M4, and slot 3 says so aloud. Do not describe this footage as live speech recognition. The orb page
  (M1, M11) never turns on the microphone; it reads "Ready. Not listening."
- The glass UI release shown here is **not publicly deployed**. Do not say "live at …" in the narration.

## Recording checklist (human voice-over)

1. Use a quiet room and a phone or USB microphone 15–20 cm away, with no music. Full guide:
   KAIRA_VOICEOVER_RECORDING_GUIDE.md.
2. Record each slot as a separate take, no longer than its *Seconds available*, with about 0.3 s of silence at the start.
   Alternatively, record one continuous take while watching the silent video.
3. Export WAV (48 kHz, mono or stereo) or a high-bitrate M4A/MP3.
4. Replace the silent track with one full-length narration file:
   `ffmpeg -i KAIRA_MAIN_DEMO_FINAL_SILENT.mp4 -i narration.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -ar 48000 -shortest KAIRA_MAIN_DEMO_FINAL.mp4`
   For per-slot takes, place each one at its slot start with `adelay`, then mix and normalise. The exact command with
   the real slot starts is in KAIRA_VOICEOVER_RECORDING_GUIDE.md.
5. Check that loudness is about −16 LUFS (true peak ≤ −1.5 dBTP), that no slot runs past its scene, and that the
   subtitles still match what you said. If you change a word, edit this table and re-run:
   `python docs/hackathon/video/make_srt.py artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt`
