# Two-minute demo script

Setup before recording: `docker compose -f docker-compose.kaira.yml up --build` (or `down -v` first for a fresh shop),
Chrome at http://localhost:3300, microphone allowed for localhost, signed in as the demo owner, on the Dashboard.
Every number on screen comes from the running app; nothing is mocked.
*Speak* (browser speech recognition) and OS dictation such as Wispr Flow are supported by design but have **not yet been
tested with a live microphone** in this build (VOICE_TEST_REPORT.md): rehearse once on the presentation
machine, and if recognition fails, type the lines or use the replay card.

| Time | Screen | Do | Say |
|---|---|---|---|
| 0:00–0:20 | Landing page → Dashboard | Show the 4-step strip, then the dashboard with *Revenue today* and *Start at the counter* | "Ravi runs a neighbourhood kirana. His customers bargain in Telugu, Hindi and English, often in one sentence. Typing every sale into accounting software isn't possible with a queue at the counter, so his books are always wrong. Kaira turns the conversation itself into verified bookkeeping." |
| 0:20–0:55 | Counter | Tick consent → *Start counter conversation*. Language **తెలుగు**. Tap **Speak** for each line, check the words, **Add** (the speaker switches automatically): **Customer** *"ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?"* → **Me** *"కిలో 40 రూపాయలు."* → **Customer** *"3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి."* → **Me** *"సరే, 38."* (Hindi works the same: *"आलू 3 किलो देना, कितने का है?" / "आलू 40 रुपये किलो।" / "3 नहीं, 4 किलो। 38 में दो।" / "ठीक है, 38।"*.) If the room is noisy or offline, start a new conversation and press **Send lines** in the *Sample conversation (replay)* card instead: it is labelled as a written sample and adds an onion negotiation that is never agreed | "Ravi just taps Speak and picks who's talking. The browser writes down the words; he can fix anything before it goes in. A dictation tool such as Wispr Flow can type into the same box too." |
| 0:55–1:20 | Counter: transcript, *What Kaira understood*, steps | Point at *3 కాదు, 4 కిలోలు* in the transcript and the Potatoes card at **4 kg, agreed ₹38**. Press **End conversation**. Show the proposed sale: 4 kg × ₹38 = ₹152 and the **Evidence** lines. (With the replay: Onions stays **NEGOTIATING** and is marked *Not agreed*) | "'3 kaadu, 4 kilo' means not three, four kilos. Kaira treats it as a quantity correction, not a price and not a second sale. It shows the exact words behind every number. Anything the customer never agreed to can't be recorded unless Ravi enters the terms himself." |
| 1:20–1:40 | Counter: proposed sale → impact | **Confirm** → panel shows exactly what will be recorded → **Yes, record this sale**. The steps go to *Applied*; the green panel shows *Potatoes in stock 55.5 kg → 51.5 kg*, *Revenue today ₹152* | "Nothing changes until Ravi approves. Then stock and revenue update once, in one transaction, with an audit trail. Those numbers are read back from the database." |
| 1:40–2:00 | Ask | Tap the mic, language **తెలుగు**, ask *"ఆలుగడ్డ స్టాక్ ఎంత ఉంది?"* (there is no chip for this question: if speech fails, type it, or press the chip *aloo ka stock kitna hai?*). Type *set the aloo price to 30* → refused, nothing changes. Then press **Today's briefing** | "Now Ravi can just ask, in Telugu, how many potatoes are left, and the answer comes from his own records. Ask only reads the books: asked to change a price, it refuses. The books change only through an approved sale. Your business speaks. Kaira understands. Your books stay accurate." |

## Backup lines (if asked)

- *Is it an LLM?* "The bookkeeping path is deterministic and auditable. An optional language model could only reword
  facts that were already computed, and it's switched off here."
- *Accuracy?* "On held-out sets written by someone else, it fully gets 10 of 25 and 9 of 30 held-out negotiations right.
  It is built to flag doubtful deals as *Not agreed* rather than guess, but it still gets some wrong (5 of 19 deals it
  called agreed were wrong on the blind set; docs/sunday/FINAL_TEST_REPORT.md R8), which is why the owner approves every sale."
- *Privacy?* "Consent comes first, Kaira never stores audio (the browser's recogniser does send it to the browser vendor), and each
  shop's data is isolated in the database."

## Voice orb in the live demo (round 10)

Point at the orb's status line as you go:
- *Ready. Not listening.*
- *Speak this line* → *Waiting for microphone permission…* → *Listening to the counter*, with the orb moving with your
  voice and "● Microphone on" shown.
- *Pause* → *Paused. Microphone off.*
- After *End conversation*: *Reviewing the conversation* → *Awaiting owner approval*.
- After confirming: *Approved. Sale recorded.* → *Sale applied. Stock and revenue updated.*

If you type instead of speaking, say so.
