# Human narration script (2:11) and live-speech shot list

Two uses:

- **A. Voice-over** for the existing footage: the picture of `media/kaira-narrated-walkthrough.mp4` (v2, 2:11; the
  original working folder no longer exists, so this MP4 is the only master). Extract the picture without sound with
  `ffmpeg -i kaira-narrated-walkthrough.mp4 -an -c:v copy screen.mp4`. The cue times below are the v2 segment starts
  (`video/mux_narrated.sh`, `S=` list in milliseconds), so a person can read over the same picture.
  In this footage the counter lines and the Ask question are **typed** (a headless browser has no microphone); the
  script says so.
- **B. Shot list** for re-recording with **live speech** (a person speaking into the *Speak* button in Chrome or
  Edge). Use the wording in B only if the voice input really is live in that recording.

Pace: about 140 words a minute, relaxed. Each block fits inside its window with a breath to spare (word counts given).
Say numbers naturally ("thirty-eight rupees"); the subtitles (`media/kaira-narrated-walkthrough.srt`) show them as
digits.

## A. Voice-over for the existing footage

| Cue | Window | On screen (existing footage) | Say (truthful for typed footage) | Words |
|---|---|---|---|---|
| 1 | 0:01–0:18 | Landing page (4 steps), then sign-in and the dashboard: *Revenue today ₹0.00*, *Start at the counter* | "At a kirana counter, every sale is spoken. Customers bargain in Telugu, Hindi and English, often in one sentence. Nobody has time to write each sale down, so stock and revenue drift away from reality. This is Kaira, running locally on a synthetic demo shop." | 44 |
| 2 | 0:19–0:43 | Counter: consent, *Start counter conversation*, language తెలుగు, four lines entered with the *Typed / dictated* badge | "The owner records consent and starts a counter conversation. Each line can be spoken with the Speak button, or dictated with Wispr Flow, into this box, and the owner can fix a misheard word before adding it. In this recording the four Telugu lines are typed into that same box, which is why each one is marked Typed." | 57 |
| 3 | 0:44–1:02 | Transcript with four Telugu lines; *What Kaira understood*: Potatoes · 4 kg, offered ₹40, counter ₹38, AGREED | "The customer asks for three kilos of potatoes. The owner says forty rupees a kilo. The customer says: 'three kaadu, four kilos, give it for thirty-eight.' Kaira reads that as a quantity correction and a counteroffer. Not a three-rupee price, and not a second sale." | 45 |
| 4 | 1:03–1:18 | *Proposed sales: nothing changes until you confirm*. Record sale: 4 kg Potatoes at ₹38/kg = ₹152, Evidence block | "Kaira proposes one sale: four kilos at thirty-eight rupees, one hundred and fifty-two rupees in total, with the exact words behind every number. Nothing has been recorded yet." | 29 |
| 5 | 1:19–1:40 | Confirm, then *Business updated: sale recorded once (order 92)*, Potatoes in stock 55.5 kg → 51.5 kg, Revenue today ₹152 | "Only when the owner confirms these exact terms is the sale applied, once, in one database transaction. Potato stock goes from fifty-five and a half to fifty-one and a half kilos, and today's revenue shows one hundred and fifty-two rupees. Both figures are read back from the database, not calculated by a model." | 52 |
| 6 | 1:41–2:00 | Ask Kaira: Telugu question typed (*ఆలుగడ్డ స్టాక్ ఎంత ఉంది?*), answer in English: 51.5 kg in stock. Then "Set the aloo price to 30": refused, *Nothing was changed* | "The owner types a question in Telugu: how many potatoes are left? The answer, in English for now, comes from the shop's own records: fifty-one and a half kilos. Ask Kaira to change a price and it refuses. The books change only through an approved sale." | 47 |
| 7 | 2:01–2:10 | Landing page | "Kaira. Your business speaks. Kaira understands. Your books stay accurate." | 11 |

Do not say in version A: "I'm speaking to it", "live", "listening", "real customer", "real shop", "in production", or
any accuracy percentage. The language selector in the Ask shot (1:46) shows हिन्दी although the question is Telugu
text; it only sets the speech-recognition language, so do not draw attention to it, and do not claim the question was
spoken.

