# Judge preparation

Refreshed 29 Nov 2026 (final red-team round). Current release: **`r10-hardened-final`** (branch `r10-final-hardening`,
built on `r10-submission-6287416` plus the public-demo security hardening, confirmed and verified; see §6).
**Release status: NOT READY — OWNER ACTIONS REMAIN** (overnight/OVERNIGHT_FINAL_REPORT.md).
Documentation only: no code, test or other document was changed by this review.

Kaira is a working **local prototype** (Docker), **not production-ready**, with **synthetic data only**. The official
Round 2 statement and rubric have **not** been read (ROUND2_ALIGNMENT.md). Figures come from
`docs/hackathon/TEST_RESULTS.md` (TR), `docs/hackathon/FINAL_VERIFICATION_REPORT.md` (FVR),
`docs/hackathon/overnight/TEST_ENV_NOTES.md` (TEN) or `docs/sunday/FINAL_TEST_REPORT.md` sections R8–R9 (FTR). Code
paths are relative to the repository root.

---

## 1. Submission descriptions

**Tagline (one line)**
Kaira: your business speaks, Kaira understands, your books stay accurate. Kirana counter conversations become sales the
owner approves.

**Short description (≈50 words)**
Kaira is voice-first bookkeeping for Indian kirana stores. The owner speaks, dictates or types each line of the counter
haggle in Telugu, Hindi or English. Kaira works out what was actually agreed, proposes a sale with the exact words as
evidence, and waits for the owner's approval. Only then do stock and revenue update, exactly once.

