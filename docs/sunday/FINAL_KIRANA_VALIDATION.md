# Sunday: final Kirana validation

Date 2026-11-16. Branch `hackathon/sunday-autonomous-build`. This document separates three kinds of evidence:

- **Implemented and tested in code** (unit, integration and browser tests on an isolated local Postgres).
- **Synthetic fixtures** (hand-written transcripts or synthesised speech; they measure the engine, not real shops).
- **Real-world validation**: **none exists.** No real shop, customer or recording has been used. Live Sarvam accuracy is
  **not verified** (no key; every Sarvam test uses a mock).

## R6. Round 6 (latest)

- **Policies:**
  - an unidentified voice can never establish acceptance, nor make an offer that the shopkeeper's "yes" agrees;
  - discount requests (including "last price?") and counteroffers never accept;
  - a generic ok/done/theek hai/sare accepts only the directly answered shopkeeper turn;
  - a customer restating a withdrawn price is a counteroffer;
  - bulk prices are per unit unless the words make them a total.
- **Development:** dev12 27 → 40/40; dev13 first sight 25 → 30/40, then 38/40 after use.
- **blind6 (held-out, scored once):** **19/25** [0.57, 0.89] (en 3/5, hi 3/4, hi-rom 4/4, mix 3/4, te 2/4,
  te-rom 4/4). The target of 25/25 is not met.
- The sealed blind5 floor fails (12 failures against a limit of 11), because of the unidentified-voice policy, by the
  owner's decision.

## R5 held-out result (blind5, scored once after code freeze)

**14/25** (95% CI 0.37–0.73): en 1/5, hi 3/4, hi-rom 2/4, mix 3/4, te 3/4, te-rom 2/4. The development-set gains below did
not transfer to a new author's conversations; the 25/25 target is not met. Cases were not inspected (held-out).

## R5. Round 5: negotiation failure categories

- Data: with the owner's approval the blind4 **negotiations** became development data (blind4 meetings and questions stay
  held-out). Two new independently written sets: dev10 (informal; 30 cases) and dev11 (formal, older customers; 30).
- First-sight scores (the honest generalisation estimate, typed transcripts only): **dev10 16/30** on the round-4 code
  (de898ca); **dev11 12/30** on the code after the dev10 fixes (9/30 on de898ca); blind4 negotiations 19/25 (round 4).
- Fixed by category (engine `negotiation.py`; tests `test_sunday_r5_kirana.py`, each failing on de898ca): price read as
  a total when the quantity was a condition; order totals and repeated bill totals; Hindi "do" = give after a price or a
  Devanagari verb/particle; Telugu emphatic numbers and oblique nouns; durations; "paav"/"pav" (quarter vs bread);
  short forms of a product already named; repeated counts without a unit ("rendu rendu"); implausible small numbers as
  counts; leading product-less sentences; "leave the X" and choosing one product while declining another; "both"/
  "together" totals after separate quotes; declining one bundle member; taking back a withdrawn product (same sale, only
  at the agreed terms); customer deferral ("sochta hoon") → "Not agreed" decision; an unidentified voice never displaces a
  known party's offer; a product-less price with several open products is unresolved. `decisions.withdraw` now applies a
  second withdrawal after the customer took the product back (an agreed card is never left after a withdrawal).
- Results after: blind4 negotiations (development now) 24/25, dev10 30/30, dev11 29/30, blind3 25/25, dev5 40/40,
  dev6 55/55, main fixtures 121/121. These are development numbers; no held-out improvement is claimed.
- Not changed (reported): b4-cs-02 expects "Ok done" about one product to accept another product's earlier, unaddressed
  quote (documented rule: a bare acceptance covers only the offers of the turn it answers); d11-hr-03 expects a live,
  unagreed product to ask for a decision before the conversation ends (owner decision 1 applies at conversation end).

## R4. Round 4: acceptance gap closure

