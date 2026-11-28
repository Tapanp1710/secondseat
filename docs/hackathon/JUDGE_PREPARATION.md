# Judge preparation

Prepared 29 Nov 2026 for the R10 final (`r10-final-f5ec393`). Documentation only. Every figure below comes from
`docs/hackathon/TEST_RESULTS.md` (TR) or `docs/sunday/FINAL_TEST_REPORT.md` sections R8–R10 (FTR). Kaira is a working
local prototype, **not production-ready**, with synthetic data only. The official Round 2 statement and rubric have
**not** been read (ROUND2_ALIGNMENT.md).

---

## 1. Submission descriptions

**Tagline (one line)**
Kaira: your business speaks, Kaira understands, your books stay accurate. Kirana counter conversations become sales the owner approves.

**Short description (50 words)**
Kaira is voice-first bookkeeping for Indian kirana stores. The owner speaks or dictates the counter haggle in Telugu,
Hindi or English. Kaira works out what was actually agreed, proposes a sale with the exact words as evidence, and waits
for the owner's approval. Only then do stock and revenue update, exactly once.

**Description (150 words)**
At a kirana counter, every sale is spoken. Customers bargain, correct themselves and mix Telugu, Hindi and English, and
almost none of it gets written down. Kaira turns that conversation into business records. **Voice:** the owner taps
*Speak* (browser speech recognition) or dictates with Wispr Flow into an editable box and fixes misheard words.
**Understanding:** a deterministic multilingual negotiation engine tracks products, quantities, quotes, counteroffers,
corrections and who accepted what. "3 kaadu, 4 kilo" is a quantity correction, not a ₹3 price. **Evidence:** each
proposed sale shows the lines behind every number, and deals that were never agreed are marked *Not agreed*. **Human
approval:** nothing changes until the owner confirms the exact, versioned terms. **Verified records:** one Postgres
transaction updates stock and revenue exactly once, with an audit trail. A transcription tool stops at the text and a
voice chatbot guesses. Kaira proposes, the owner decides, and SQL computes the numbers.

---

## 2. Two-minute live presentation script

This follows DEMO_SCRIPT_2MIN.md. Setup: a fresh stack (`down -v`, then `up --build`), Chrome at http://localhost:3300
with the microphone allowed, signed in as the demo owner, starting on the Dashboard. Fallback: if speech fails, press
*Send lines* in the *Sample conversation (replay)* card **and say out loud that it is a written sample**.

| Time | On screen | Spoken |
|---|---|---|
| 0:00–0:20 | Landing page (4-step strip), then Dashboard with *Revenue today* and *Start at the counter* | "Ravi runs a neighbourhood kirana. His customers bargain in Telugu, Hindi and English, often in one sentence. He can't type every sale into accounting software while a queue waits, so his books are always wrong. Kaira turns the conversation itself into verified bookkeeping." |
| 0:20–0:55 | Counter: tick consent, *Start counter conversation*, language తెలుగు. Speak, check and Add four lines (customer / me / customer / me): *ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?* → *కిలో 40 రూపాయలు.* → *3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.* → *సరే, 38.* | "Ravi taps Speak and picks who's talking. The browser writes down the words, and he can fix anything before it goes in. Wispr Flow dictation types into the same box." |
| 0:55–1:20 | Point at *3 కాదు, 4 కిలోలు* and the Potatoes card (**4 kg, agreed ₹38**). *End conversation*. Proposed sale 4 kg × ₹38 = ₹152 with **Evidence** lines | "'3 kaadu, 4 kilo' means not three but four kilos. Kaira treats it as a quantity correction, not a price and not a second sale, and it shows the exact words behind every number. Anything the customer never agreed to can't be recorded unless Ravi enters the terms himself." |
| 1:20–1:40 | *Confirm*, then the exact-terms panel, then *Yes, record this sale*. Steps reach *Applied*. Green panel: *Potatoes in stock 55.5 kg → 51.5 kg*, *Revenue today ₹152* | "Nothing changes until Ravi approves. Then stock and revenue update once, in one transaction, with an audit trail. These numbers are read back from the database." |
| 1:40–2:00 | Ask: mic, తెలుగు, *ఆలుగడ్డ స్టాక్ ఎంత ఉంది?* (or the chip). Optionally type *set the aloo price to 30* to show the refusal. Then *Today's briefing* | "Now Ravi asks in Telugu how many potatoes are left, and the answer comes from his own records. Ask a price change and Kaira refuses: the books only change through an approved sale. Your business speaks. Kaira understands. Your books stay accurate." |