**Long description (≈150 words)**
At a kirana counter every sale is spoken. Customers bargain, correct themselves and mix Telugu, Hindi and English, and
almost none of it gets written down. Kaira turns that conversation into business records. **Voice:** the owner taps
*Speak* (the browser's speech recognition) or uses any OS dictation tool, such as Wispr Flow, to fill an editable box,
and fixes misheard words before adding the line. **Understanding:** a deterministic multilingual negotiation engine
tracks products, quantities, quotes, counteroffers, corrections and who accepted what. "3 kaadu, 4 kilo" is a quantity
correction, not a ₹3 price. **Evidence:** each proposed sale shows the lines behind every number; deals never agreed are
marked *Not agreed*. **Human approval:** nothing changes until the owner confirms the exact, versioned terms.
**Verified records:** one Postgres transaction updates stock and revenue exactly once, with an audit trail. The engine
fully solves 10 of 25 held-out haggles, which is exactly why the owner approves every sale.

---

## 2. Two-minute live presentation

Setup: fresh stack (`docker compose -f docker-compose.kaira.yml down -v`, then `up --build`), Chrome at
http://localhost:3300, microphone allowed, signed in as the demo owner (*Fill the demo shop owner account*), on the
Dashboard. Both language selectors default to हिन्दी: switch them to తెలుగు on camera. Fallback: if speech fails, type
the line, or start a new conversation and press *Send lines* in *Sample conversation (replay)* **and say it is a
written sample** (it adds an onion deal that is never agreed, so the figures differ).

| Time | On screen | Spoken |
|---|---|---|
| 0:00–0:20 | Landing page (4 steps), then Dashboard: *Revenue today ₹0*, *Start at the counter* | "Ravi runs a neighbourhood kirana. His customers bargain in Telugu, Hindi and English, often in one sentence. He can't type every sale into accounting software while a queue waits, so his books drift. Kaira turns the conversation itself into owner-approved bookkeeping." |
| 0:20–0:55 | Counter: tick consent, *Start counter conversation*, language తెలుగు. For each line: Speak, check the words, Add (the speaker toggle alternates; correct it if needed): *ఆలుగడ్డలు 3 కిలోలు ఇవ్వండి, ఎంత?* → *కిలో 40 రూపాయలు.* → *3 కాదు, 4 కిలోలు. 38 కి ఇవ్వండి.* → *సరే, 38.* | "Ravi taps Speak and picks who is talking. The browser writes the words down and he can fix anything before it counts. Any dictation tool, such as Wispr Flow, can type into the same box; Kaira only ever receives text." |
| 0:55–1:20 | Point at *3 కాదు, 4 కిలోలు* and the Potatoes card (4 kg, agreed ₹38). *End conversation*. Proposed sale 4 kg × ₹38 = ₹152 with **Evidence** | "'3 kaadu, 4 kilo' means not three, four kilos. Kaira treats it as a quantity correction, not a price and not a second sale, and shows the exact words behind every number. A deal the customer never agreed to can only be recorded if Ravi enters the exact terms himself." |
| 1:20–1:40 | *Confirm* → exact-terms panel → *Yes, record this sale*. Steps reach *Applied*. *Potatoes in stock 55.5 kg → 51.5 kg*, *Revenue today ₹152* | "Nothing changes until Ravi approves. Then stock and revenue update once, in one database transaction, with an audit trail. These numbers are read back from the database." |
| 1:40–2:00 | Ask: language తెలుగు, mic, say *ఆలుగడ్డ స్టాక్ ఎంత ఉంది?* (there is **no chip** for this question: type it if speech fails, or press the chip *aloo ka stock kitna hai?*). Type *Set the aloo price to 30* → refused, *Nothing was changed*. Then *Today's briefing* | "Ravi asks in Telugu how many potatoes are left. The answer, in English for now, comes from his own records. Ask Kaira only reads the books: asked to change a price, it refuses. Your business speaks. Kaira understands. Your books stay accurate." |

Presenter cautions: never say "Wispr Flow integration", "tested with a microphone", "production" or a percentage
without its fraction. 55.5 → 51.5 kg only holds on a fresh shop.

---

## 3. Judge questions: short, truthful answers with sources

**Q1. What problem does Kaira solve?**
Kirana sales happen as spoken haggles that never reach the books, so stock and revenue drift and "what should I
reorder?" is answered from memory. Kaira turns the counter conversation into owner-approved sales, stock movements and
answers. This is the motivating problem, not a measured finding: there is no user research in the repository.
*Backed by:* `docs/hackathon/PROJECT_OVERVIEW.md` (The problem); `apps/api/secondseat/sunday/decisions.py` (module
docstring: the only path from a conversation to a stock or revenue change).

**Q2. Why voice?**
The deal is already being spoken at the counter, by people who switch languages mid-sentence; typing into English
software while a queue waits is the bottleneck. Voice is only the input: the hard part is reading corrections,
counteroffers and acceptance correctly, which is where Kaira's engine works.
*Backed by:* `apps/sunday/components/VoiceLine.tsx` (Speak and editable box); `apps/api/secondseat/sunday/negotiation.py`
(module docstring).

**Q3. How are Telugu and Hindi handled?**
Two layers. (1) Speech: the browser's Web Speech API with `te-IN`, `hi-IN` or `en-IN`, chosen by the owner; the browser
vendor's service does the recognition. (2) Understanding: deterministic. Devanagari and Telugu script are tokenised and
known native words (numbers incl. number words, units, rupees, accept / reject / stock words) are mapped to a romanised
lexicon; native digits become ASCII; local-script product names come from catalogue aliases. It is a **curated
vocabulary, not general translation**: unknown words and products create nothing. Replies are in **English**.
Tested only as **written text** in nine forms of the demo haggle (Telugu script / romanised, Hindi Devanagari /
romanised, English, number words, no punctuation), 27 tests passed; never with a live microphone.
*Backed by:* `apps/sunday/lib/speech.ts` (`SPEECH_LANGS`); `apps/api/secondseat/sunday/negotiation.py` (docstring,
"Multilingual"); `apps/api/secondseat/sunday/lang.py` (docstring, Ask normalisation);
`apps/api/tests/test_sunday_r10_spoken_counter.py` (`FORMS`); TR "Languages and input methods actually tested".

**Q4. How is a corrected quantity interpreted?**
A number followed by a negation ("3 kaadu", "3 नहीं", "3 కాదు", "do nahi teen") gets the role `qty_rejected`, and the next
quantity corrects the **same** transaction in place: never a ₹3 price, never a second sale. Every number gets a role
with its source text as evidence. In the demo the result is one agreed sale of 4 kg at ₹38/kg = ₹152.
*Backed by:* `apps/api/secondseat/sunday/negotiation.py` (docstring "Round 8"; `_QTY_NEG_AFTER`, `qty_corr`);
`apps/api/tests/test_sunday_r10_spoken_counter.py::test_quantity_correction_and_counteroffer_give_one_agreed_sale`.

**Q5. How does it know an offer was accepted?**
Acceptance means the **other** party accepts the last standing (not rejected) offer. A price restated by the accepting
party counts only if it equals an offer on the table; otherwise it is a counteroffer. A generic "ok / theek hai / sare"
accepts only the offers the other party's latest turn addressed. A line with no identified speaker can never establish
acceptance, and a price revised after agreement needs the customer's explicit acceptance. Important limitation: in the
browser path **the owner tags each line** as Customer or Me (the toggle alternates automatically); Kaira does not
identify voices there, so a wrongly tagged line changes who accepted.
*Backed by:* `negotiation.py` (docstring "Negotiation rules", "Round 6"); `apps/sunday/components/VoiceLine.tsx`
(`setRole`, alternation after Add); `test_sunday_r10_spoken_counter.py::test_without_the_shopkeepers_acceptance_nothing_is_agreed`
and `::test_an_unknown_voice_cannot_accept`.

**Q6. How are duplicates prevented?**
At four levels. (1) Lines: each utterance carries a client idempotency key (`on conflict (conversation_id,
idempotency_key) do nothing`); the counter box sends one request at a time with one key per text. (2) Understanding:
the engine re-derives the whole conversation on every line with stable transaction keys, and a restated or corrected
deal updates the same transaction. (3) Approval: every action has an idempotency key on an append-only
`decision_events` row; a replayed key returns the original outcome, a second confirm is refused (409
`already_applied`); the key is re-checked after the row lock. (4) Database: the order carries `idempotency_key =
decision:<id>`, and a confirmed decision must have exactly one applied order (check constraint). The e2e test replays a
confirmation: refused, stock and revenue unchanged. **Honest gap:** at the understanding level the shipped engine
produced **0** duplicate transactions on blind8 but **2** on the round-9 validation set (val22). A duplicate
*proposal* is caught only by the owner; one decision is never applied twice.
*Backed by:* `apps/api/secondseat/sunday/conversations.py` (`add_utterance`); `apps/sunday/components/VoiceLine.tsx`
(`sending`, `pendingKey`); `apps/api/secondseat/sunday/decisions.py` (`confirm`, `_replay`, `_lock`);
`database/migrations/0021_sunday.sql`; `apps/sunday/e2e/r10-voice-ledger.spec.ts`; FTR R9 ("duplicates 2 -> 2";
"K0 vs B … duplicates 2 vs 2") and the R8 blind8 table.

**Q7. Why is owner confirmation required?**
Because the engine is not accurate enough to write to the books alone: 10/25 held-out haggles fully correct on blind8
and 9/30 on val22, with 5 of 19 "agreed" deals wrong on blind8. Confirmation is bound to the decision's version and, for
deals the customer never accepted, to all four exact terms (product, quantity, unit price, total). A stale decision
(older than 48 h, list price changed, product inactive, not enough stock) is refused.
*Backed by:* `apps/api/secondseat/sunday/decisions.py` (docstring; `confirm`, `_check_open`, `_stale_reason`,
`terms_required`); FTR R8 blind8 table and R9 table.

**Q8. How is stock updated?**
Only through `decisions.confirm`. In one transaction, with the negotiation, decision and product rows locked: insert the
order and order line, decrement stock with a conditional update (`stock_milli >= qty`, else 409
`insufficient_stock`), insert an inventory movement (`counter_sale`, `ref order:<id>`), mark the decision confirmed
with its applied order, mark the negotiation COMPLETED, append the audit event; commit, or roll everything back.
Quantities are integer milli-units. Revenue is not a stored counter: it is the SQL sum of completed orders. A revision
heard after a sale is recorded never touches stock or the order again; it becomes a clarification item.
*Backed by:* `apps/api/secondseat/sunday/decisions.py` (`confirm`); `apps/api/secondseat/sunday/core.py` (`_sell`);
`apps/api/secondseat/sunday/conversations.py` (`_reanalyse`); `decisions.py` (`record_revision_after_completion`).

**Q9. How are figures verified?**
Every figure is computed by SQL over integer paise and milli-units and shown with evidence (order ids, products). The
*Business updated* panel re-reads stock and today's revenue from the database after confirmation. The e2e test checks
the API directly: stock −4000 milli-units, revenue +15200 paise, replay refused, reload persists, Ask reports the new
stock. On blind8: 0 untraced business figures, 0 foreign evidence. "Verified" means owner-approved and read back from
the database, not independently audited.
*Backed by:* `apps/api/secondseat/sunday/analytics.py`; `apps/sunday/e2e/r10-voice-ledger.spec.ts`; TR; FTR R8 table.

**Q10. What is AI and what is deterministic?**
AI: only speech-to-text, done by the browser vendor's recogniser (or the user's own OS dictation tool), outside Kaira.
Kaira's understanding, proposals, approval checks, stock and revenue are deterministic Python rules and SQL. An optional
LLM layer may only reword facts that were already computed; any reply containing a number absent from the facts is
discarded. It is **off** in Docker (`SUNDAY_LLM_PROVIDER=none`, `LLM_PROVIDER=none`), as are server STT
(`LIVE_STT_PROVIDER=none`) and the optional Ask classifier (model artifact absent: rules only).
*Backed by:* `docs/hackathon/ARCHITECTURE.md` ("Who does what"); `apps/api/secondseat/sunday/llm.py` (docstring,
`grounded`, `grounded_display`); `docker-compose.kaira.yml` (api environment); DOCKER_QA.md finding 8.

