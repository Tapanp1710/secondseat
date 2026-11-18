# Sunday negotiation extractor: scenario evaluation

Module: `apps/api/secondseat/sunday/negotiation.py` (deterministic, pure Python, no I/O, no LLM).
Tests: `apps/api/tests/test_sunday_negotiation.py` (77, unchanged), `apps/api/tests/test_sunday_negotiation_scenarios.py` (133: 107 original + 26 regression)
and `apps/api/tests/test_sunday_multilingual.py` (111: 80 original + 31 regression). Round 3 (owner decisions 1 and 2, more
wordings): `test_sunday_r3_kirana.py` and `test_sunday_r3c_kirana.py`; the counts and the run below are the 2026-11-16 run
and do not include them.

Final run (2026-11-16): `cd apps/api && ../../.venv/Scripts/python.exe -m pytest tests/test_sunday_negotiation.py tests/test_sunday_negotiation_scenarios.py tests/test_sunday_multilingual.py -q -p no:cacheprovider`
Result: **321 passed, 0 failed** (77 + 133 + 111; every earlier assertion kept, none weakened). The 57 new cases are the
regressions from the 2026-11-16 review (see "Review fixes" below).

Agreement is never `COMPLETED`; only the backend completes a sale after a human confirms.

## Scenario table

Pass counts are parametrised test cases (several English and Hinglish phrasings each).

| # | Scenario | Expected | Actual | Pass |
|---|----------|----------|--------|------|
| 1 | C 50, S 60, C 55, S accepts | AGREED 55, offers [50,60,55] with utterance ids, evidence 1-4 | as expected (4 phrasings incl. Rs/₹/Hinglish) | 4/4 |
| 2 | S "ok 55... sorry, 58 is the lowest" | not agreed at 55; reopened; agreed 58 only if C then accepts; uncertainty says "corrected" | same-turn and next-turn corrections both reopen (NEGOTIATING, conf <= 0.5); C "theek hai" gives AGREED 58. Round 3: a price correction after an agreement is a recorded revision (`Txn.revisions`; `agreement = revised_unaccepted` until C accepts; see "Owner decisions 1 and 2") | 6/6 |
| 3 | Quantity changes mid-negotiation | final qty used; per-unit rescales total; total not re-confirmed is flagged | AGREED 2 kg, 55/kg gives 110; new total 100 for 2 kg accepted; unreconfirmed total flagged "not re-confirmed", conf <= 0.6 | 5/5 |
| 4 | "1 kg potatoes and 2 kg onions for 150" | no invented split | two Txns, both NEGOTIATING, `bundle_total_paise=15000`, shared `bundle_id`, uncertainty "bundle price, split not stated", conf <= 0.5, `needs_decision` once accepted, no per-product offers | 6/6 |
| 5 | C rejects final offer and leaves | CANCELLED, nothing decision-ready | CANCELLED, `cancel_reason` customer_left / customer_declined, no agreed price | 4/4 |
| 6 | S "not available" / "stock nahi hai" | CANCELLED with reason | CANCELLED, `cancel_reason=out_of_stock`, uncertainty "shopkeeper said the item is not available"; per-product (one out, other continues); priced "60 se kam nahi hai" and customer "paise nahi hai" are NOT stock | 8/8 |
| 7 | Discount request without a number | NEGOTIATING, no new price | offers unchanged, note "customer asked for a discount"; includes Whisper regression: English "do" ("Can you do a little less?") is no longer the Hindi number 2 | 13/13 |
| 8 | S "take 2 kg for 100" | qty 2000, total 10000, per-unit 5000 | as expected (English, Hinglish, Hindi number words) | 4/4 |
| 9 | Overlapping conversations | separate Txns, no cross-contamination | potatoes AGREED 55, onions AGREED 35/kg x 2 kg, offers/evidence disjoint, keys stable across prefixes | 2/2 |
| 10 | Product unclear ("that one", "woh wala", not in catalogue) | no product invented | no Txn; reported in `Analysis.unresolved`; unknown product does not pollute an open Txn; single open Txn + "woh wala" is attached but flagged | 8/8 |
| 11 | "fifty or sixty, whatever" | uncertainty, no confident price | no offer, "price unclear", conf <= 0.5, a later "ok" agrees nothing; "2 or 3 kg" gives "quantity unclear" | 5/5 |
| 12 | Shopkeeper not confidently identified | uncertainty + conf <= 0.5 | role unknown or confidence < 0.6 on offer or accepting turn gives conf <= 0.5 and "speaker of the decisive turn is uncertain" | 6/6 |
| 13 | Customer leaves without completing | `ended=True`: NEGOTIATING + "final price was not agreed" + needs_decision (`agreement = not_agreed`: a "Not agreed" decision); explicit leave: CANCELLED | as defined below | 8/8 |
| 14 | Earlier transaction corrected later | qty updated, "corrected later", key stable | Txn keeps key, qty updated, unit price kept, total rescaled and flagged; price correction reopens | 7/7 |
| - | Adversarial (repeated numbers, word prices, Rs/₹/rs./INR/55/-/1,200, quantities that are not prices, garbage, 300-char statements, evidence ids, determinism, defaults) | no crash, correct parse | all pass; worst case per statement well under 20 ms | 21/21 |