Notes for the presenter: the answer to the Telugu question is in **English** (disclosed limitation). The 55.5 → 51.5 kg
figures appear only on a fresh demo shop. The DEMO_SCRIPT narration mentions the refusal without a matching action, so
show it explicitly (see §5, C17).

---

## 3. Likely judge questions (short, truthful answers)

1. **How accurate is it?** On held-out negotiation sets written independently and scored once, the shipped engine fully
   passes **10/25 (0.40, 95% CI 0.23–0.59)** on the round-8 blind set (blind8) and **9/30** on the round-9 validation
   set (val22, base B = ffa5257). Source: FTR R8 table and R9 table. Ask routing on blind8 was **48/60 = 0.80**. Meeting
   decision recall was 13/39 = 0.33. Those targets were not met, which is why every sale needs the owner's approval.
2. **What does it get right reliably?** On blind8: **0 duplicate sales**, **0 untraced business figures**, **0 invented
   owners or deadlines**, and action precision 35/37 = 0.946 (FTR R8). It fails safe rather than recording wrongly.
3. **Per-language results?** Negotiation passes on blind8 by language: en 2/5, hi 3/4, hi-rom 1/4, mix 2/4, te 2/4,
   te-rom 0/4 (FTR R8). Romanised Telugu is the weakest. These are small samples.
4. **Is the demo haggle cherry-picked?** It is a fixed scenario. `test_sunday_r10_spoken_counter.py` (27 passed, TR)
   checks it in nine written forms (Telugu script and romanised, Hindi Devanagari and romanised, English, number words,
   no punctuation). That is a regression test, not an accuracy measure. The accuracy figures are in Q1.
5. **Why deterministic rules instead of an LLM?** Money and stock must be auditable and reproducible. The rules keep the
   exact words behind each field and abstain when unsure, and the numbers are SQL over integer paise and milli-units. An
   optional LLM can only reword facts that were already computed: any number not present in the facts gets the text
   discarded (`sunday/llm.py`). It is **off** in the demo.
6. **How does Wispr Flow fit in?** As OS-level dictation. It types into Kaira's editable counter box like a keyboard.
   There is **no Wispr Flow API integration** in the code, and dictation with Wispr Flow was **not tested** in this
   environment (TR "Languages and input methods").
7. **Which speech recognition do you use?** The browser's Web Speech API (te-IN / hi-IN / en-IN). Chrome and Edge send
   audio to their own provider, and Kaira receives only text. This was **not tested with a live microphone** here
   because headless browsers have none (TR). Server-side listening (Whisper tiny.en, English only, or Sarvam) is off in
   Docker.
8. **Which languages were actually tested?** Text input in Telugu script, romanised Telugu, Hindi Devanagari,
   romanised Hindi, English and code-mixed text, through backend tests, API probes and Playwright typing into the Speak
   box (TR). Spoken input was not tested. Replies are English only.
9. **Privacy and consent?** A conversation cannot exist without consent (database `check (consent)`, migration 0021).
   Raw audio is never stored. Server STT holds audio in memory only until it is transcribed (`apps/api/secondseat/live/`).
   The owner can redact transcripts. Kaira never speaks (no speech synthesis, enforced by `tests/neverSpeaks.test.ts`).
   Caveat: browser speech recognition sends audio to the browser vendor.
