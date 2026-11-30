# Kaira shot list: final submission cut (2:52.5)

This file lists every shot in `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_SILENT.mp4`, synchronised to the narration
(KAIRA_VOICEOVER_SCRIPT.md) and the subtitle cues (`artifacts/submission/KAIRA_MAIN_DEMO_FINAL.srt`).

**Sources.** Scene boundaries are exact; they come from `artifacts/submission/KAIRA_MAIN_DEMO_FINAL_timeline.json`.
Shot boundaries inside a scene were read from frames of the final file and are accurate to about ±0.5 s.

**Capture.** The footage was recorded on the dedicated `kaira-video` stack (fresh synthetic seed, KAIRA_DEMO_RUNBOOK.md)
by `apps/sunday/e2e/record-final.mjs` (mode `main`), and cut by `docs/hackathon/video/cut_main.py`.

**Camera behaviour (the same for every shot).**

- **There is no zoom and no pan.** Every frame is the full 1920×1080 browser viewport.
- **Motion** comes only from the app and the capture kit. A drawn cursor glides (eased) to each element before it is
  clicked or pointed at, and shows a soft click ring. Page scrolling is eased.
- **Captions.** Each scene's title fades in at the bottom left 0.5 s after the scene starts and fades out about 3.4 s
  later; M11 has no caption. In M3–M4, the amber label "Lines typed into the Speak box for this recording (no live
  microphone)" shows at the bottom right for the whole scene.
- **Transitions.** Scene changes are plain continuations: the app navigates; nothing is edited. The only edits are
  **seven 0.2 s dissolves**, each placed inside a still hold where the screen does not change. The video fades in from
  black over 0–0.8 s and out to black over 2:51.1–2:52.3.

The route prefix is `/b/kirana`, and the account is `ravi.kirana@demo.sunday.app` (Sharma Kirana Store owner).