| R | Review regressions: refusing a discount is not a stock-out; minutes are not a price; final "do" = give | "discount nahi hai bhai" / "usse kam nahi milega" / "nahi milega" / "khatam" after an offer -> NEGOTIATING, offer unchanged, a later "theek hai" agrees at 40; explicit stock phrases ("stock nahi hai", "khatam ho gaya", "maal nahi hai", "nahi hai abhi stock", "out of stock", "sold out", "not available", "we don't have it") after offers -> CANCELLED out_of_stock; generic "nahi hai" before any offer still out_of_stock; "paanch minute ruko" + "ok" -> no agreement; "aloo ek kilo do" -> no offer | as expected | 26/26 |

Total scenarios and adversarial: 133/133 (107 original + 26 regression).

## Multilingual scenarios (test_sunday_multilingual.py)

The catalogue in the test mirrors `scripts/seed_sunday.py`. Each scenario asserts the exact product, state, quantity (milli-units),
agreed per-unit and total price (paise) and that the result is a decision (`needs_decision`), never `COMPLETED`.

| Group | Scenarios | Expected / actual | Pass |
|---|---|---|---|
| Core Kirana example (C "1 kg potatoes ivvandi", S "aravai rupayalu" 60, C "yabhai?" 50, S "yabhai aidu" 55, C "sare", S "ok, deal") | Telugu-English, Telugu script, Telugu script with fused "యాభైఐదు" and Telugu digits, romanised Telugu fused, Hindi romanised, Hindi Devanagari, Devanagari digits, English words, Telugu-Hindi mix, Telugu script + ASCII digits | AGREED, 1 kg, Rs 55/kg, Rs 55 (tomatoes Rs 35 for the last); offers [60, 50, 55] with the customer's counteroffer kept and customer turns in the evidence | 10/10 |
| Acceptance words | sare, sari, saru, okay andi, theek hai, chalega, done, deal, సరే, అలాగే, ठीक है, चलेगा, teesukunta | AGREED on the standing offer | 13/13 |
| Who accepts | shopkeeper accepts the customer's Telugu offer ("sare, istanu"); shopkeeper "sare" after their own offer; shopkeeper restates the customer's price ("ok muppai") | AGREED 50 / NEGOTIATING / AGREED 30/kg x 2 kg | 3/3 |
| Uncertain speaker on the accepting turn | unknown role, confidence 0.4 | AGREED but confidence <= 0.5 and "speaker of the decisive turn is uncertain" | 1/1 |
| Quantities and larger numbers | "rendu kilolu" onions 45 -> 40 -> "ledu, nalabhai rendu" 42; "ara kilo" (0.5 kg); "పావు కిలో" (0.25 kg); "rendu vandala yabhai" (250) -> 200 -> 220 for 5 kg; "nuta yabhai" (150); "nooru muppai aidu" (135) per litre; "rendu packetlu"; "oka dozen sabbulu" (12 pieces); "ek darjan sabun"; Hindi "nabbe/assi/pachasi"; Devanagari "दो किलो प्याज़"; "दो सौ पचास"; potatoes then onions in sequence | exact qty, unit and total per row (e.g. 2 kg x Rs 42 = Rs 84; 12 pieces for Rs 400 = Rs 33.33/piece) | 13/13 |
| False number reads | "can you do 80?" (verb), "can you do a little less?", "oka nimisham" (not Rs 1), and 8 phrases that must contain no number | no extra offer / quantity | 11/11 |
| Rejection, walk-away, not available | Telugu "ledu andi" before any price -> out_of_stock; "స్టాక్ లేదు"; "ayipoyindi"; "स्टॉक नहीं है"; "ledu" AFTER offers is a rejection (NEGOTIATING); customer "ledu" never a stock-out; "vaddu" / "नहीं चाहिए" -> customer_declined; "vere kottu ki veltanu" -> customer_left; "chala ekkuva" keeps negotiating | CANCELLED with the stated reason, or NEGOTIATING | 10/10 |
| Ambiguity -> pending decision with a reason | "yabhai leda aravai" (price unclear; a later "sare" agrees nothing; at end: needs_decision, conf <= 0.5); "rendu leda moodu kilolu" (quantity unclear); "konchem takkuva cheyandi" (discount, no offer); unfinished at end ("final price was not agreed"); unknown Telugu product (unresolved, no Txn); Devanagari product with no catalogue alias (no Txn) | as stated | 6/6 |
| Number words, exhaustive | Telugu 1-100 romanised and Telugu script (tens+ones written apart); Hindi 1-99 romanised and Devanagari 1-99 + सौ; 11 compound forms | every value exact | 13/13 |