10. **How are shops isolated from each other?** Postgres row-level security on every `sd` table, keyed to a
    transaction-local business id (migration 0029). The API connects as a low-privilege role. Tests:
    `test_sunday_rls.py`, `test_sunday_isolation.py`.
11. **How is "exactly once" guaranteed?** Every action carries an idempotency key recorded on an append-only
    `decision_events` row (unique per business). The key is re-checked after a row lock. `expected_version` is required
    to confirm. The order insert and the stock movement happen in one transaction, and a check constraint ensures that
    `confirmed` ⇔ `applied_order_id is not null` (`decisions.py`, migration 0021). The e2e test replays a confirmation:
    it is refused and nothing changes (TR).
12. **What happens on ambiguity?** A deal whose price was never accepted becomes *Not agreed* / `needs_clarification`.
    Confirming it requires the owner to enter all four exact terms (`terms_required`). A price revised after agreement
    reopens the same decision as a new version, so earlier approvals are refused. An unknown speaker cannot establish
    acceptance. The owner can also edit, clarify, defer or reject.
13. **Can Ask Kaira change data?** Ask has no write path. Change requests are meant to be refused before any data is
    read. The demo phrasing ("set the aloo price to 30") is refused, but refusal detection is **not complete**: on
    blind8, 3 of 6 change requests were not refused (the database never changed), and on val22 the base refusal recall
    was 15/31 (FTR R8, R9).
14. **How fast is it?** On this laptop via Docker (10 rounds, not a benchmark): adding a counter line has a median of
    217 ms (p95 495 ms), ending a conversation 251 ms, and an Ask question 150–201 ms (TR).
15. **Does it scale?** Not shown. The stack is single-instance (in-process rate limiting), runs one demo shop, and its
    speaker matching is demo-grade. Each new line re-derives the whole negotiation. No load test was run.
16. **What does it cost to run?** The demo calls no paid APIs: `LIVE_STT_PROVIDER=none` and `SUNDAY_LLM_PROVIDER=none`.
    The video narration is a local offline Windows voice. The only external service is the browser's own speech
    recognition.
17. **What is not built?** No payments, POS, accounting or supplier integrations. No public live deployment (blocked on
    hosting authorisation). No Indian-language replies, no real users, and no production hardening (PROJECT_OVERVIEW,
    SUBMISSION_CHECKLIST).
18. **Is the video real?** Yes, it is a real screen recording of the Docker app on a fresh synthetic shop. The counter
    lines are **typed** into the Speak box, and the narration says so. The voice is synthetic (Microsoft Heera). Length
    2:11 (VIDEO_PACKAGE, v2).
19. **How well tested is it?** Backend: 4117 passed, 1 known failure (blind5 baseline), 50 skipped, 6 xfailed. Vitest
    176/176. Playwright 45 passed, 1 skipped. New e2e voice-ledger spec 2/2 on Docker (TR).
20. **What's next?** A hosted pilot with one real shop, Indian-language server STT (Sarvam), replies in Telugu and
    Hindi, and owner-approved supplier purchase orders from reorder suggestions (deck slide 7). All of these are
    planned, not built.

---

## 4. Claims register

Statuses: **S** = supported, **U** = unsupported, **Q** = needs a qualifier. Sources: PO = PROJECT_OVERVIEW.md,
DK = deck/kaira-deck.html (line), DS = DEMO_SCRIPT_2MIN.md, NA = video/narration_segments.txt (segment).

