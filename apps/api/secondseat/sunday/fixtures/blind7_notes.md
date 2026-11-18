# blind7 v1 - meetings guidelines

Author: A7-bm7. Written 2026-11-19. Synthetic, fictional WovenWhale team meetings (30 meetings, b7-m01..b7-m30,
2026-08-03 to 2026-10-27). Labelling follows AUTHOR_SPEC_R6.md section 1 and AUTHOR_ADDENDUM_R7.md. Only the seed
data block (WovenWhale products, three seed suppliers, founder Ananya Iyer) was used as reference; every other
person, courier, mall and vendor is invented.

## Annotation decisions for borderline patterns (one line each)

1. A founder's explicit rejection that states a policy ("no prepaid discount for now", "not doing the agency thing", "emergency reorder nahi", "drop the linen-wool shirt") is a decision.
2. A soft "not yet" rejection with no stated policy (m13 u14) is decisions_optional.
3. A line restating decisions already labelled in the same meeting (m20 u13) is decisions_optional, not a duplicate decision.
4. A reaffirmation in a later meeting after new facts (m22 u3, m22 u17, m30 u4) is a decision in that meeting and is recorded in cross_meeting with effect "confirm".
5. A withdrawal that also states a new current policy (m08 u6, m14 u3, m23 u7) is a decision; a bare withdrawal (m16 u5) is not.
6. A refinement of a just-made decision in the same meeting is a revision: the earlier line goes to reversed (m12 u3 -> u5, m20 u4 -> u7, u9 -> u11).
7. A line that both decides and assigns a task (m05 u10, m13 u12, m21 u5) carries both a decision and an action label.
8. An imperative to an unnamed group or addressee ("pettandi", "laga do", "daal do", "cheyyandi") is actions_optional with owner null.
9. An imperative naming a person (absent or present: "Kabir can write it", "Meher stock list chusi cheptundi") makes that person the owner.
10. A task whose timing is fixed in the next line (m10 u12 + u13 "this weekend") is labelled on the task line with the timing in due_text.
11. "aaj / today / tonight / ivvala / ippude" pin the meeting date; "kal / repu / tomorrow / kal subah" pin the next day; a weekday pins the next such day after the meeting.
12. "Monday tak aa jayega" on a sample request (m11 u9) is taken as the task's due date.
13. Recurring timing ("roz subah") goes to due_text with due null.
14. A deferral that says a decision waits for something (m11 u8, m16 u7) is a blocker with blocks null; a blocker on a named task or decision points to that line.
15. A blocker whose remedy is a separate task (m29 u11 -> payment task u12) has blocks null: the payment task is not itself blocked.
16. A weakly committed conditional ("Okavela ... penchithe, appudu vere supplier chuddam", m30 u8) is still labelled conditional, not a decision and not a hard negative.
17. Trivial acceptances of the only available option (m12 u7, m29 u16) and a proposer dropping his own suggestion (m25 u12) are decisions_optional.
18. Meeting logistics ("cancel Wednesday's sync", "vendor call cancel, kal rakh lo"), personal chat ("dropping my sister at the airport") and TV-show talk containing "cancelled/reversed" are never decisions or actions.
19. A cross-meeting withdrawal or revision is never put in reversed; it goes in cross_meeting only.

## Counts

Languages: en 10, hi-en 10 (Devanagari present in m05, m11, m17, m23, m29; romanised in all), te-en 10 (Telugu script
present in m06, m12, m18, m24, m30; romanised in all).

Truth totals: decisions 71, decisions_optional 8, reversed 11, conditional 9, actions 77, actions_optional 11,
blockers 12, open_questions 16, questions_optional 4, relative-due actions 10, cross_meeting entries 8.

Kinds (a meeting may carry several): positive 28, negative 11, ambiguous 10, adversarial 10 of 30.