- The three failing blind3 negotiations were fixed by cause (none came from transcription, normalisation or product
  resolution):
  - **b3-en-02** "Both 45 a kilo": a per-unit price with both/each/dono/rendu kuda/రెండూ now applies to every product
    named together; "both" over three products is unresolved; a total "for both" stays a bundle.
  - **b3-cs-01**: a bundle inside a multi-price turn is recognised; a bare acceptance covers every standing offer of
    that turn; bundles stay NEGOTIATING with a decision and no invented split.
  - **b3-cs-02**: a known party's refusal plus a new price after agreement reopens the sale through owner rule 2
    (`revised_unaccepted`); an unidentified voice never reopens a sale; the price must be within ½×–2× of the agreed one.
  - Also: an acceptance said before the products in a turn accepts that turn's standing offers, but never when it is a
    question, negated ("not ok"), followed by a price complaint, or the turn asks about products (QA fixes).
- Results: blind3 (now development data) 22 → 25/25; dev5 40/40; main fixtures 121/121; new dev6 26 → 55/55.
  **Held-out blind4: 19/25 before and after**, so these fixes do not raise the held-out score.
- Safeguards re-verified through the API (QA): exact-terms confirm, `revised_unaccepted` not confirmable, idempotent
  confirm, completed sales never overwritten, withdrawals cancel, no stock or revenue change before completion.

## R3. Round 3: final product completion

Owner decisions 1 and 2 are implemented (FINAL_PRODUCT_STATUS.md §2):
- **Unagreed quote:** `agreement = "not_agreed"`, labelled "Not agreed", and confirming needs the exact terms.
- **Revised price:** the same decision is reopened as `needs_clarification` with `agreement = "revised_unaccepted"`.
  It cannot be confirmed (409 `revision_not_accepted`) until the customer accepts in the conversation, and the price
  history is kept.

Also fixed:
- **"Wait, 40 now" without a product** applies only when exactly one product is in context; otherwise it is an
  unresolved item.
- **Withdrawals after agreement** ("rehne do", "vaddu", "leave it") cancel the same line and reopen its decision.
- **Completed sales** keep their terms when the conversation is re-analysed.
- **New wordings:** Indian-English hundreds ("one forty"), number-word spelling variants, quarter kilo ("paav"), egg
  trays, "do" after verb stems, a stranger asking for change, more acceptance and revision words, and local-script
  aliases for every catalogue product.

| Set | Result | Kind |
|---|---|---|
| Development fixtures | 121/121 (was 90/90 before 31 new fixtures) | written alongside the engine |
| Independent dev5 (40, outside author) | **29/40 first pass** → 40/40 | first pass is the honest estimate; the check third was partly seen |
| Round-2 blind (15) | 15/15 | held-out, kept |
| **Round-3 blind (25, outside author, never read)** | **18/25 → 21/25 → 22/25** | the honest measure |

All 12 invariants are tested through the HTTP API, with stock and revenue snapshots, idempotent retries and concurrent
confirms (`test_sunday_r3_kirana.py`).

Sunday never speaks at the counter. The old spoken read-out of the oldest decision was removed, and a test fails if
speech synthesis is ever called.

Real-world validation: **not performed**. Protocols are in `docs/sunday/acceptance/`.

## 0. Update after the final engineering hardening round