| # | Claim | Where | Evidence | Status / qualifier |
|---|---|---|---|---|
| 1 | Telugu / Hindi / English counter conversation becomes a proposed sale with evidence | PO 20–33, DK 43, NA 2–4 | TR e2e `r10-voice-ledger`, `test_sunday_r10_spoken_counter.py` 27 passed | S (for text input) |
| 2 | Browser speech recognition (Speak) works in Chrome / Edge | PO 22–23, 60; DK 70; DS 10 | TR: helpers unit-tested only; **no live microphone test** | Q: "implemented; not tested with a live microphone" |
| 3 | Wispr Flow / OS dictation works in the same box | PO 24–25, 61; DK 71; DS 10; NA 2 | TR: **not tested**; no API integration (VoiceLine.tsx) | Q: "should work as OS dictation (types into the box); not tested" |
| 4 | "3 kaadu, 4 kilo" = quantity correction, not price, not second sale | PO 14; DK 57; DS 11; NA 3 | TR (27 cases; e2e) | S for this scenario; accuracy limits in Q1 |
| 5 | "38 mein do" is a counteroffer; "okay" does not accept every offer | PO 15–16 | Negotiation rules; FTR R8 annotation policy | Q: rule exists; general accuracy is 9/30 to 10/25 |
| 6 | Not-agreed deals cannot be confirmed without exact terms | PO 31–33; DK 104; DS 11 | `decisions.py` `terms_required`; e2e (onions) | S |
| 7 | Confirmation bound to version and exact terms | PO 34–35; DK 87 | `decisions.py` `_check_open` / expected_* | S |
| 8 | Stock and revenue change once, one transaction, audit trail | PO 36–38; DK 88, 105; DS 12; NA 5 | `decisions.py`; check constraint in migration 0021; e2e replay refused | S |
| 9 | 55.5 → 51.5 kg, ₹152 read back from the database | DS 12; NA 5 | e2e; counter page reads products after confirm | S (fresh shop only) |
| 10 | Ask answers from the shop's own records, incl. Telugu / Hindi questions | PO 39–41; DS 13; NA 6 | TR e2e (Hindi), performance probes (Telugu) | S; Q: answers are in English |
| 11 | Change requests through Ask are refused, nothing changes | PO 41–42; DK 122; DS 13; NA 6 | e2e (demo phrasing); FTR R8: 3/6 not refused on blind8, DB unchanged | Q: "Ask never changes data; it refuses the demo phrasing, but refusal detection is incomplete" |
| 12 | No model writes to the books or computes a figure; numbers from SQL | PO 46–47; DK 81 | ARCHITECTURE; blind8 0 untraced figures | S |
| 13 | Evidence for every claim / every number has words behind it | PO 48; DS 11; NA 4 | Decision `evidence` field; screenshot 04 | S for proposed sales |
| 14 | Ambiguity becomes a question, never a guess | PO 49–50 | `needs_clarification` path; blind8 decision P 0.65 | Q: "designed to ask when unsure"; wrong outputs still occur (decision precision 13/20) |
| 15 | Versioned idempotent confirmations; RLS tenant isolation | PO 51; DK 121 | `decisions.py`; migration 0029; `test_sunday_rls.py` | S |
| 16 | Consent required before any conversation | PO 52; DK 117; NA 2 | `check (consent)` migration 0021; counter checkbox | S |
| 17 | Raw audio never stored | PO 52; DK 118 | `live/__init__.py`, `live/service.py` | S for Kaira; Q: browser vendor receives audio |
| 18 | Kaira never speaks (over a customer) | PO 52, 81–83; DK 72 | `tests/neverSpeaks.test.ts` | S |
| 19 | Unknown voices cannot accept a deal | DK 119 | TR (27-case file: "an unknown voice cannot accept") | S |
| 20 | Measured on sealed, independently written sets with pre-registered rules | PO 53–54; DK 137 | FTR R8 / R9 protocols | S |
| 21 | "About a third" fully passed (9/30, 10/25) | PO 74–75; DK 137; DS 19 | FTR R9 (val22 B 9/30), R8 (blind8 10/25) | Q: 30% and 40%; quote the exact fractions |
| 22 | "Hard haggles" | DK 137; DS 19 | Sets have quotas of corrections etc. (FTR R9) | Q: "independently written negotiation sets" |
| 23 | Prefers "not agreed / needs your decision" over a wrong sale | PO 75–76; DK 137 | blind8 0 duplicate sales; AGREED precision 14/19 | Q: preference, not a guarantee (5 of 19 AGREED were wrong) |
| 24 | Tested: Telugu / Hindi native, romanised, number words, no punctuation, English | DK 73 | TR 27 cases | Q: "tested as written text" |
| 25 | Today's briefing, reorder suggestions with visible calculation | PO 40, 67–68; DK 135 | e2e (briefing); `analytics.py` | S (briefing tested e2e; reorder not covered in TR) |
| 26 | Docker one-command demo | PO 69 | TR Docker table | S |
| 27 | Public live deployment not available | PO 70 | SUBMISSION_CHECKLIST | S |
| 28 | No customers, revenue or partnerships claimed; synthetic data | DK 142; PO 84 | Seed data | S |
| 29 | Roadmap: hosted pilot, Sarvam, Telugu / Hindi replies, purchase orders | DK 141 | none (plans) | S as plans; must be presented as not built |
| 30 | Optional LLM only rewords number-grounded facts; off in demo | DK 108; DS 17–18 | ARCHITECTURE, `llm.py`, compose `SUNDAY_LLM_PROVIDER=none` | S |
| 31 | "Every number on screen comes from the running app; nothing is mocked" | DS 5 | Real stack; sample replay is labelled | S |
| 32 | "His books are always wrong" / most sales never recorded | PO 10–11; DS 9; DK 49 | No user research in repo | U as fact: present it as the motivating problem, not a measured finding |
| 33 | "Each line is spoken ... In this recording the Telugu lines are typed" | NA 2 | VIDEO_PACKAGE | S (honest disclosure) |
| 34 | "Kaira turns the conversation into verified bookkeeping" | DS 9; NA 2 | Approval + SQL apply | S ("verified" = owner-approved and read back from the database) |

