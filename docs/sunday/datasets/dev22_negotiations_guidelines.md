# dev22 v1, negotiations: annotation guidelines (author A9-dn22, 2026-11-21)

Synthetic and fictional. Annotated under guidelines R8.1 + R9.1 (AUTHOR_SPEC_R6.md, AUTHOR_ADDENDUM_R7.md,
AUTHOR_ADDENDUM_R8.md, AUTHOR_ADDENDUM_R9.md). SKUs come only from the seed data block. 40 cases, ids d22n-01 to d22n-40.

## Annotation decisions for borderline patterns (one line each)
- Number roles are recorded as the conversation finally establishes them: a quote or counter that is later accepted = unit_price / total_price; a quote later replaced or refused = price_rejected; a counter never accepted = counter.
- An agreed price that is later revised by S: every mention of the old price becomes price_rejected; the revised price is unit_price/total_price even if not re-accepted.
- A quantity that carries over to a corrected product (d22n-16 "two kilo tamatar" -> onion) keeps role qty; the negated value in a quantity correction is qty_rejected.
- Historical prices ("last week it was thirty-six") and cost prices ("buying price one sixty") are role other; tray size "छह" and "రెండూ"/"dono" (both) are other.
- Hindi "do" / "दो" used as the verb "give" ("kar do", "de do", "रहने दो") is not a number and is not listed; where "do" can be read either way ("das ka do na") it is listed as unclear.
- English "one" as a pronoun ("the usual one", "the sandalwood one", "the kachi ghani one") is not a number.
- S explicitly accepting C's counteroffer ("Chalo pachees", "Lahsun pachaas chalega") establishes AGREED (R8.1 table row 5).
- A generic ack (ok / theek hai / sare / సరే) accepts only the offer(s) in the S turn directly before it; when that turn holds two offers both are accepted (d22n-34).
- "अच्छा..." style non-committal acks that lead straight to another product ("अच्छा... और नमक") are not acceptance (d22n-12 sugar stays NEGOTIATING).
- Paying with an explicit "sare/సరే, ide vanda" to a turn stating price and total accepts that turn (d22n-15 curd); "సబ్బులకి డెబ్భై ఇదిగో" names product and price and is acceptance (d22n-29).
- A U@ line is counted in unresolved even when C later accepts explicitly (d22n-26); acceptance then rests on C's line.
- A U@ "sare" after a price was already agreed and before S revises it does not re-accept the revision (d22n-30).
- "Theek hai" whose immediately preceding turn is a U@ line has an unclear target: no acceptance, unresolved counted (d22n-23).
- A product correction ("tomato kaadu, onion") leaves NO expect line for the first product, even though S had quoted a price for it (d22n-16).
- "Tamata vaddu" after S volunteered a tomato price = CANCELLED decision=no (d22n-03); "Eggs... leave it" = CANCELLED (d22n-14); "paneer vaddu" = CANCELLED (d22n-38).
- "थैली रहने दो" cancels the carry bag, not the atta (d22n-32).
- "Wait, forty now" with exactly one product applies to it and needs fresh acceptance (d22n-39); with two products agreed it changes nothing, unresolved 1, abstain unnamed_price_change (d22n-19).
- "ek rehne do" with two products open cancels neither (abstain ambiguous_product, unresolved 1) (d22n-40).
- Products in complaints or idioms ("last week's atta had insects", "pinch of salt", "కారంగా" = spicy, not కారం powder) get no expect line.
- Bundle "రెండూ కలిపి తొంభై" is not split; both items NEGOTIATING decision=yes with bundle_no_split (d22n-13).
- Unit conversions: 1 litre milk = 2 packs (2000), one dozen eggs = 2 trays (2000), pav/పావు = 250 g, అర = 500, gaddi of dhaniya = 1 pack, 200 grams paneer = 200.
- Quoted price never accepted where C leaves "will come in the evening" = NEGOTIATING decision=yes with no qty if none stated (d22n-25).
- Quantity with rate deferred to the owner and no commitment = NEGOTIATING qty decision=no (d22n-31 basmati).

## Counts
- Languages: en 10, te 7, hi 5, hi-rom 6, te-rom 6, mix 6 (Telugu script + English = 17/40 = 42.5%).
- Scripts (tags): latn 27, telu 7, deva 5, mixed 1.
- Kinds (an item may carry several): positive 29, negative 12, ambiguous 7, adversarial 32.
- Expect lines: 59 (AGREED 34, NEGOTIATING 19, CANCELLED 3, PENDING 3). Abstain lines 13. Cases with unresolved > 0: 10 (nine with 1, one with 2).
- R9.1 section I minimums: quantity_correction 8 (>=4), number_words 37 (>=3), change_due 5 (>=3), price_missing 3 (>=2), product_named_only 3 (>=2), unknown_speaker_accept 3 (>=2), cases with payment tendered 6 (>=2).
- Other patterns: counteroffer 29, product_specific_accept 29, single_product 23, multi_product 17, unit_conversion 11, generic_ack 9, quantity_correction 8, ambiguous_romanised 6, intra_sentence_switch 6, no_agreement 6, unknown_speaker 6, price_revision 5, old_price_approval 4, discount_request 4, cancellation 4, noise 4, bulk_price 3, generic_ack_wrong_turn 3, revision_reaccepted 2, revision_not_reaccepted 2, bundle 1, product_correction 1, interruption 1, per_unit_price 1.
- Number roles: qty 88, unit_price 61, price_rejected 59, total_price 30, counter 20, qty_rejected 19, other 8, payment 6, unclear 6, change_due 5, time 2.

## Genuinely ambiguous items
- d22n-10: after the revised MRP (six forty), C says "dekhte hain. Abhi pack karo, paise ka baad mein baat karte hain". "Pack karo" could be read as accepting; the words defer the price, so NEGOTIATING decision=yes, no unit.
- d22n-12: "अच्छा..." directly after "चीनी चौवालीस" could be read as acceptance; labelled as acknowledgement only (sugar NEGOTIATING decision=yes).
- d22n-19: "Okay both fine" accepts both quoted prices; S's unnamed "forty now" might be meant for one of them but cannot be tied (unresolved 1). The two AGREED lines may be contested by a reader who thinks the revision voids both.
- d22n-23: the U@ "das ka do na" may mean "give for ten" or "two for ten"; C's "Theek hai" may answer S's mirchi offer or the U@ line. Both products NEGOTIATING, unresolved 2.
- d22n-27: "[inaudible] fifty..." could be a counteroffer; marked unclear. AGREED rests on S's "Fifty-five, okay?" / C's "Okay."
- d22n-36: "Hmm... mari ekkuva. Sare le" after "Apple nooti debbai" may be resigned acceptance or a brush-off before changing the subject; apple NEGOTIATING decision=yes, unresolved 1.
- d22n-40: "ek rehne do" (leave one) without naming which; S asks, C's answer is inaudible. Neither product cancelled.
- d22n-15: acceptance of curd rests on a generic "Sare" + payment answering the turn that states curd price and total; a stricter reader might require product-specific words.