| Time words and "do" = give (review regressions) | Telugu "rendu nimishalu aagandi", "aidu nimishallo vastanu", "రెండు నిమిషాలు ఆగండి", "padi nimishalu", "oka ganta", "rendu rojulu" + "sare"; Hindi "paanch minute ruko", "do minute", "das minute", "do ghante", "do din", "5 baje", "5 o'clock", "2 min"; Devanagari "पांच मिनट", "दो मिनट", "दो घंटे", "दो दिन"; 11 time phrases with no number; final "do" ("aloo ek kilo do", "आलू एक किलो दो", "pachaas do"); true positives kept ("do kilo aloo" = 2 kg, "paanch sau" = Rs 500, "55 rupaye" after "do minute ruko" agrees at 55, "yabhai aidu" after "aidu nimishallo" agrees at 55, "rendu kilolu") | no agreement / no number; true positives agree exactly | 31/31 |

Total multilingual: 111/111 (80 original + 31 regression; parametrised cases counted individually).

What was added to the extractor (all deterministic):
* Devanagari and Telugu tokens; native digits; a word map from native script onto the romanised lexicon (numbers, units, rupees,
  accept/reject/stock/leave words). Nukta and chandrabindu are folded (प्याज़ = प्याज).
* Telugu numbers 1-100 (romanised + script), split and fused compounds, hundreds ("vanda", "rendu vandalu", "nuta yabhai").
  "oka"/"okka" (also the article "a") count only before a unit or a hundred word.
* Units: Telugu inflections (kilolu, keji, gramulu, litaru, packetlu) and `dozen` (darjan/dajanu/డజను) = 12 pieces.
* Hindi variants 45 "paintalis/pentalis", 47 "sentalis", 48 "artalis" (found by the end-to-end voice test: "paintalis" was not read).
* Telugu product names for the seeded Kirana items (`_EXTRA_ALIASES`, keyed by an existing English alias), and Telugu "-lu" plurals.
* Telugu "leda" = "or" (two alternatives, no confident price). Telugu "ledu"/"levu": shopkeeper, no number, no offer yet ->
  out_of_stock; otherwise a rejection.

Not changed: the state machine, acceptance rules, confidence rules, `Txn` / `Analysis` fields, and the decision flow (agreement is a
pending decision; only an explicit human confirmation in `decisions.py` executes a sale; checked end to end in
`test_sunday_voice_pipeline.py`).