**Q11. How is business data protected?**
Sessions: HttpOnly SameSite=Lax cookie, HS256 pinned, server-side revocation, cross-site unsafe requests refused.
Isolation: every `/b/{biz}` route checks membership (404 otherwise), and Postgres row-level security keys every `sd`
table to a transaction-local business id; the API connects as a low-privilege role; composite foreign keys stop
cross-shop references. Privacy: a conversation cannot exist without consent (`check (consent)`); Kaira never stores raw
audio (the optional server STT keeps audio in memory until transcribed, and is off in Docker); the optional voice
enrolment card stores **derived voice features** (a speaker profile), never audio; owners can redact transcripts; the
Kaira web app has no speech synthesis. Caveats: the browser's speech recognition sends audio to the browser vendor; the
local demo runs `APP_ENV=development` with `COOKIE_SECURE=false`; the local demo's owner password is public, which is acceptable only because the local demo listens on
127.0.0.1. Public mode (`KAIRA_PUBLIC_DEMO=1`) has no shared login: each visitor gets an isolated synthetic shop and
their own login (SECURITY_RELEASE_AUDIT.md §6).
*Backed by:* `apps/api/secondseat/auth.py`, `main.py`; `apps/api/secondseat/sunday/core.py` (`member`);
`database/migrations/0029_sunday_business_rls.sql`, `0030_sunday_composite_fks.sql`, `0021_sunday.sql`
(`check (consent)`, `sd.speaker_profiles`); `apps/api/secondseat/live/__init__.py`; `apps/api/secondseat/sunday/speaker.py`;
`apps/sunday/tests/neverSpeaks.test.ts`; `apps/api/tests/test_sunday_rls.py`, `test_sunday_isolation.py`;
SECURITY_RELEASE_AUDIT.md §2–§3.

**Q12. Does it integrate directly with Wispr Flow?**
**No.** There is no Wispr Flow API, SDK, key or code path; the word appears only in three user-facing hint strings.
Wispr Flow, like any OS dictation tool, types text into whichever box has focus, and Kaira cannot tell dictated text
from typed text. Wispr Flow dictation into Kaira was **not tested**; only `keyboard.insertText` was simulated.
*Backed by:* `apps/sunday/components/VoiceLine.tsx` (placeholder and unsupported-browser note),
`apps/sunday/components/MicButton.tsx`; VOICE_TEST_REPORT.md §1 ("Wispr Flow integration check"); TR "Wispr Flow
dictation: Not tested here".

**Q13. What are the actual accuracy limitations?**
Held-out, independently written sets, each scored once under pre-registered rules (FTR):
- Negotiations fully correct: **10/25 = 0.40** (95% CI 0.23–0.59) on blind8; **9/30** on val22 (shipped base). Per
  language on blind8: en 2/5, hi 3/4, hi-rom 1/4, mix 2/4, te 2/4, **te-rom 0/4** (tiny samples).
- "Agreed" precision: 14/19 on blind8 (5 wrong agreements), 0.800 on val22. Duplicate transactions: 0 on blind8, **2 on
  val22**.