---

## 5. Documentation consistency review (not edited, proposed wording only)

| # | File:line | Problem | Proposed wording |
|---|---|---|---|
| C1 | VIDEO_PACKAGE.md:66–67 | "There is no public video URL yet. A narrated version with real speech must be recorded by a person" reads as if no narrated video exists, although line 14 says the MP4 exists | "There is no public video URL yet. The narrated MP4 exists (synthetic voice, typed lines); a human-narrated or live-speech version is optional and must be recorded by a person." |
| C2 | VIDEO_PACKAGE.md:58 (with mux_narrated.sh:9) | The copy step produces `media/kaira-narrated.mp4`, but the deliverable is `media/kaira-narrated-walkthrough.mp4` (VIDEO_PACKAGE:14, SUBMISSION_CHECKLIST:21) | `copy E:\kaira-video\kaira-narrated.mp4 ..\..\docs\hackathon\media\kaira-narrated-walkthrough.mp4` |
| C3 | VIDEO_PACKAGE.md:39–40 | "Files in `video/`:" lists `apps/sunday/e2e/record-narrated.mjs`, which is not in `video/`, and "(repository root)" is garbled | "Files in `video/`: … ; plus `apps/sunday/e2e/record-narrated.mjs` (relative to the repository root), which records the paced walkthrough …" |
| C4 | VIDEO_PACKAGE.md:15–18, 82–90 vs DEMO_SCRIPT_2MIN.md title | The narrated MP4 is 2:09, while the script and shot list are 0:00–2:00 | "about two minutes (exported narration: 2:09)". Trim if the official rules set a 2:00 limit (unknown) |
| C5 | README.md:23 | The file table lists only the silent WebM; the narrated MP4 is missing | Add a row: "`media/kaira-narrated-walkthrough.mp4` \| Narrated 2:09 walkthrough (synthetic local voice; counter lines typed)" |
| C6 | README.md:15 | "What the included recording is, and how to record the narrated public video" is stale | "The two included recordings (silent WebM, narrated MP4) and how to record a human-narrated version" |
| C7 | README.md:18 vs TEST_RESULTS.md:1 | "tested on 28 Nov 2026" vs "28–29 Nov 2026" | "What was tested on 28–29 Nov 2026 and the results" |
| C8 | DOCKER.md:22 vs README.md:8, `apps/sunday/app/page.tsx:29` | "*Open the demo shop*", but the actual button is "Sign in to the demo shop" | "*Sign in to the demo shop* → …" |
| C9 | PROJECT_OVERVIEW.md:60–61 vs TEST_RESULTS.md:73–74, SUBMISSION_CHECKLIST.md:27–28 | Speak and Wispr Flow are marked "Working", while the other files say not tested | "Implemented (Chrome / Edge); not tested with a live microphone here" and "Implemented as OS dictation into the box; Wispr Flow not tested here" |
| C10 | kaira-deck.html:137, DEMO_SCRIPT_2MIN.md:19 vs PROJECT_OVERVIEW.md:74–75 | "about a third of hard haggles" vs the exact 9/30 and 10/25 (30–40%) | "fully passes 10 of 25 (round-8 blind set) and 9 of 30 (round-9 validation set)" |
| C11 | kaira-deck.html:73 | "Tested: Telugu and Hindi …" does not say the input was text | "Tested as written text (the form a recogniser produces): …; live microphone not yet tested." |
| C12 | PROJECT_OVERVIEW.md:41–42, kaira-deck.html:122, DEMO_SCRIPT_2MIN.md:13, narration seg 6 vs FTR R8 (3/6 change requests not refused) | The unconditional "refused" contradicts the measured refusal recall | "Ask cannot change records; change requests like this are refused." Keep "Ask never changes data" as the guarantee |
| C13 | PROJECT_OVERVIEW.md:52 vs ARCHITECTURE.md:63 | "never speaks over a customer" (could be read as "speaks at other times") vs "never speaks" | "Kaira never speaks (no speech synthesis)" |
| C14 | DEMO_SCRIPT_2MIN.md:13 | The narration says "If he asks Kaira to change a price, it refuses", but the *Do* column has no refusal action (the video does show one, VIDEO_PACKAGE:28) | Add to *Do*: "type *set the aloo price to 30* → refused" |
| C15 | VIDEO_PACKAGE.md:67 vs SUBMISSION_CHECKLIST.md:45 | One says paste the video link "into SUBMISSION_CHECKLIST.md", the other "in the form" | "paste the link into the submission form (and record it in SUBMISSION_CHECKLIST.md)" |
| C16 | SUBMISSION_CHECKLIST.md:3, TEST_RESULTS.md:3 | Test results name only the starting commit `c8fd446`; the final tag is `r10-final-f5ec393`. It is unclear whether the tests ran on the final commit | State the commit each suite ran on, or add "no application code changed after rc1 (084a50d)" to TEST_RESULTS |
| C17 | PROJECT_OVERVIEW.md:53 vs 74 | "sealed test sets" vs "held-out" (val22 is a validation set, scored once) | "held-out, independently written sets, each scored once under pre-registered rules" |
| C18 | kaira-deck.html:43 | "becomes a verified sale" could imply automatic verification | "becomes an owner-approved sale" |

### Code observation (not a docs issue, no change made)

`apps/sunday/components/VoiceLine.tsx:55` sends `origin: 'typed'` for every line from the counter box, including lines
filled by *Speak*. The transcript therefore labels spoken lines as *Typed / dictated*. Severity is low and the behaviour
is honest, because the owner checks the text either way. If the coordinator wants a "spoken" badge, one option is
`origin: viaMic ? 'browser_speech' : 'typed'`, but only if the API accepts such an origin value; this is unverified.