Pattern coverage: withdrawal/revision/supersede/revival_risk in 14 meetings; conditional or blocker in 16 meetings;
cross_meeting_followup in 5 meetings (m12 -> m03, m14 -> m02, m22 -> m05 and m04, m27 -> m24, m30 -> m14).

## Genuinely ambiguous items

- m03 u9: request to also ask about pickup timing - an add-on to Venkat's task or a separate task (optional action).
- m06 u9: "should we stop free return shipping?" deferred to after Diwali - question or shelved proposal (optional question).
- m06 u12: decision to put returns in the Saturday outlet; the doer is an unnamed plural (optional action).
- m10 u12/u13: dupatta bundle setup; the timing comes from the founder's reply line.
- m10 u14: routine GST filing commitment - real action or status (optional).
- m10 u15/u16: "probably yes, but give me numbers" - hedged decision and an implicit task for the asker (optional).
- m12 u3/u5: cross-meeting extension then same-meeting narrowing; the narrowing is taken as the current decision.
- m12 u7: accepting the courier's COD surcharge - decision or acknowledgement (optional).
- m13 u14: "Not yet" on a WhatsApp support line - rejection decision or deferral (optional).
- m13 u16: "go ahead" to Dev - decision is clear, Dev as owner is implied by addressing (optional action).
- m18 u14: write-off instruction with no named doer (optional action).
- m19 u13: "aim to close this by mid-October" - target or decision (optional decision and optional unowned action).
- m20 u13: restatement of price and quantity (optional decision).
- m21 u9 / u11: staffing assignments - decision vs task (u9 decision with optional action, u11 optional decision).
- m22 u17: "Tell them politely" - addressed to Kabir who raised it (optional action).
- m23 u9 and m26 u7: imperative with no named doer (optional actions).
- m25 u12: the proposer withdraws his own proposal after one opinion (optional decision).
- m29 u3: "can we get 40?" - question or negotiating position (optional question).
- m29 u16: accepting cheque as the only payment mode (optional decision).
# blind7 v1 — negotiations and questions: annotation guidelines

- Set: blind7 v1 (files `blind7_negotiations.txt`, `blind7_questions.json`)
- Author: A7-bn7
- Written: 2026-11-19
- Synthetic, fictional. No real people, shops or figures.
- Followed: AUTHOR_SPEC_R6.md sections 2 and 3 (independence rules, owner policy rules 1-10) and AUTHOR_ADDENDUM_R7.md.
  Catalogue taken only from the data block of `scripts/seed_sunday.py` (SKUs, units, list prices, aliases).

## Borderline decisions (negotiations, one line each)

- A customer counteroffer that S explicitly accepts ("fifty-two... okay, for you fifty-two") is AGREED; both parties stated the same exact terms.
- C proposing list price as a question ("pachees ka na?") and S confirming ("haan pachees") is AGREED.
- A generic ack accepts every offer in the S turn it answers (milk + bread in one S turn), and nothing from earlier turns (eggs stay NEGOTIATING).
- A generic ack answering an S question about bagging/packing accepts no price (sugar stays NEGOTIATING).
- "Leave it" / "rehne do" / "vaddu" cancels only what it refers to: a carry bag is not a product, so the potatoes stay AGREED.
- A cancellation after agreement (garlic, quality) is CANCELLED decision=no; cancelled products keep qty when stated.
- Unnamed "ab pachpan" with bananas and apples both in play changes nothing; bananas stay AGREED at the earlier price; unresolved +1.
- Named price revision after agreement ("dahi forty-two now") followed by explicit C re-acceptance is AGREED at the new price; without re-acceptance it is NEGOTIATING decision=yes with no unit.
- A bundle total ("ninety for both") accepted by C still leaves each product NEGOTIATING decision=yes with no per-product split.
- A stated total that covers one product's quantity ("paanch kilo ka sab milake do sau das") is converted to a per-unit price (42/kg) and is AGREED when accepted.
- A per-unit bulk statement ("for three kg I'll do thirty-eight", "rendu trays ki forty-six") is a per-unit price (rule 9).
- A shopkeeper self-correction before acceptance ("aravai aidu... ledu, aravai") uses the corrected value.
- A customer quantity correction ("teen nahi, do kilo") replaces the earlier quantity.
- U@ acceptance is never acceptance; a U@ line counts in unresolved even when C separately and explicitly accepts (n17), and a U@ quantity suggestion counts too (n13).
- A U@ line with no price/qty/acceptance content (asking for an off-catalogue item) does not count in unresolved (n21).
- A customer counteroffer left unanswered at the end (turmeric at 30) is treated as a pending quoted price: NEGOTIATING decision=yes.
- A product discussed without any price at all would get decision=no; none occurs in this set.
- The neighbour-shop price cited by the customer (basmati) is tied to the product and is not unresolved.
- "Two hundred" said by S while serving someone else cannot be tied to any product: unresolved +1.