- Ask routing: 48/60 = 0.80 on blind8, 59/90 on val22. Change-request refusal: 3 of 6 not refused on blind8; refusal
  recall 15/31 on val22. The database never changed in either.
- Meetings (WovenWhale, not in this demo): decision recall 13/39 = 0.33.
- Never measured: live-microphone recognition quality in Telugu or Hindi, Wispr Flow output, real shops.
*Backed by:* `docs/sunday/FINAL_TEST_REPORT.md` R8 ("blind8" table and per-language line) and R9 (candidates table,
"Round-8 Kirana reassessment").

**Q14. What happens when transcription fails?**
Nothing reaches the books. The recogniser's text lands in an editable box and is only added when the owner presses Add,
so a misheard word is corrected first. Errors are shown in plain words: permission refused, no speech heard, speech
service unreachable (it needs the internet), no microphone; the box stays usable for typing or OS dictation. A browser
without speech recognition disables Speak and says so. Server listening in Docker answers 503 "not available". If a
misheard line is added anyway, implausible prices or quantities are dropped with a stated uncertainty, a unit price far
from the list price is flagged and its confidence lowered, and the owner still approves the exact terms. Known gaps:
Chrome ending a session by itself drops pending interim words (D5); spoken lines are stored with origin `typed` (D8).
*Backed by:* `apps/sunday/components/VoiceLine.tsx`; `apps/sunday/lib/speech.ts` (`speechErrorText`);
`apps/sunday/components/MicButton.tsx`; `apps/api/secondseat/sunday/conversations.py` (`_plausible`, `_propose`);
VOICE_TEST_REPORT.md §2 (D5, D8 open).

**Q15. What is the strongest differentiator?**
A transcription tool stops at text and a chatbot guesses. Kaira treats the haggle as a negotiation with state
(corrections, counteroffers, who accepted what), ties each field to the words that were said, refuses to touch the
books until the owner approves exact, versioned terms, and applies them exactly once in SQL. "AI proposes, the owner
decides, the database computes" is enforced in code, not in a prompt.
*Backed by:* `negotiation.py`; `decisions.py`; `apps/sunday/e2e/r10-voice-ledger.spec.ts`; deck slide 4.

### Other likely questions

- **Is the demo haggle cherry-picked?** It is a fixed scenario with a regression test in nine written forms; the
  accuracy figures are in Q13.
- **How fast is it?** Docker on this laptop, 10 rounds, not a benchmark: add a line median 217 ms (p95 495), end
  conversation 251 ms, Ask 150–201 ms (TR).
- **Does it scale?** Not shown: single instance, in-process rate limiting, the whole negotiation re-derived on every
  line, no load test (TR; SECURITY §5).
- **What does it cost?** No paid API in the demo (STT and LLM off in compose). The video voice is the offline Windows
  voice.
- **How well tested?** Final code: Playwright **44 passed, 2 skipped, 0 failed** (all 46 tests ran, on a separate Docker
  test stack; the skips need a demo WAV and a real server speech model); backend **4139 passed, 1 known failure**
  (blind5) on a fresh database; security suites 115 passed; Vitest 177/177; e2e voice-ledger 2/2 on the rebuilt Docker
  demo (FVR).
- **Is the video real?** Real screen recording of the Docker app on a fresh synthetic shop; counter lines and the Ask
  question are **typed**, and the narration says so; synthetic offline voice; 2:11 (VIDEO_PACKAGE).
- **What is not built?** Payments, POS, accounting or supplier integrations; sending purchase orders (drafts exist and
  are never sent); public deployment; Indian-language replies; real users; production hardening.
- **What's next?** Hosted pilot with one shop, server-side Indian-language STT (Sarvam), Telugu / Hindi replies, sending
  owner-approved purchase orders. Plans only (deck slide 7).

---

## 4. Claims register (refreshed)

S = supported, Q = needs the stated qualifier, U = unsupported as stated.

