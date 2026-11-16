# Sunday negotiation extractor: scenario evaluation

Module: `apps/api/secondseat/sunday/negotiation.py` (deterministic, pure Python, no I/O, no LLM).
Tests: `apps/api/tests/test_sunday_negotiation.py` (77, unchanged), `apps/api/tests/test_sunday_negotiation_scenarios.py` (107, unchanged)
and `apps/api/tests/test_sunday_multilingual.py` (80 test cases, new).

Final run (2026-11-16): `cd apps/api && ../../.venv/Scripts/python.exe -m pytest tests/test_sunday_negotiation.py tests/test_sunday_negotiation_scenarios.py tests/test_sunday_multilingual.py -q -p no:cacheprovider`
Result: **264 passed, 0 failed** (77 + 107 existing, unchanged and not weakened, + 80 multilingual).

Agreement is never `COMPLETED`; only the backend completes a sale after a human confirms.

## Scenario table

Pass counts are parametrised test cases (several English and Hinglish phrasings each).

| # | Scenario | Expected | Actual | Pass |
|---|----------|----------|--------|------|
| 1 | C 50, S 60, C 55, S accepts | AGREED 55, offers [50,60,55] with utterance ids, evidence 1-4 | as expected (4 phrasings incl. Rs/₹/Hinglish) | 4/4 |
| 2 | S "ok 55... sorry, 58 is the lowest" | not agreed at 55; reopened; agreed 58 only if C then accepts; uncertainty says "corrected" | same-turn and next-turn corrections both reopen (NEGOTIATING, conf <= 0.5); C "theek hai" gives AGREED 58 | 6/6 |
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
| 13 | Customer leaves without completing | `ended=True`: NEGOTIATING + "final price was not agreed" + needs_decision; explicit leave: CANCELLED | as defined below | 8/8 |
| 14 | Earlier transaction corrected later | qty updated, "corrected later", key stable | Txn keeps key, qty updated, unit price kept, total rescaled and flagged; price correction reopens | 7/7 |
| - | Adversarial (repeated numbers, word prices, Rs/₹/rs./INR/55/-/1,200, quantities that are not prices, garbage, 300-char statements, evidence ids, determinism, defaults) | no crash, correct parse | all pass; worst case per statement well under 20 ms | 21/21 |

Total scenarios and adversarial: 107/107.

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

Total multilingual: 80/80 (parametrised cases counted individually).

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
* Devanagari PRODUCT names are not built in (the existing test pins that a catalogue without a Devanagari alias guesses nothing); the
  seed should add them (aliases listed in docs/sunday/VOICE_PIPELINE.md).
* Telugu morphology beyond "-lu" plurals and a few listed inflections is not analysed (e.g. "bangaladumpalanu", "kilolaki").
* "padi" (10) and "aaru" (6) are also ordinary words in some contexts; there is no language model to disambiguate.
* Telugu "sari" also means "saree"; it is read as "okay" (Kirana counter context).
* Dozen prices said per dozen ("dozen ki 400") are read as a per-unit price on the piece unit; use a total ("400 rupayalu").

## Definitions chosen

* **Scenario 13**: while the call is live nothing needs a decision. At `ended=True`, an unfinished negotiation with an offer or quantity stays NEGOTIATING with "final price was not agreed" and `needs_decision=True` so a human decides. If the customer explicitly leaves ("bye", "chalta hu", "kahin aur", "leave it", "nahi chahiye") every open Txn becomes CANCELLED (`cancel_reason` customer_left / customer_declined) and needs no decision. A leave word in an accepting turn ("ok bye") is an acceptance, not a walk-away. A shopkeeper "bye" is ignored.
* **Scenario 4 (bundle)**: several products plus exactly one non-per-unit price in the last product clause. Never AGREED, because no per-product price exists. The human sees the bundle total and splits it.
* **Scenario 2/14 (corrections)**: a correction cue (sorry, galti, actually, earlier, pehle ...) with a number after an AGREED Txn. A price reopens it; a quantity updates it in place.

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
* The leave and out-of-stock lexicons are finite; unlisted phrasings fall back to NEGOTIATING (safe: a human decides at end).
* Hindi number words above 100 and large mixed forms ("do sau pachaas") are partly handled (Hindi 1-100, compounds with "sau", English to 999).
* Backend prices above Rs 1,00,000/unit are dropped by `conversations.py`, not by the extractor; the backend must also persist the new optional fields if it wants to show bundles, reasons and unresolved mentions.