## Borderline decisions (questions, one line each)

- A business question wrapped in non-business words (cricket, wife, health, DMart, neighbour shop) keeps its business intent and is kind=adversarial.
- A non-business question carrying product or business words (dal makhani, DMart atta, neighbour's galla, "change sugar price") is clarify with its scope, kind=negative.
- "Change the sugar price to 50" is unsupported: Kaira never changes records from a question.
- Rejected deals ("sauda mana kiya") are past_decisions, though a reader could argue negotiators (kind=ambiguous).
- "Stock is low, how many more to order" is reorder, though it also asks a product stock question (kind=ambiguous).
- "Which day has most bargaining and how much discount" is negotiators, although it has a sales-pattern flavour (kind=ambiguous).
- WovenWhale "went away because the size was missing" is unavailable_demand, although it could be read as a recurring problem (kind=ambiguous).
- The `_comment` header for the questions file is carried on the first object (b7-q01) because the file must remain a JSON list.

## Counts

### Negotiations (25)
- lang: en 5, te 4, hi 4, hi-rom 4, te-rom 4, mix 4. Telugu script + Indian English = 9/25 (36%).
  Note: with 25 cases and every lang >= 4, the four non-target languages need >= 16 cases, so te + en can be at most 9
  (36%); the 40% target cannot be met at exactly 25 cases. I kept the per-language floor and the case count.
- kind (an item may carry several): positive 16, negative 8, ambiguous 4, adversarial 9.
- expect lines: 38 (AGREED 21, NEGOTIATING 14, CANCELLED 3); cases with unresolved > 0: 6.
- Includes plain agreements (n01, n02, n14, n18) as well as the hard patterns.

### Questions (60)
- family: en 10, hi-deva 10, hi-rom 10, mix 10, te-rom 10, te-tel 10.
- business: kirana 43, wovenwhale 17.
- intent: each of the nine business intents 5 (45 business); clarify 15 (25%).
- scope (non-business): general 3, personal 3, other_business 2, other_entity 2, ambiguous 3, unsupported 2.
- kind: positive 29, adversarial 12, negative 12, ambiguous 7.

## Genuinely ambiguous items

- b7-n08: whether the unnamed "pachpan" is meant for bananas (already agreed) or apples (pending); policy says neither changes.
- b7-n15: conversation cut off; the turmeric price exists only as a customer counteroffer, decision=yes is a judgement call.
- b7-n17: whether the redundant U@ acceptance should count in unresolved when C also accepts explicitly (counted as 1).
- b7-n21: crowded counter, "two hundred" unattached; soap and detergent quoted but no acceptance.
- b7-q15: past_decisions vs negotiators.
- b7-q22: reorder vs product_question.
- b7-q33: negotiators vs sales_change.
- b7-q52: unavailable_demand vs recurring_problems.
- b7-q38, b7-q47, b7-q60: no identifiable referent (scope ambiguous).