| # | Claim | Where | Evidence | Status |
|---|---|---|---|---|
| 1 | Telugu / Hindi / English haggle → proposed sale with evidence | PROJECT_OVERVIEW, deck 3–4, DEMO_SCRIPT | `test_sunday_r10_spoken_counter.py` (27); e2e (romanised sample replay) | S for text input |
| 2 | Speak works in Chrome / Edge | PROJECT_OVERVIEW, deck 3 | simulated recogniser only (VOICE_TEST_REPORT) | Q: "not tested with a live microphone" |
| 3 | Wispr Flow dictates into the same box | PROJECT_OVERVIEW:24, deck:71, DEMO_SCRIPT:10, VIDEO_PACKAGE:92, narration seg 2 | not tested; no integration | Q: "can type into the box like any OS dictation; not tested" |
| 4 | "3 kaadu, 4 kilo" = quantity correction | everywhere | tests above | S for this scenario |
| 5 | Not-agreed deals need exact terms | PROJECT_OVERVIEW, deck 5 | `decisions.confirm` (`terms_required`); e2e onions | S |
| 6 | Stock and revenue change once, one transaction | everywhere | `decisions.confirm`, `core._sell`, e2e replay | S |
| 7 | 55.5 → 51.5 kg, ₹152 | DEMO_SCRIPT, narration | e2e delta; video frames | S (fresh shop only) |
| 8 | Ask answers Telugu / Hindi questions from records | PROJECT_OVERVIEW, DEMO_SCRIPT | e2e (romanised Hindi); TR probes (Telugu) | S; Q: answers in English |
| 9 | Ask only reads / cannot change records | deck 6, narration seg 6 | no write path; DB never changed in evals | S |
| 10 | Change requests are refused | DEMO_SCRIPT, narration | e2e demo phrasing; 3/6 missed on blind8 | Q: "the demo phrasing is refused; detection is incomplete" |
| 11 | "When unsure it asks rather than guesses" / "never a guess" | deck:137, DEMO_SCRIPT:20, PROJECT_OVERVIEW:51 | 5/19 wrong agreements (blind8); 2 duplicates (val22); `_propose` proposes the last offer or list price, labelled | U as absolute (RT-02 to RT-04) |
| 12 | Raw audio never stored | PROJECT_OVERVIEW, deck 6, ARCHITECTURE | `live/__init__.py`; `sd.speaker_profiles` stores derived features | S; Q: browser vendor receives audio; enrolment keeps derived features |
| 13 | Unknown voices cannot accept | deck:119, ARCHITECTURE:64 | engine rule; test | S in the engine; Q: in the browser path the owner tags speakers |
| 14 | Kaira never speaks | everywhere | `neverSpeaks.test.ts` | S for `apps/sunday`; the separate SecondSeat app (`apps/web`) does use speech synthesis |
| 15 | No Wispr Flow API integration | deck:71, PROJECT_OVERVIEW:80 | code grep (VOICE_TEST_REPORT §1) | S |
| 16 | Purchase orders are "next" | deck:141 | drafts already exist (`sunday/actions.py`, operations page) | Q: "sending" is next; drafts exist |
| 17 | "About a third" of haggles | PROJECT_OVERVIEW:75 | 10/25 = 40 %, 9/30 = 30 % | Q: quote the fractions |
| 18 | Consent before any conversation | deck 6 | `check (consent)` | S |
| 19 | Tenant isolation (RLS) | deck 5–6 | migration 0029; tests; SECURITY §2.2 | S |
| 20 | Full Playwright suite passes apart from environment failures | FVR:55 | FVR (final round): all 46 ran on a separate Docker test stack | S: 44 passed / 2 skipped / 0 failed |
| 21 | Public live deployment | — | none | Not available (DEPLOYMENT_READINESS: PUBLIC_DEMO_NOT_READY) |
| 22 | No customers, revenue or partnerships | deck 7 | synthetic seed | S |

---

## 5. Status of the earlier consistency list (C1–C18)

FINAL_VERIFICATION_REPORT.md records C1–C18 as applied in `r10-submission-6287416`; spot checks agree (VIDEO_PACKAGE
copy step, README rows, DOCKER button label, deck qualifiers). Items only partly applied, or made stale by the new
release, are re-raised in §7. The working-tree rewrites of DEPLOYMENT_READINESS.md and VOICE_TEST_REPORT.md (hardening
round, uncommitted) already resolve the stale `f5ec393` references, the `api.sh` `$PORT` note, the
`--forwarded-allow-ips='*'` advice, the shared-owner-login hosting plan and the E:\kaira-qa voice evidence path, so those
are not listed below.

---

## 6. Security hardening (confirmed by the coordinator, release `r10-hardened-final`)

Confirmed, committed and verified (SECURITY_RELEASE_AUDIT.md §6; FINAL_VERIFICATION_REPORT.md). It is fine to say:
"For a public demo, each visitor gets an isolated synthetic shop and their own login, so there is no shared owner
password. Sign-in throttling knows about proxies (`TRUSTED_PROXY_HOPS`), so one visitor cannot lock out the others.
The API checks the Host header (`ALLOWED_HOSTS`), and in production it refuses to start with insecure cookies or
non-https origins." Still true, and say it if asked:
- No public deployment exists yet (PUBLIC_DEMO_NOT_READY).
- The local Docker demo keeps one shared synthetic login on 127.0.0.1.
- One hosting-dependent risk remains open (R2: on a publicly reachable API, direct calls can choose their sign-in bucket).

---

## 7. Red-team findings (29 Nov, final round)

Severity: **H** = would mislead a judge or break the live demo; **M** = unsupported, outdated or missing claim a judge
could catch; **L** = polish or stale record. Line numbers refer to the current working tree; every file listed here is
unchanged from `r10-submission-6287416`. Nothing was edited; the coordinator applies the replacements.