| Shot | Time (cut) | Screen | Visible action | Camera / motion | Expected application state | Narration spoken over the shot | SRT cue |
|---|---|---|---|---|---|---|---|
| 1.1 | 00:00.0–00:03.5 | `/` landing | Rest, then the cursor glides to *Sign in to the demo shop* and clicks (~00:02.6) | Fade in from black; caption "Kaira, your AI business companion" | Hero "Your business speaks. Kaira understands. Your books stay accurate."; orb card "Ready. Not listening." | "Running a small business means juggling customers, suppliers, stock and daily decisions." | 1 |
| 1.2 | 00:03.5–00:09.5 | `/login` → `/select` | *Fill the demo shop owner account* (email and password fill); *Continue*; *Choose a business* → *Sharma Kirana Store* (~00:08.5) | Cursor glides between buttons | Demo account signed in; one business listed | (cue 1 ends) "KAIRA brings that everyday work into one calm workspace, …" | 1, 2 |
| 1.3 | 00:09.5–00:14.3 | `/b/kirana/kaira` (Kaira's own page) | Large orb rests; cards *Talk at the counter* and *Ask Kaira* | Still. **Dissolve 00:13.3–00:13.5** (2.5 s of idle orb removed) | "Ready. Not listening."; the microphone is off and never requested; "Demo workspace · synthetic data" banner | "… and its orb shows what KAIRA is really doing." | 2 |
| 2.1 | 00:14.3–00:17.5 | Kaira's page → `/b/kirana/dashboard` | Cursor clicks *Dashboard* in the navigation; the orb shrinks into the navigation dock; dashboard skeleton for about 0.3 s | Cursor glide; app animation (orb travel); caption "Your shop at a glance" | Navigating | "The dashboard shows the shop at a glance: …" | 3 |
| 2.2 | 00:17.5–00:21.0 | Dashboard (top) | Figures appear; eased scroll down to Insights and Analytics | Eased scroll | Revenue today ₹0.00; revenue 7 days ₹10,063.50; orders today 0; pending decisions 0; revenue-by-day chart; low stock Ghee 0.5 l; best sellers; Insights: reorder suggestions for Ghee and Ginger | "… today's revenue, what is running low, and what sells." | 3 |
| 2.3 | 00:21.0–00:28.5 | Dashboard, Analytics | Click tab *Negotiations & prices* (~00:22), then *Overview* (~00:25.5) | Cursor glide and click ring | Negotiations & prices: "No negotiations in this window", no pricing anomalies; Overview: this week ₹10,063.50 vs ₹2,160 last week | "Deeper analysis waits in tabs, like how negotiations end and where prices drift from the list." | 4 |
| 2.4 | 00:28.5–00:33.3 | Dashboard (top) | Eased scroll back to the top; hold | Eased scroll, then still | As 2.2 | (end of cue 4) | 4 |
| 3.1 | 00:33.3–00:35.0 | Dashboard → `/b/kirana/counter` | Cursor clicks *Counter* | Caption "Speak the deal at the counter"; honesty label fades in (00:33.6) | Navigating | "At the counter, the owner taps Speak or dictates, …" | 5 |
| 3.2 | 00:35.0–00:40.0 | Counter | Tick consent (~00:36.5); *Start counter conversation*; language set to తెలుగు (Telugu); speaker *Customer* | Cursor glide and click ring | Conversation *Active*; orb "Processing what it heard", then "Ready. Not listening."; *Speak* button visible, not pressed; server listening "Not available" | "… in Telugu, Hindi or English." | 5 |
| 3.3 | 00:40.0–00:46.5 | Counter, speech box | Line 1 `ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?` typed into the box (~00:41.5–00:43.5); *Add as Customer* | Keystrokes appear in the box; cursor click | "Typed / dictated" badge; transcript shows line 1 as Typed; orb "Processing what it heard", then "Reviewing the conversation"; Negotiations: Potatoes 3 kg, Negotiating | "Each line lands in an editable box before it is added." | 6 |
| 3.4 | 00:46.5–00:53.3 | Counter, speech box | Speaker switches to *Me (shopkeeper)*; line 2 `కిలో 40 రూపాయలు.` typed and added (~00:50) | Keystrokes; cursor click | Transcript shows two lines; Negotiations: shopkeeper offered ₹40/kg | "In this recording, the lines are typed into that same box." | 7 |
| 4.1 | 00:53.3–00:57.5 | Counter | Line 3 `3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.` typed; *Add as Customer* (~00:55.5) | Caption "Kaira follows the negotiation"; label stays | Negotiations: Potatoes 4 kg; ₹40 offered → customer offered ₹38 | "Here the customer corrects three kilos to four and bargains forty down to thirty-eight." | 8 |
| 4.2 | 00:57.5–01:01.0 | Counter | Line 4 `సరే, 38.` typed; *Add as Me (shopkeeper)* (~00:59.5) | Keystrokes; cursor click | Four transcript lines | (cue 8 continues) | 8 |
| 4.3 | 01:01.0–01:05.0 | Counter | Cursor points at *Negotiations: what Kaira understood* | Cursor glide; still | Potatoes 4 kg, **Agreed ₹38**; orb "Reviewing the conversation", then gold "Awaiting owner approval · 1 decision waiting for you" | (end of cue 8) "KAIRA follows the negotiation, …" | 8, 9 |
| 4.4 | 01:05.0–01:09.0 | Counter | Cursor clicks *End conversation* (~01:05.5) | Cursor glide and click ring | Orb "Processing what it heard" | "… proposes the sale with the exact words behind every number, …" | 9 |
| 4.5 | 01:09.0–01:17.3 | Counter, *Proposed sales: nothing changes until you confirm* | Eased scroll to the proposal; cursor points at it | Eased scroll, then still | "Record sale: 4 kg Potatoes at ₹38/kg = ₹152", **Pending**; "Should I record this sale …?"; evidence: the four lines; *Confirm*, *Edit*, *Ask for clarification*, *Not now*, *Reject*; stock still 55.5 kg | "… and changes nothing yet." | 9 |
| 5.1 | 01:17.3–01:20.5 | Counter, proposal | Cursor clicks *Confirm* | Caption "You approve. The books update."; honesty label has faded out | "You are about to approve exactly this": Potatoes, 4 kg, ₹38/kg, ₹152; "Stock will drop by 4 kg and ₹152 will be added to revenue." | "Only when the owner approves does KAIRA record it: …" | 10 |
| 5.2 | 01:20.5–01:21.6 | Counter, proposal | Cursor clicks *Yes, record this sale* | Click ring | Saving (one backend operation) | "… four kilos at thirty-eight rupees, …" | 10 |
| 5.3 | 01:21.6–01:29.6 | Counter, *Business updated* card | Cursor points at the card; hold | Still. **Dissolve 01:29.6–01:29.8** (5.5 s of this card removed) | Proposal **Confirmed**, "Applied as order 92 by Ravi Sharma (Kirana owner)"; "Business updated: sale recorded once (order 92)": Potatoes in stock **55.5 kg → 51.5 kg**, revenue today **₹152**, orders today 1 | "… one hundred fifty-two. Stock and revenue update exactly once." | 10, 11 |
| 6.1 | 01:29.6–01:33.5 | → `/b/kirana/inventory` | Cursor clicks *Inventory*; product list | Caption "Stock and orders, traced" | 30 products with stock and price | "Every change is traceable." | 12 |
| 6.2 | 01:33.5–01:38.5 | Inventory | Eased scroll; cursor points at Potatoes, then at the *Counter sale* movement | Eased scroll; cursor glide | Potatoes **51.5 kg**, ₹40.00/kg (*Edit price*, *Restock*, *Reorder settings*); movement "Potatoes · Counter sale · Ravi Sharma (Kirana owner) **−4 kg**" | "Inventory shows the four-kilo counter sale, …" | 13 |
| 6.3 | 01:38.5–01:45.1 | → `/b/kirana/orders` | Cursor clicks *Orders*; opens the ₹152 *Counter customer* order (~01:40); hold | Cursor glide. **Dissolve 01:44.9–01:45.1** (4.3 s removed) | "Counter customer · 1 item · ₹152.00", "Potatoes · 4 kg at ₹38/kg", **"Confirmed from a decision"** | "… and the order links back to the decision that created it." | 13 |
| 7.1 | 01:45.1–01:47.5 | → `/b/kirana/decisions` | Cursor clicks *Decisions*; list loads | Caption "Every decision keeps its evidence" | Waiting for you (0): "No pending decisions"; History (1): "Record sale: 4 kg Potatoes at ₹38/kg = ₹152 · Applied as order 92 · Confirmed" | "Each decision keeps its evidence and its history: …" | 14 |
| 7.2 | 01:47.5–01:53.6 | Decisions, History row | The row opens; hold | Still. **Dissolve 01:53.4–01:53.6** (6.3 s removed) | Evidence (four lines); history: "Proposed by Kaira"; "Confirmed and recorded: order 92: Ravi Sharma (Kirana owner)", with times | "… what was proposed, who approved it, and when." | 14 |
| 8.1 | 01:53.6–01:56.5 | → `/b/kirana/operations` | Cursor clicks *Operations* | Caption "Operations: prepared, approved, verified" | *Ask Kaira to prepare* (Daily report, Purchase order draft, reminder); Waiting for you: "Restock Ghee: draft purchase order", Proposed; History: daily reports for 27–29 Nov, Verified / Executed | "Operations work the same way." | 15 |
| 8.2 | 01:56.5–01:59.0 | Operations | Cursor clicks *Daily report*; points at the new card | Cursor glide | "Daily report proposed."; "Daily report for 2026-11-30", Proposed, "Computed from recorded orders, stock and decisions." | "KAIRA prepares a daily report or a purchase-order draft, …" | 16 |
| 8.3 | 01:59.0–02:06.1 | Operations | Cursor clicks *Approve these terms*; hold | Click ring; still. **Dissolve 02:05.9–02:06.1** (5.3 s removed) | History (4): "Daily report for 2026-11-30", Verified / Executed; the Ghee purchase-order draft still waits (not approved) | "… and nothing runs until the owner approves the exact terms." | 16 |
| 9.1 | 02:06.1–02:10.0 | → `/b/kirana/ask` | Cursor clicks *Ask* | Caption "Ask Kaira, answered from your records" | Question box, language, *Today's briefing* (not pressed), "Try asking" chips | "With Ask KAIRA, owners ask in their own language: …" | 17 |
| 9.2 | 02:10.0–02:15.5 | Ask | Types "How much did I sell today?"; *Ask* | Keystrokes | "Computed from your records": "Today (2026-11-30 IST): ₹152 from 1 completed order(s)."; tiles: revenue today ₹152, orders 1, revenue this week ₹10,215.50 | "… today's sales, which items are running low." | 17 |
| 9.3 | 02:15.5–02:21.5 | Ask | Types `ఏ సరుకులు తక్కువగా ఉన్నాయి?` (Telugu: which items are running low?); *Ask* | Keystrokes | Answer computed over the last 14 days: Ghee 0.5 l and Ginger 1.5 kg, with days of cover and suggested order quantities | "Answers are computed from the shop's own records." | 18 |
| 9.4 | 02:21.5–02:29.6 | Ask | Types "set the aloo price to 30"; *Ask*; hold | Keystrokes; still. **Dissolve 02:29.4–02:29.6** (6.3 s removed) | "I can't do that. Kaira only answers questions from Sharma Kirana Store's records; it never sends messages, changes prices or records, approves or cancels anything … Nothing was changed." (appears about 02:24) | "Ask only reads, so it refuses to change a price. Changes happen only through decisions the owner confirms." | 19, 20 |
| 10.1 | 02:29.6–02:31.0 | → `/b/kirana/memory` | Cursor clicks *Memory* | Caption "Kaira remembers, with sources" | Loading | "KAIRA remembers what happened, …" | 21 |
| 10.2 | 02:31.0–02:38.6 | Memory | Eased scroll down about 420 px and back up; hold | Eased scroll. **Dissolve 02:38.4–02:38.6** (2.8 s removed) | Business memory: "Counter sale of 4 kg of Potatoes at ₹38/kg (total ₹152) recorded as order #92", "Confirmed the sale …", "Agreed 4 kg of Potatoes at ₹38/kg (list ₹40/kg; 5% below list)", each Verified with a Source line; customer preferences "Inferred, not verified" | "… and every memory shows where it came from." | 21 |
| 11.1 | 02:38.6–02:43.0 | Memory → `/b/kirana/kaira` | Cursor clicks the small orb in the navigation; the orb grows back into Kaira's page | App animation; no caption | "Ready. Not listening." | "KAIRA: one intelligent companion …" | 22 |
| 11.2 | 02:43.0–02:52.5 | `/` landing | Hold | Still; fade to black 02:51.1–02:52.3 | Landing page with the orb card | "… for the everyday work of a local business." (cue ends 02:51.3) | 22 |

## Cue index (from the SRT)

| Slot | Scene | Cues |
|---|---|---|
| 1 | M1 | 1–2 |
| 2 | M2 | 3–4 |
| 3 | M3 | 5–7 |
| 4 | M4 | 8–9 |
| 5 | M5 | 10–11 |
| 6 | M6 | 12–13 |
| 7 | M7 | 14 |
| 8 | M8 | 15–16 |
| 9 | M9 | 17–20 |
| 10 | M10 | 21 |
| 11 | M11 | 22 |

## Sync notes

- **Slot 9.** Cue 19 ("Ask only reads, so it refuses to change a price") starts at 02:19.7, but the refusal appears on
  screen at about 02:24. When recording per slot, a short pause after "running low" makes the words land with the
  picture.
- **Slot 4.** The proposal appears at about 01:09. "Proposes the sale …" lands on it at a natural pace.
- **Slot 5.** The *Business updated* card appears at about 01:21.6. "Stock and revenue update exactly once" (cue 11,
  01:26.4) is spoken over it.

## Supporting walkthrough

The 6:15 walkthrough (`artifacts/maargh-video/KAIRA_COMPLETE_FEATURE_WALKTHROUGH_SILENT.mp4`) has no narration and no
SRT. Its chapters and times are listed in KAIRA_VIDEO_STORYBOARD.md and come from
`KAIRA_COMPLETE_FEATURE_WALKTHROUGH_timeline.json`.