Recording tips: a quiet room, a headset or USB microphone 10–15 cm from the mouth, record one cue at a time and place
each take at its cue start (Clipchamp, DaVinci Resolve, Audacity + ffmpeg). Export at about −16 LUFS integrated with a
true peak below −1 dBTP.

## B. Shot list for a live-speech re-recording (about 2 minutes)

Setup: `docker compose -f docker-compose.kaira.yml down -v` then `up --build` (fresh demo shop: potatoes 55.5 kg,
revenue today ₹0). Chrome or Edge at http://localhost:3300, microphone allowed for localhost, browser zoom 110 %,
screen recorder capturing screen **and** microphone (OBS, or Win + Alt + R). A second person can play the customer.
Rehearse once; then `down -v` / `up` again so the numbers start fresh.

| # | Time | Shot | Action | Say (voice-over; counter lines are spoken into *Speak*) |
|---|---|---|---|---|
| 1 | 0:00–0:10 | Landing page | Slow scroll over the 4 steps | "At a kirana counter every sale is spoken, in Telugu, Hindi and English, and almost none is written down." |
| 2 | 0:10–0:20 | Sign in → Dashboard | Show *Revenue today ₹0*, click *Start at the counter* | "Kaira turns the counter conversation into verified bookkeeping. This is a synthetic demo shop on my laptop." |
| 3 | 0:20–0:55 | Counter | Tick consent → *Start counter conversation* → language తెలుగు. For each line: pick the speaker, press **Speak**, say the line, check the words in the box, fix any misheard word **on camera**, press **Add**. Lines: Customer *ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?* · Me *కిలో 40 రూపాయలు.* · Customer *3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.* · Me *సరే, 38.* | Between lines: "I tap Speak and say it. The browser turns it into text, and I can correct it before it counts." Before *Add*, the box badge should read *Heard by browser speech*. After *Add* the transcript still marks the line *Typed* (known defect D8: spoken lines are stored as typed), so do not point at that badge |
| 4 | 0:55–1:10 | Transcript + *What Kaira understood* | Point at *3 కాదు, 4 కిలోలు* and the Potatoes card: 4 kg, agreed ₹38 | "'Three kaadu, four kilos' is a correction. Kaira gets four kilos at thirty-eight, not a three-rupee price, not a second sale." |
| 5 | 1:10–1:20 | Proposed sale | *End conversation* (if not already proposed). Show 4 kg × ₹38 = ₹152 and the Evidence lines | "It proposes one sale, with the words behind every number. Nothing has changed yet." |
| 6 | 1:20–1:40 | Confirm → *Business updated* | **Confirm** → **Yes, record this sale**. Hold on 55.5 kg → 51.5 kg and ₹152 for 3 s | "I approve the exact terms. The sale is applied once: stock 55.5 to 51.5 kilos, revenue ₹152, read back from the database." |
| 7 | 1:40–1:55 | Ask | Set the language selector to **తెలుగు**, press the mic, ask *ఆలుగడ్డ స్టాక్ ఎంత ఉంది?* aloud; then type *Set the aloo price to 30* | "I ask in Telugu how many potatoes are left; the answer comes from my records, in English for now. If I ask it to change a price, it refuses." |
| 8 | 1:55–2:05 | Landing page | Hold | "Your business speaks. Kaira understands. Your books stay accurate." |

If speech recognition fails during the take (noise, network), do not cut around it: say "the recogniser missed that,
I'll correct it", fix the words in the box, and continue. If it fails completely, use *Send lines* in the *Sample
conversation (replay)* card and say clearly that it is a written sample (note: the replay adds an onion negotiation
that is never agreed, so the numbers differ from the table above).

Never claim Wispr Flow is integrated: it only dictates into the box like a keyboard, and it was not tested in this
repository. Only mention Wispr Flow in the video if it was actually used in that take.
The *Speak* button is supported by design but has not yet been tested with a live microphone in this build
(VOICE_TEST_REPORT.md), so treat the rehearsal take as that first test.