| ID | Sev | File:line | Claim as written | Problem | Exact suggested replacement text | Status |
|---|---|---|---|---|---|---|
| RT-01 | H | docs/hackathon/DEMO_SCRIPT_2MIN.md:13 | "ask *"ఆలుగడ్డ స్టాక్ ఎంత ఉంది?"* (or press the suggested chip)" | No such chip exists. The Kirana chips are *aloo ka stock kitna hai?* and *ఏ సరుకులు తక్కువగా ఉన్నాయి?* (`apps/sunday/lib/sunday.ts:113-118`). A presenter relying on it fails live | "ask *"ఆలుగడ్డ స్టాక్ ఎంత ఉంది?"* (there is no chip for this question: if speech fails, type it, or press the chip *aloo ka stock kitna hai?*)" | Applied |
| RT-02 | H | docs/hackathon/deck/kaira-deck.html:137 | "When unsure it asks rather than guesses, so the owner approves every sale." | Over-claim on the judged artefact: 5 of 19 "agreed" deals were wrong on blind8, and val22 had 2 duplicate transactions (FTR R8, R9) | "It is built to mark doubtful deals *Not agreed* instead of guessing, but it still makes mistakes (5 of 19 'agreed' deals wrong on the blind set), so the owner approves every sale." | Applied (shortened to fit slide 7: "Built to mark doubtful deals *Not agreed*, it still errs (5 of 19 'agreed' deals wrong)"); slide 7 also now says Speak and OS dictation are not yet tested live; PDF re-rendered (7 pages) |
| RT-03 | M | docs/hackathon/DEMO_SCRIPT_2MIN.md:19-20 | "it fully gets 10 of 25 and 9 of 30 hard negotiations right. When it's unsure it asks rather than guesses" | Same as RT-02 | "it fully gets 10 of 25 and 9 of 30 held-out negotiations right. It is built to flag doubtful deals rather than guess, but it still gets some wrong, which is why the owner approves every sale." | Applied, with the blind-set figure and FINAL_TEST_REPORT.md R8 cited |
| RT-04 | M | docs/hackathon/PROJECT_OVERVIEW.md:51 | "ambiguity becomes a question for the owner, never a guess." | With no agreed price `_propose` proposes the last offer or the list price (labelled), and wrong agreements occur (RT-02) | "ambiguity is flagged for the owner (*Not agreed*, *needs clarification*) instead of being recorded; the engine can still be wrong, so nothing is recorded without approval." | Applied, with the 5 of 19 figure and FINAL_TEST_REPORT.md R8 cited |
| RT-05 | M | docs/hackathon/HUMAN_NARRATION_SCRIPT.md:48 | "The badge should now read spoken, not *Typed*" | Lines are stored with origin `typed` whatever the input (`VoiceLine.tsx:64`; VOICE D8, open). Only the box shows *Heard by browser speech* before Add | "Before *Add*, the box badge should read *Heard by browser speech*. After *Add* the transcript still marks the line *Typed* (known: spoken lines are stored as typed), so do not point at that badge." | Applied (names defect D8) |
| RT-06 | M | docs/hackathon/DEMO_SCRIPT_2MIN.md:10 (Say column) | "Wispr Flow dictation works in the same box." | Never tested (TR; VOICE_TEST_REPORT) and spoken to judges as fact | "Any dictation tool, such as Wispr Flow, can type into the same box." | Applied, reworded ("A dictation tool such as Wispr Flow can type into the same box too"); setup now says Speak and OS dictation are not yet tested with a live microphone |
| RT-07 | M | docs/hackathon/VIDEO_PACKAGE.md:92 | "Speak, check, add. Wispr Flow dictation works in the same box" | Same as RT-06 | "Speak, check, add. OS dictation such as Wispr Flow can type into the same box (not tested in this build)" | Applied by the coordinator in the final round (VIDEO_PACKAGE.md) |
| RT-08 | M | docs/hackathon/PROJECT_OVERVIEW.md:24-25 | "Typing and OS-level dictation (Wispr Flow, the phone keyboard microphone) work in the same box." | Typing tested; OS dictation and Wispr Flow not | "Typing works in the same box, and so should OS-level dictation such as Wispr Flow or the phone keyboard's microphone (not tested in this build; there is no Wispr Flow integration)." | Applied (also lines 62 and 81: Wispr Flow "should work / is meant to work", not tested) |
| RT-09 | M | docs/hackathon/PROJECT_OVERVIEW.md:86 | "Not production-ready. Single-instance rate limiting, demo-grade speaker matching, no hosted deployment yet." | Missing limitations a judge will probe | "Not production-ready. Single-instance rate limiting; one shared demo owner login (unsafe to publish as is); in the browser path the owner tags who is speaking; understanding uses a curated vocabulary and the shop's catalogue (unknown products create nothing); a sale cannot be recorded when book stock is short; proposals expire after 48 hours; on one held-out set the engine produced 2 duplicate transactions (caught only by owner review); no hosted deployment yet." | Applied, adjusted: the duplicate-transaction point went into the *Accuracy* bullet (with 5 of 19); "one shared demo owner login in the local demo" |
| RT-10 | M | docs/hackathon/SUBMISSION_CHECKLIST.md:3 | "Final local tag: `r10-submission-*` (see git)." | Wildcard; judges and the form need the exact release | "Release tag: `r10-submission-6287416` (a security-hardening release will follow; update this line when it is tagged)." | Applied by the coordinator in the final round (SUBMISSION_CHECKLIST.md) |
| RT-11 | M | docs/hackathon/SUBMISSION_CHECKLIST.md:12 | "Codebase (branch `hackathon/sunday-autonomous-build`, local)" | Does not name the release; hardening is on `r10-final-hardening` | "Codebase (release `r10-submission-6287416` on `hackathon/sunday-autonomous-build`; hardening in progress on `r10-final-hardening`; local, not pushed)" | Applied by the coordinator in the final round (SUBMISSION_CHECKLIST.md) |
| RT-12 | M | docs/hackathon/FINAL_VERIFICATION_REPORT.md:3-4 | "this round's changes are listed below and the final tag is in git (`r10-submission-*`)" | Wildcard tag | "this round's changes are listed below; the release is tagged `r10-submission-6287416`." | Applied by the coordinator in the final round (FINAL_VERIFICATION_REPORT.md) |
| RT-13 | M | docs/hackathon/FINAL_VERIFICATION_REPORT.md:55 | "29 passed, 5 failed, 2 skipped … Classified as environment, not regressions" | 46 tests exist; 10 did not run because serial specs stop after a failure (overnight/TEST_ENV_NOTES.md §1), so "not regressions" is unproven for those 10 | "29 passed, 5 failed, 2 skipped, and 10 of the 46 tests did not run (serial specs stop after a failure; overnight/TEST_ENV_NOTES.md). The 5 failures look environmental (shared login bucket, server STT off); a clean run on a separate test stack is still owed." | Applied by the coordinator in the final round (FINAL_VERIFICATION_REPORT.md) |
| RT-14 | M | docs/hackathon/HUMAN_NARRATION_SCRIPT.md:1, :25, :26 | "(2:09)"; cue 6 "1:41–1:58"; cue 7 "1:59–2:09" | Describes v1. The repo MP4 is v2 (SHA prefix `7998e28a`, 130.6 s); segment 7 starts at 2:00.6 (`video/mux_narrated.sh:4`, SRT cue 24) | Title "(2:11)"; cue 6 "1:41–2:00"; cue 7 "2:01–2:10" | Applied (verified against `mux_narrated.sh` S= 100888 / 120578 ms) |
| RT-15 | M | docs/hackathon/HUMAN_NARRATION_SCRIPT.md:5-6 and VIDEO_PACKAGE.md:66 | "`E:\kaira-video\video\screen.webm`"; "import `screen.webm`" | E:\kaira-video no longer exists; the clean footage survives only inside the MP4 | "the picture of `media/kaira-narrated-walkthrough.mp4` (extract it without sound: `ffmpeg -i kaira-narrated-walkthrough.mp4 -an -c:v copy screen.mp4`)" / "import `screen.mp4` (extracted as above)" | Applied in HUMAN_NARRATION_SCRIPT.md (v2 MP4 is the only master, ffmpeg -an -c:v copy); VIDEO_PACKAGE.md:66 applied by the coordinator / media agent (repo MP4 is the only master) |
| RT-16 | M | docs/hackathon/VIDEO_PACKAGE.md:18, :40 | "v1 is kept on E:\kaira-video\kaira-narrated.mp4."; "A master copy and the intermediate files are on `E:\kaira-video`" | Folder deleted | Line 18: "v1 is no longer kept." Line 40: "The working folder used to build it has been deleted; the repository MP4 (v2) is the only copy. The steps below recreate a working folder." | Applied by the coordinator in the final round (VIDEO_PACKAGE.md) |
| RT-17 | M | README.md:9-10 | "Kaira quietly follows the shopkeeper's negotiation" | Implies passive, always-on listening; in the submitted demo the owner speaks, dictates or types each line, and server listening is off | "the shopkeeper speaks (browser speech recognition), dictates or types each line of the counter negotiation; Kaira extracts the final agreed sale" | Applied, reworded: consent and Start first, then Speak / dictate / type each line; "no always-on listening in the demo" |
| RT-18 | L | README.md:1 | "on branch `hackathon/sunday-autonomous-build`" | Does not name the release | "# Kaira (hackathon build), release `r10-submission-6287416`" | Applied (branch kept in brackets) |
| RT-19 | L | README.md:64 | "Browser speech recognition/synthesis" (SecondSeat Voice row) | Reads as contradicting "Kaira never speaks" | "Browser speech recognition/synthesis in the SecondSeat assistant (`apps/web`) only; Kaira (`apps/sunday`) never uses speech synthesis." | Applied |
| RT-20 | L | docs/hackathon/PROJECT_OVERVIEW.md:30 | "When the conversation ends, each agreed deal becomes a *proposed sale*" | An agreed deal is proposed as soon as it is agreed (`negotiation.py:2263`, `needs = t.state == "AGREED"`); open deals when the conversation ends | "As soon as a deal is agreed (and, when the conversation ends, for every deal left open) Kaira shows a *proposed sale*" | Applied, adjusted: at the end only open deals with a price or a quantity both sides committed to are proposed (`negotiation.py` `needs`) |
| RT-21 | L | docs/hackathon/PROJECT_OVERVIEW.md:53 | "Kaira never speaks (no speech synthesis anywhere)." | The repo's SecondSeat app uses speech synthesis (`apps/web/components/AssistantConsole.tsx`) | "Kaira never speaks (no speech synthesis anywhere in the Kaira web app)." | Applied |
| RT-22 | L | docs/hackathon/PROJECT_OVERVIEW.md:75-76 | "fully passes about a third of cases (9/30 …, 10/25 …)" | 10/25 is 40 % (C10 only partly applied) | "fully passes 10 of 25 cases on the round-8 blind set and 9 of 30 on the round-9 validation set" | Applied (with the measured mistakes, FINAL_TEST_REPORT.md R8, R9) |
| RT-23 | L | docs/hackathon/PROJECT_OVERVIEW.md:53, ARCHITECTURE.md:61, deck/kaira-deck.html:118 | "raw audio is never stored" | True, but the optional voice-enrolment card stores derived voice features (`sd.speaker_profiles`, `sunday/speaker.py`) | Append "; the optional voice enrolment keeps derived voice features only" (deck: "Raw audio never stored (voice enrolment keeps derived features only); transcripts can be redacted") | Applied (PROJECT_OVERVIEW, ARCHITECTURE, deck) |
| RT-24 | L | docs/hackathon/deck/kaira-deck.html:119 and ARCHITECTURE.md:64 | "Unknown voices cannot accept a deal" | Engine rule is real, but in the browser path the owner tags every line, so no line is "unknown" | "A line with no identified speaker cannot accept a deal (the owner tags who is speaking)" | Applied (deck, ARCHITECTURE); ARCHITECTURE.md:45 "abstains when unsure" also qualified, deck slide 5 now "built to abstain" |
| RT-25 | L | docs/hackathon/deck/kaira-deck.html:141 | "supplier purchase orders from reorder suggestions, still owner-approved" (under *Next*) | Draft purchase orders already exist and are never sent (`sunday/actions.py`, operations page) | "sending supplier purchase orders (drafts from reorder suggestions already exist; nothing is sent), still owner-approved" | Applied |
| RT-26 | L | docs/hackathon/deck/kaira-deck.html:71 | "Wispr Flow or the phone keyboard's microphone dictate into the same box (OS dictation; no Wispr API integration)." | States an untested path as fact | "Wispr Flow or the phone keyboard's microphone can dictate into the same box (OS dictation; no Wispr API integration; not tested in this build)." | Applied |
| RT-27 | L | docs/hackathon/video/narration_segments.txt:2 (SRT cues 6–7) | "Each line is spoken with the Speak button, or dictated with Wispr Flow" | Present tense; neither happens in the video (disclosed in the next sentence). Change only if re-voiced | "Each line can be spoken with the Speak button, or dictated with a tool such as Wispr Flow," | Applied by the coordinator in the final round (video/narration_segments.txt); HUMAN_NARRATION_SCRIPT cue 2 changed to "can be spoken … or dictated" |
| RT-28 | L | docs/hackathon/DEMO_SCRIPT_2MIN.md:21 | "Consent comes first, audio is never stored" | Browser recognition sends audio to the browser vendor | "Consent comes first, Kaira never stores audio (the browser's recogniser does send it to the browser vendor), and each shop's data is isolated in the database." | Applied |
| RT-29 | L | docs/hackathon/MEDIA_QA.md:4-5, 13, 42, 50, 56, 78, 91, 131-132, 142 | Paths in `E:\kaira-video` / `E:\kaira-qa` | Folders deleted; §1–§4 describe v1 | Add after the title: "Note (final round): the `E:\kaira-video` and `E:\kaira-qa` working folders no longer exist; the paths and hashes below are a record only. Sections 1–4 describe v1; the repository holds v2 (see the coordinator follow-up)." | Applied by the coordinator in the final round (MEDIA_QA.md) |
| RT-30 | L | docs/hackathon/PRODUCT_QA.md:9, 39 | Evidence "in `E:\kaira-qa\product-qa\`" | Folder deleted; findings 1, 2 and 6 were fixed after this audit (FVR) | Add after the title: "Note (final round): the evidence folder `E:\kaira-qa\product-qa\` no longer exists. Findings 1, 2 and 6 were fixed in `r10-submission-6287416` (FINAL_VERIFICATION_REPORT.md)." | Applied (verified against FINAL_VERIFICATION_REPORT.md fixes table) |
| RT-31 | L | docs/hackathon/SECURITY_RELEASE_AUDIT.md:38; :26 and :183 | "Raw logs are kept … at `E:\kaira-qa\security\`"; F3 "publishes port 3300 on `0.0.0.0`" | Folder deleted; the port is now bound to 127.0.0.1 (`docker-compose.kaira.yml:70`) | Line 38: "Raw logs were kept outside the repository (`E:\kaira-qa\security\`, since deleted)." F3 and line 183: append "Fixed after this audit: the compose file binds `127.0.0.1:3300`." | Applied by the coordinator in the final round (SECURITY_RELEASE_AUDIT.md) |
| RT-32 | L | docs/hackathon/DOCKER_QA.md:45 | "`kaira-web-1 0.0.0.0:3300->3200/tcp`" | Stale (now 127.0.0.1) | "`kaira-web-1 0.0.0.0:3300->3200/tcp` at review time; the final compose file binds `127.0.0.1:3300` (FINAL_VERIFICATION_REPORT.md)" | Applied by the coordinator in the final round (DOCKER_QA.md) |
| RT-33 | L | docs/hackathon/SUBMISSION_CHECKLIST.md:15 | "Playwright 45 passed / 1 skipped (dev)" | Omits the full suite on the final Docker build | "Playwright 45 passed / 1 skipped (dev stack, rc1); on the final Docker build 29 passed / 5 failed (environment) / 2 skipped, 10 not run (overnight/TEST_ENV_NOTES.md)" | Applied by the coordinator in the final round (SUBMISSION_CHECKLIST.md) |
| RT-34 | L | docs/hackathon/README.md:21 (and file table) | "Submission descriptions, 2-minute talk, 20 judge Q&As, claims register" | Content changed; new files DEPLOYMENT_RUNBOOK.md and overnight/TEST_ENV_NOTES.md are not listed | Row: "Submission descriptions, 2-minute talk, judge Q&A with file citations, claims register, red-team findings". Add rows: "[DEPLOYMENT_RUNBOOK.md](DEPLOYMENT_RUNBOOK.md) \| Step-by-step public synthetic demo procedure (not run)" and "[overnight/TEST_ENV_NOTES.md](overnight/TEST_ENV_NOTES.md) \| Why the Docker Playwright run was incomplete and how to run it cleanly" | Applied, plus a row for overnight/OVERNIGHT_FINAL_REPORT.md |
| RT-35 | L | docs/hackathon/VIDEO_PACKAGE.md:53-62 | Regeneration steps use `E:\kaira-video` | The folder name implies the deleted master is still there | Replace `E:\kaira-video` with `E:\kaira-video-work` throughout the block, and add before it: "Use any empty working folder; nothing from the original build folder survives." | Applied by the coordinator in the final round (VIDEO_PACKAGE.md) |

**Counts:** 2 high, 15 medium, 18 low (35 findings).

**Status (documentation pass, final round):** 23 applied (RT-15 only in HUMAN_NARRATION_SCRIPT.md), 12 not
applied because the file belongs to the coordinator or another agent (RT-07, 10, 11, 12, 13, 16, 27, 29, 31, 32,
33, 35; RT-15 for VIDEO_PACKAGE.md). Each replacement was checked against the code or test report first; adjusted
wording is noted in the Status column.

Self-corrections in this file (previous version): release tag `r10-final-f5ec393` → `r10-submission-6287416`; "0
duplicate sales" now also states val22's 2 duplicates; Vitest 176 → 177 on the final code, plus the Docker Playwright
result with its 10 tests not run; val22 Ask routing (59/90) added; purchase orders "not built" → drafts exist, sending
is not built; the 2-minute talk no longer states Wispr Flow as a tested path and no longer points at a non-existent
chip; the old C1–C18 table (which itself referenced `E:\kaira-video`) replaced by §5.