- The three known gaps of §2 are fixed: a bundle price given in a later turn, distributive quantities ("aadha aadha kilo
  aloo aur pyaaz", "ek ek", "do do packet", "N kg each", Telugu చొప్పున) and a price revision after agreement. The
  revision reopens the same transaction (no second sale), refreshes the pending decision with a new version, and the old
  terms can no longer be confirmed. 41 regression tests (`test_sunday_h2_kirana.py`).
- Fixtures: **90/90** (was 87/90); no expectation was changed.
- A blind set of 15 negotiations, written by a separate author without reading the engine: **6/15 before, 15/15 after**
  (`fixtures/kirana_negotiations_blind.txt`, kept as a held-out regression; synthetic, not real-world).
- Still unsupported: "wait, 40 now" without the product; a per-unit price after several products; a cancel after
  agreement opens a separate cancelled line; Telugu distributive forms other than చొప్పున (no native review).

## 1. Workflow, step by step

| Step | Status | Evidence |
|---|---|---|
| Microphone permission (granted, denied) | COMPLETE LOCALLY | browser tests `live-voice.spec`, `mic-denied.spec` |
| Audio capture (500 ms PCM16 chunks, cookie-authenticated POSTs) | COMPLETE LOCALLY | browser test with local faster-whisper; `test_sunday_kirana_pipeline` |
| Chunk validation (odd bytes, empty, oversize, wrong type, negative or duplicate seq) | COMPLETE LOCALLY | `test_live_chunks_are_validated_before_anything_is_processed` |
| Upload validation (not WAV, truncated, 8-bit, 96 kHz, > 300 s) | COMPLETE LOCALLY | `test_malformed_or_out_of_range_uploads_are_refused_and_nothing_is_sent` |
| Voice activity detection / silence (nothing sent, nothing stored) | COMPLETE LOCALLY | `test_live_silence_is_never_sent_and_creates_nothing` |
| Rolling conversation context (whole conversation re-analysed on each line) | COMPLETE LOCALLY | negotiation scenario tests |
| Customer and shopkeeper speech; unknown speakers stay unknown | COMPLETE LOCALLY | `test_without_an_enrolled_voice_every_speaker_stays_unknown_and_no_speech_is_dropped`, `test_role_for_never_guesses_the_shopkeeper` |
| Speaker identification (enrolled shopkeeper voice) | COMPLETE LOCALLY (synthetic voices only) | `test_sunday_speaker`, SPEAKER_EVAL.md |
| Transcription: local faster-whisper | COMPLETE LOCALLY (synthesised speech) | browser live-voice test |
| Transcription: Sarvam | BLOCKED BY EXTERNAL DEPENDENCY | client conforms to current docs; mocked only; needs a key (SARVAM.md) |
| Provider failure creates no utterance, transaction or decision | COMPLETE LOCALLY | `test_live_provider_failure_creates_no_utterance_and_reports_an_error` |
| Product identification incl. Hindi/Telugu names and aliases | COMPLETE LOCALLY | 90 synthetic fixtures (section 2) |
| Quantity extraction, corrections ("no, two kilo") | COMPLETE LOCALLY | fixtures; `test_no_with_a_new_quantity_corrects_the_quantity_and_keeps_the_price` |
| Price extraction (digits, ₹, number words in three languages, "saade teen sau", "dedh sau") | COMPLETE LOCALLY | fixtures; `test_saade_and_dedh_with_sau` |
| Counteroffer recognition; refused counter leaves the earlier offer standing | COMPLETE LOCALLY | `test_refused_counter_leaves_the_refusing_partys_offer_standing` |
| Negotiated price determination | COMPLETE LOCALLY | fixtures (agreed unit price and total asserted) |
| Conversation state transitions | COMPLETE LOCALLY | scenario tests |
| Pending decision creation only after agreement, with utterance evidence and timestamps | COMPLETE LOCALLY | `test_live_haggling_creates_no_decision_and_agreement_creates_one_with_evidence`, `test_sunday_integration_evidence` |
| Confirm / reject / edit / clarify / defer | COMPLETE LOCALLY | `test_sunday_backend_logic`, `test_sunday_api`, browser `workflows.spec` |
| Completed-sale confirmation (order + stock + revenue in one transaction) | COMPLETE LOCALLY | `test_open_states_flow_and_edits_recalculate_money_exactly` |
| Duplicate confirmation executes once (two connections racing, 3 rounds) | COMPLETE LOCALLY | `test_two_connections_racing_confirm_execute_exactly_once` |
| Confirm binds the terms shown on screen (409 if they changed) | COMPLETE LOCALLY | frontend `forms.test.ts`; API `terms_mismatch` tests |
| Inventory update, revenue, transaction history reconcile | COMPLETE LOCALLY | `test_orders_lines_and_stock_ledger_reconcile` |
| Real-world accuracy in a shop | NOT TESTED | protocol and thresholds in KIRANA_REAL_WORLD_VALIDATION.md §4a |

## 2. Synthetic multilingual negotiation fixtures

`apps/api/secondseat/sunday/fixtures/kirana_negotiations.txt` contains 90 hand-written transcripts with speaker labels. They
run through the real `analyse()` with the seeded catalogue (`test_sunday_kirana_fixtures.py`). Each asserts product, state,
quantity, agreed unit price, total, whether a decision is proposed, and a confidence cap for unknown speakers. Hard
negatives are included: inquiry only, walk-away, quoted price without agreement, multiple products, corrections, accepted
counteroffers, refusals, unknown speakers, ambiguous products, number words.

| Language | Before this mission's fixes | After |
|---|---|---|
| English | 12/17 | 15/17 |
| Hindi, romanised | 11/17 | 16/17 |
| Hindi, Devanagari | 10/14 | 14/14 |
| Telugu, romanised | 12/15 | 15/15 |
| Telugu script | 11/13 | 13/13 |
| Code-switching | 13/14 | 14/14 |
| **All** | **69/90 (76.7%)** | **87/90 (96.7%)** |

These are text-to-negotiation figures on fixtures written by the same team that fixed the engine; 11 fixtures were added
after the engine's behaviour was seen. Treat them as regression protection, **not** as an accuracy estimate for real
shops. Speech recognition errors are not included.

Known gaps (strict `xfail`, assertions state the correct outcome):
- en-16: a bundle price given in a later turn is attached to the last product only.
- hi-17: "aadha aadha kilo aloo aur pyaaz" (half a kilo of each) is not understood.
- en-17: "wait, tomato 40 now" after an agreement opens a second agreed transaction instead of correcting the first.

## 3. Defects fixed in this mission (all with regression tests)

Negotiation engine: one acceptance after several products were priced in the same turn now covers all of them; "no, two
kilo" corrects the quantity instead of refusing the price; a bare price after a quantity change is read per unit or as the
total, whichever matches the previous offer; a refused counteroffer leaves the earlier offer standing; "saade teen sau" =
₹350 and "dedh sau" = ₹150; "100 for all three" is a count; "baad mein aata hu" is not the product atta; alternative
Devanagari number spellings. Backend: the approval question states exact amounts (no rounding to 6 digits); restock key
reuse with a different quantity is refused. Decision evidence now carries start times.

## 4. Invariants

| Invariant | Status | Evidence |
|---|---|---|
| Sunday never interrupts customers (capture emits only transcript, analysis and status events) | COMPLETE LOCALLY | `CAPTURE_EVENTS` assertion in the pipeline tests |
| Customer speech is never discarded (every transcribed segment is stored, whoever spoke) | COMPLETE LOCALLY, with one limit | see limitation 1 |
| Unknown speakers are never guessed | COMPLETE LOCALLY | speaker tests |
| Agreement is not a completed sale | COMPLETE LOCALLY | stock and revenue asserted unchanged after agreement |
| Uncertain conversations never modify inventory or revenue | COMPLETE LOCALLY | nothing changes without an owner confirm |
| Duplicate confirmations never execute twice | COMPLETE LOCALLY | race test |
| LLM output never directly mutates business records | COMPLETE LOCALLY | the engine is deterministic; the optional LLM only rewrites wording inside a read-only transaction (`test_sunday_ai_regression`) |

## 5. Known limitations

1. If speech-to-text fails for a segment, that segment's words are lost (raw audio is not stored, by design). The failure
   is reported as an error event, and nothing is invented.
2. When a conversation ends with a price quoted but never agreed, Sunday proposes a pending decision clearly marked "final
   price was not agreed". Nothing changes until the owner confirms. This is documented behaviour (NEGOTIATION_EVAL.md
   scenario 13). Whether to keep it, drop it, or file it as "needs clarification" is a product decision for the owner.
3. The three fixture gaps in section 2.
4. Speaker identification is only validated on synthetic voices.