Known multilingual gaps (honest):
* Devanagari PRODUCT names are not built into the engine (the existing test pins that a catalogue without a Devanagari alias guesses
  nothing); they come from the catalogue. Round 3 added Devanagari and Telugu-script aliases for every seeded Kirana product to
  `scripts/seed_sunday.py`; a real catalogue needs its own.
* Telugu morphology beyond "-lu" plurals and a few listed inflections is not analysed (e.g. "bangaladumpalanu", "kilolaki").
* "padi" (10) and "aaru" (6) are also ordinary words in some contexts; there is no language model to disambiguate.
* Telugu "sari" also means "saree"; it is read as "okay" (Kirana counter context).
* Dozen prices said per dozen ("dozen ki 400") are read as a per-unit price on the piece unit; use a total ("400 rupayalu").

## Review fixes (2026-11-16)

Bugs reproduced by an independent review by calling `analyse()`, now fixed and pinned by tests:

* **Time words read as prices/quantities (high).** "biyyam oka kilo" / "kilo aravai" / "rendu nimishalu aagandi" / "sare" was AGREED
  at Rs 2/kg; "paanch minute ruko" + "ok" AGREED at Rs 5/kg. Now a number directly followed by a time word (minute(s)/min/sec/
  ghanta/ghante/din/day/baje/o'clock, nimisham/nimishalu/nimishallo, ganta/gantalu, roju/rojulu, and मिनट घंटे दिन बजे /
  నిమిషం నిమిషాలు గంట రోజు) is neither price nor quantity. A final Hindi "do"/"दो" (only particles like "na", "bhai" after it) is the
  verb "give": "aloo ek kilo do" no longer records a Rs 2 offer.
* **Refusing a discount read as out of stock (high/medium).** "discount nahi hai bhai" / "usse kam nahi milega" after an offer
  CANCELLED the sale as out_of_stock. Now generic phrases ("nahi hai", "nahi milega", "khatam", "finished") are a stock-out only from
  the shopkeeper before any offer and without price/discount words (kam, discount, rate, price, daam, usse, isse, ekkuva, takkuva,
  tagginchu, last price ...); otherwise they are a rejection and the price stands. Explicit stock phrases ("stock nahi hai",
  "khatam ho gaya", "maal nahi hai", "nahi hai abhi stock", "stock ledu", "ayipoyindi", "sold out", "out of stock", "not available",
  "we don't have") still cancel with out_of_stock after prices are on the table ("not available" only without price words, so
  "discount not available" is a refusal). A customer turn with these words is still ignored, as before.
* **Proactive unavailable-demand matching (low, `proactive.py`).** `(alias)` never matched after a Devanagari/Telugu vowel sign
  ("मुझे घी चाहिए"), and a product whose names were all shorter than 3 chars produced `()`, matching every utterance. Now
  lookarounds treat letters and combining marks as word characters, native-script terms of 2+ chars are allowed ("घी"), and a product
  with no usable term is skipped. Tests in `test_sunday_proactive.py` (2 new, DB-backed module: 11 passed).

## Definitions chosen

