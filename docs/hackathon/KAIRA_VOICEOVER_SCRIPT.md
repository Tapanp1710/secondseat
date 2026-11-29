# Kaira: human voice-over script (main video, about 2:45)

Read naturally, at roughly 145 words per minute. The silent master `artifacts/maargh-video/KAIRA_MAIN_DEMO_SILENT.mp4` is
cut to these slots; each slot starts when its scene title appears. The subtitle file
`artifacts/maargh-video/KAIRA_MAIN_DEMO.srt` follows this text.

**Changes from the supplied script, and why.** Kaira has **no customer balances, payments or expenses**
(KAIRA_FINAL_BASELINE.md: Not implemented), so slots 5 and 6 are rewritten to features the footage really shows. Slot 2
no longer says the owner "speaks" in this recording, because the counter lines are typed into the box the *Speak* button
fills, and the video says so on screen. Everything else keeps the supplied meaning.

| Slot | Time | Scene on screen | Narration |
|---|---|---|---|
| 1 | 0:00–0:16 | Landing page; sign in; dashboard | "Running a small business means handling customers, suppliers, stock and daily decisions at the same time. Important details get lost between conversations, notebooks and spreadsheets. KAIRA brings those everyday operations into one intelligent workspace." |
| 2 | 0:16–0:34 | Counter: the voice orb, consent, *Start*, language Telugu, the first two lines appear in the speech box | "KAIRA is designed around voice. At the counter, the owner taps Speak, or dictates, and each line lands in an editable box that can be corrected before it is added. The orb shows what KAIRA is really doing. In this recording, the lines are typed into that same box." |
| 3 | 0:34–0:56 | Correction "3 kaadu, 4 kilo", counteroffer 40 → 38, agreement; *Negotiations* panel; *End conversation*; proposed sale with evidence | "Business conversations contain prices, quantities, counteroffers and corrections. KAIRA turns them into structured information, without treating discussion as agreement. Here the customer corrects three kilos to four and bargains forty down to thirty-eight. KAIRA proposes the sale, shows the exact words behind every number, and changes nothing yet." |
| 4 | 0:56–1:18 | *Confirm* → *Yes, record this sale*; "Business updated" card (55.5 → 51.5 kg, revenue +₹152); Inventory | "Only when the owner approves does KAIRA record the sale. It calculates the total, four kilos at thirty-eight rupees, one hundred fifty-two, and updates stock and revenue exactly once. Inventory stays connected to every sale and stock movement." |
| 5 | 1:18–1:36 | Orders: the counter order "Confirmed from a decision"; Decisions | "Every sale stays traceable. The order links back to the decision that created it, and the decision keeps its history: what was proposed, who approved it, and when." |
| 6 | 1:36–1:50 | Operations: reorder suggestions and owner-approved actions | "KAIRA also watches stock. It suggests what to reorder from real sales and stock levels, and any purchase order still waits for the owner's approval." |
| 7 | 1:50–2:15 | Ask: "How much did I sell today?", "aloo ka stock kitna hai?", the Telugu low-stock question | "With Ask KAIRA, owners ask practical questions in their own language: today's sales, how much stock is left, which items are running low. Answers are computed from the shop's own records, not made-up figures." |
| 8 | 2:15–2:33 | Ask: "set the aloo price to 30" is refused; Decisions | "Dependable automation needs boundaries. Ask KAIRA only reads. It refuses to change a price. Business changes happen only through decisions the owner confirms, and a confirmed sale can't be recorded twice." |
| 9 | 2:33–2:45 | Dashboard, then the landing page | "KAIRA helps local businesses spend less time managing scattered information and more time running their business. One intelligent companion for everyday business operations." |

## Recording checklist (human voice-over)

1. Quiet room, phone or USB microphone 15–20 cm away, no music.
2. Record each slot as a separate take, at most its slot length. Leave about 0.3 s of silence at the start.
3. Export WAV or M4A, 48 kHz.
4. Replace the silent track:
   `ffmpeg -i KAIRA_MAIN_DEMO_SILENT.mp4 -i narration.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -shortest KAIRA_MAIN_DEMO.mp4`
   For per-slot takes, place each one at its slot start (`adelay`), as in KAIRA_VIDEO_STORYBOARD.md.
5. Check the loudness is around −16 LUFS and that the voice does not run past each scene.
