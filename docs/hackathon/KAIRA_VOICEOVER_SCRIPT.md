# Kaira: human voice-over script (main video, about 3:30)

Read naturally, at roughly 145 words per minute. The silent master `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` is
cut to these slots; each slot starts when its scene title appears. The subtitle file
`artifacts/maargh-video/KAIRA_MAIN_DEMO.srt` follows this text.

**Changes from the supplied script, and why.** Kaira has **no customer balances, payments or expenses**
(KAIRA_FINAL_BASELINE.md: Not implemented), so the script covers only features the footage really shows. Slot 3
no longer says the owner "speaks" in this recording, because the counter lines are typed into the box the *Speak* button
fills, and the video says so on screen. Everything else keeps the supplied meaning.


Slot times are in `artifacts/maargh-video/KAIRA_MAIN_DEMO_timeline.json` (start_s / end_s per scene).

| Slot | Scene | Scene on screen | Narration |
|---|---|---|---|
| 1 | M1 | Landing; sign in; Kaira's page with the large orb | "Running a small business means handling customers, suppliers, stock and daily decisions at once. KAIRA brings those everyday operations into one calm workspace. The orb always shows what KAIRA is really doing." |
| 2 | M2 | Dashboard; the orb shrinks into the navigation; analytics tabs | "The dashboard shows the shop at a glance: today's revenue, what is running low, and what sells. Deeper analysis waits in tabs, like how negotiations end and where prices drift from the list." |
| 3 | M3 | Counter: consent, Start, Telugu, the first two lines | "At the counter, the owner taps Speak or dictates, in Telugu, Hindi or English. Each line lands in an editable box before it is added. In this recording, the lines are typed into that same box." |
| 4 | M4 | Correction 3 → 4 kg, counteroffer 40 → 38, agreement; End conversation; proposed sale with evidence | "Here the customer corrects three kilos to four and bargains forty down to thirty-eight. KAIRA follows the negotiation, proposes the sale with the exact words behind every number, and changes nothing yet." |
| 5 | M5 | Confirm → Yes, record this sale; Business updated | "Only when the owner approves does KAIRA record it: four kilos at thirty-eight rupees, one hundred fifty-two. Stock and revenue update exactly once." |
| 6 | M6 | Inventory: Potatoes and the −4 kg movement; Orders: the ₹152 order | "Every change is traceable. Inventory shows the four-kilo counter sale, and the order links back to the decision that created it." |
| 7 | M7 | Decisions: a history row opens to its evidence | "Each decision keeps its evidence and its history: what was proposed, who approved it, and when." |
| 8 | M8 | Operations: Daily report prepared, terms approved | "Operations work the same way. KAIRA prepares a daily report or a purchase-order draft, and nothing runs until the owner approves the exact terms." |
| 9 | M9 | Ask: today's sales, the Telugu low-stock question, a price change refused | "With Ask KAIRA, owners ask in their own language: today's sales, which items are running low. Answers are computed from the shop's own records. Ask only reads, so it refuses to change a price. Changes happen only through decisions the owner confirms." |
| 10 | M10 | Memory: facts with their sources | "KAIRA remembers what happened, and every memory shows where it came from." |
| 11 | M11 | The orb grows back; the landing page | "KAIRA: one intelligent companion for the everyday work of a local business." |


## Recording checklist (human voice-over)

1. Quiet room, phone or USB microphone 15–20 cm away, no music.
2. Record each slot as a separate take, at most its slot length. Leave about 0.3 s of silence at the start.
3. Export WAV or M4A, 48 kHz.
4. Replace the silent track:
   `ffmpeg -i KAIRA_MAIN_DEMO_SILENT.mp4 -i narration.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -shortest KAIRA_MAIN_DEMO.mp4`
   For per-slot takes, place each one at its slot start (`adelay`), as in KAIRA_VIDEO_STORYBOARD.md.
5. Check the loudness is around −16 LUFS and that the voice does not run past each scene.