* **Scenario 13** (owner decision 1): while the conversation is live nothing needs a decision. At `ended=True`, an unfinished negotiation with an offer or quantity stays NEGOTIATING with "final price was not agreed", `agreement = "not_agreed"` and `needs_decision=True`: the backend creates a `pending` decision labelled "Not agreed" (first uncertainty line) that keeps the last quoted price and the transcript evidence, changes no stock or revenue, and can only be confirmed with the explicit terms (422 `terms_required` otherwise; API.md "Pending decisions"). A negotiation with no price at all ("1 kg potatoes", "ok") carries "no price was stated" and no price is fabricated. If the customer explicitly leaves ("bye", "chalta hu", "kahin aur", "leave it", "nahi chahiye") before agreeing, every open Txn becomes CANCELLED (`cancel_reason` customer_left / customer_declined) and needs no decision. A leave word in an accepting turn ("ok bye") is an acceptance, not a walk-away. A shopkeeper "bye" is ignored. A withdrawal AFTER agreeing is handled differently (see "Owner decisions 1 and 2").
* **Scenario 4 (bundle)**: several products plus exactly one non-per-unit price in the last product clause. Never AGREED, because no per-product price exists. The human sees the bundle total and splits it.
* **Scenario 2/14 (corrections and revisions)** (owner decision 2): a correction or revision cue (sorry, galti, actually, earlier, pehle, wait, ruko, aagandi, "naya rate", "new price", "kotha rate" ...) with a number after an AGREED Txn. A price change is a **revision**: the Txn returns to NEGOTIATING, the revision is appended to `Txn.revisions` (`from_price_paise`, `from_basis`, `from_utterance_id`, `to_price_paise`, `to_basis`, `utterance_id`, `by`; never rewritten) and `agreement = "revised_unaccepted"` until the customer explicitly accepts the new price (then `accepted_utterance_id` is set, the Txn is AGREED and `agreed` again; acceptance by an unidentified voice keeps it `revised_unaccepted` with "the revised price was accepted by an unidentified speaker; confirm it with the customer"). A quantity correction updates the Txn in place (same key, total rescaled and flagged). A revision cue on a negotiation that was never agreed is an ordinary counter-offer (no revision recorded).

## Owner decisions 1 and 2 (round 3, as implemented)

Engine: `negotiation.py` (`Txn.agreement`, `Txn.revisions`, `cancel_reason = "customer_withdrew"`); decisions:
`decisions.py` and migration 0032 (`sd.decisions.agreement`); contract: API.md "Pending decisions". Tests:
`apps/api/tests/test_sunday_r3_kirana.py` (engine and HTTP), `test_sunday_r3c_kirana.py` (more wordings),
`test_sunday_kirana_fixtures.py` (development fixtures `kirana_negotiations.txt`).

| Situation | Engine | Decision (backend) |
|---|---|---|
| Price quoted, never accepted, conversation ends (decision 1) | NEGOTIATING, `agreement = not_agreed`, `needs_decision` | `pending`, `agreement: not_agreed`, label "Not agreed: the customer did not accept a final price; nothing is recorded until you confirm the exact terms"; last quoted price and evidence kept; confirm requires all four explicit terms (else 422 `terms_required`); no stock or revenue change before |
| Price revised after an agreement (decision 2) | back to NEGOTIATING; revision appended; `agreement = revised_unaccepted` | the SAME decision reopens: version + 1, `needs_clarification`, `revised_unaccepted`, label "Not agreed: the price was revised after the agreement (₹old → ₹new); …", `price_revised` event with the old and new price and the evidence ids. Old version → 409 `version_mismatch`; old terms → 409 `terms_mismatch`; **the owner cannot confirm a `revised_unaccepted` decision at all, not even with the exact new terms: 409 `revision_not_accepted`** |
| Customer explicitly accepts the revised price | AGREED, `agreement = agreed`, `accepted_utterance_id` on the revision | `pending` and `agreed` again (version + 1, `revision_accepted` event); the shopkeeper still confirms; one decision for the whole history, one order, one stock movement |
| Revised price "accepted" only by an unidentified voice | stays `revised_unaccepted`, confidence ≤ 0.5 | stays `needs_clarification` |
| Customer withdraws after agreeing ("rehne do", "vaddu", "leave it", "नहीं चाहिए", "apple rehne do") | the same Txn becomes CANCELLED, `cancel_reason = customer_withdrew` (never a second, separate line); a shopkeeper's "rehne do" withdraws nothing | an open decision becomes `needs_clarification`, `agreement: not_agreed` (version + 1, "Not agreed: the customer withdrew after agreeing; …"); never auto-rejected, never executed |
| Withdrawal with two agreed products under discussion | nothing cancelled; reported in `unresolved` | unchanged |
| Product-less revision ("Wait, 40 now", "ruko, ab 40", "aagandi, ippudu 40") | applied only when exactly one product context is plausible (one agreed sale, one open negotiation or one bundle); with several or none it is never guessed and goes to `unresolved` | as for a revision, or nothing |
| Revision after the sale was confirmed | the COMPLETED Txn's terms are frozen | a `revised_after_completion` clarification on the confirmed decision (once per revising utterance; also in the utterance response's `unresolved`); order, stock, revenue, terms and version unchanged; nothing is re-executed |
| Partial agreement (one of two products accepted), conversation ends | accepted product `agreed`, the other `not_agreed` | one agreed and one "Not agreed" decision |
| Transcription gap ("[inaudible] rupees", "...") | no offer, no price fabricated | none |

## Interface additions (all optional with defaults)

* `Txn.cancel_reason: str | None`, `Txn.bundle_total_paise: int | None`, `Txn.bundle_id: str | None`.
* `Analysis.unresolved: list[dict]` with `{utterance_id, reason, text, qty_milli?, price_paise?}`.
* Existing fields, keys (`"{product_id}:{n}"`) and states unchanged. Behaviour changes: bundle utterances no longer put the whole total on the last product; "do" next to English words is a verb; a discount ask or "fifty or sixty" never creates an offer.

## Known gaps (honest)

* Interleaved turns that name no product attach to the most recently touched open Txn; two customers talking in parallel without product words can be mixed up. Speaker diarisation per customer does not exist.
* Bundle prices are recognised only when the single price sits in the last product clause; "potatoes 1 kg 80 and onions 2 kg" is read as 80 for potatoes. A product named inside an open bundle later is handled as a normal single-product Txn (the bundle is not dissolved cleanly).
* Unknown-product detection is a heuristic ("<number> <unit> <unfamiliar word>"); an unknown word outside that shape (e.g. "sugar 2 kg") is not flagged and a bare price attaches to the open Txn.
* "do/char/das" disambiguation is a stop-word list around the word, not a language model. "do" as Hindi 2 in English-neighbour contexts ("do the") is treated as a verb.
* Correction detection needs a cue word; a silent re-statement ("2 kg" after an agreed 1 kg) opens a new Txn for the same product.
* The time-word list is finite (e.g. "hafta", "mahina" are not in it), and a number with a time word is dropped even when the
  speaker meant both ("55 minute mein dunga" loses 55; restate the price).
* The leave and out-of-stock lexicons are finite; unlisted phrasings fall back to NEGOTIATING (safe: a human decides at end).
* Hindi number words above 100 and large mixed forms ("do sau pachaas") are partly handled (Hindi 1-100, compounds with "sau", English to 999).
* Backend prices above Rs 1,00,000/unit are dropped by `conversations.py`, not by the extractor; the backend must also persist the new optional fields if it wants to show bundles, reasons and unresolved mentions.

## Round 6.1 (dev14 categories, QA leftovers, dev15 validation)

Development numbers (tuned on; not evidence of generalisation): dev14 27/40 -> 38/40 (two convention conflicts kept, see
`tests/test_sunday_r61_kirana.py`); kirana_negotiations 121/121, dev5 40/40, dev6 55/55, dev10 30/30, dev11 30/30, dev12
40/40, dev13 38/40 (unchanged; two documented conflicts).
Validation dev15, scored once each, rules only: base b442e44 26/40 (Wilson 95% 0.50-0.78; AGREED precision 29/36),
candidate 5270ef1 28/40 (0.55-0.82; AGREED precision 30/38). The candidate's AGREED precision was lower; the cause (two
products in separate sentences grouped as a bundle, whose "de do" then accepted a single standing price) and the other
categories seen on inspection were fixed afterwards with their own tests. dev15 was not scored again, so the post-fix
number is unknown; dev15 is development data from now on.

Owner-rule decisions: "haan, pehle wala hi" / "the earlier one" after a revision is not explicit acceptance of the revised
price (needs clarification, revised_unaccepted). A product-less price above Rs 25 that is off by more than 2x (per unit and
as the total) from the one open product's latest offer is not applied to it (unresolved, pending decision). A known role
heard with low confidence still accepts, capped at 0.5 (unchanged, documented by a test).
