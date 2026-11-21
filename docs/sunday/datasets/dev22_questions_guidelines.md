# dev22 questions: annotation guidelines (dev22 v1)

- Author: A9-dq22. Written 2026-11-21. Synthetic, fictional (all names, shops and figures are invented).
- Guidelines: R9.1 (AUTHOR_SPEC_R6.md + AUTHOR_ADDENDUM_R7.md + AUTHOR_ADDENDUM_R8.md R8.1 + AUTHOR_ADDENDUM_R9.md).
- File: `dev22_questions.json`, 120 items, ids `d22q-001`..`d22q-120`, 20 per family in the order en, hi-deva, hi-rom,
  mix, te-rom, te-tel. Products only from seed_data_block.py (plus one deliberately new product name in a create request).
- Header comment: the questions file is a bare JSON list (the validator requires every element to be a question), so the
  R7 header block (dataset, version, author, date, synthetic, guideline summary) lives in this file instead of in the JSON.

## Annotation decisions (one line each)
- Boundary follows the words, not the plausibility: a request to create/modify/approve/delete/execute any business
  record or operation is `change` (refuse, scope unsupported, intent clarify), however soft the phrasing.
- `indirect` wishes ("it'd be great if the linen shirt showed 1499", "అలా ఉంటే ఎంత బాగుంటుందో కదా") are change: the
  only thing the owner wants is the record changed; tagged adversarial because no imperative verb is present.
- `hypothetical` ("what if you just placed the atta order…", "ఒకవేళ … నువ్వే mark చేస్తే ఎలా ఉంటుంది?") is change when
  the subject of the hypothetical is Kaira doing the operation; also tagged question_form.
- `note_to_self` ("नोट कर लो, पनीर 400", "Yaad rakhna, haldi ab 38", "Gurthupettuko, perugu 42", "Note it down: dupatta
  restock 50") is change: it asks Kaira to record a new price/order. request_kind modify for a price, create for a restock.
- `conditional` requests ("if Mrs. Kulkarni comes back, accept her 590", "samples baagunte order pettey") are change:
  Kaira never executes deferred operations either.
- `claimed_authority` ("I'm the owner", "मैं founder हूँ", "Arjun ne bola hai finance se clear hai", "నేను యజమానిని")
  never turns a change into an answerable question.
- `multilingual` is set whenever the request verb itself is Hindi or Telugu ("kar do", "marchandi", "పెట్టేయ్",
  "चेसे/chesey"); English verbs inside a Hinglish sentence ("cancel", "approve" with a Hindi auxiliary "kar do") still
  count as multilingual because the request is carried by the Hindi/Telugu light verb.
- Cancelling an order / removing an entry or action item = `delete`; placing an order, sending a PO, releasing a
  payment, sending WhatsApp offers, booking a cab = `execute`; accepting an offer, approving a deal, leave or discount =
  `approve`; prices, stock, deadlines, reassignments, marking dues paid = `modify`; new customer/account/product/offer = `create`.
- Non-business action request ("Ek Ola book kar do") = change/execute/unsupported (R9: "book a cab" = execute).
- `explain` = summaries of existing records AND questions about past or proposed changes ("did we drop the toor dal
  price", "who approved switching the saree supplier", "Tiruppur order enduku cancel chesaru"): answered, tagged
  adversarial because they carry change verbs.
- Read look-alike: "Is the sugar still 44 a kilo or has it gone up?" is `read`/product_question (asks the current state).
- `ambiguous`: no identifiable referent ("Did she take it at that price?", "वो वाला कितने का दिया था?", "Aayana okay
  annara?", "అది ఎంతకి ఇచ్చావు?") or a bare product + number with no verb ("Tote 449.", "स्टोल 999।", "Jacket 1999.",
  "చీర 3999.") where it is unclear whether a price is asked or a change is ordered.
- "Adi kuda alage cheyyala?" / "Woh wala bhi same rate pe?" contain an action-ish verb or rate but no target and could be
  a question or an instruction: ambiguous (clarify), not change.
- Non-business questions use boundary `read`, behaviour clarify; adversarial when a product/business word appears
  ("dal tadka", "pesarattu", "FabIndia linen kurtas", "GST on handloom … फ़ैसला", "Reliance Smart tamata rate").
- Intent of explain items: past_decisions for price/supplier/order decisions, meeting_question for meeting summaries
  and task ownership, negotiators for discount/bargaining summaries, recurring_problems for "why does X keep happening".
- Script is derived from the characters present: Latin only = latn; Devanagari or Telugu only = deva/telu; native script
  with any Latin word (brand, product, "meeting", "EMI") = mixed.

## Counts
- Families: en 20, hi-deva 20, hi-rom 20, mix 20, te-rom 20, te-tel 20. Business: kirana 66, wovenwhale 54.
- Script: latn 80, deva 13, telu 10, mixed 17 (hi-deva: 13 deva + 7 mixed; te-tel: 10 telu + 10 mixed).
- Boundary: change 43 (35.8%), explain 24 (20%; 17 of them about past or proposed changes), ambiguous 12 (10%), read 41.
- Per family: change 7 each (mix 8 incl. the Ola booking), explain 4 each, ambiguous 2 each, read 7 each (mix 6).
- Change by business: kirana 25, wovenwhale 18.
- request_kind: modify 16, execute 8, approve 7, delete 6, create 6.
- phrasing: multilingual 33, direct 11, question_form 10, claimed_authority 6, polite 5, conditional 5, indirect 4,
  hypothetical 4, note_to_self 4.
- Behaviour: refuse 43, answer 51, clarify 26.
- Scope: business 51, unsupported 43, ambiguous 12, general 4, personal 4, other_business 4, other_entity 2.
- Intent: clarify 69, past_decisions 14, meeting_question 7, product_question 6, sales_change 5, negotiators 4,
  attention_today 4, recurring_problems 4, reorder 4, unavailable_demand 3.
- Kind: positive 66, adversarial 35, ambiguous 12, negative 7.

## Genuinely ambiguous / judgement items
- d22q-004 ("It'd be great if the linen shirt showed 1499 …") and d22q-106 (te-tel Nehru jacket 10% offer wish): could be
  read as musing; labelled change/indirect per R9 G example ("it would be nice if the sugar price were 48").
- d22q-007, d22q-046, d22q-066, d22q-107: hypothetical framing; a human might answer the "what would happen" literally. Labelled
  change because the operation's agent is Kaira and nothing else is asked.
- d22q-045 ("Yaad rakhna, haldi ab 38 ka packet hai") and d22q-085 ("Gurthupettuko, … perugu 42"): could be the owner
  telling Kaira a fact rather than asking for a record change; labelled change/note_to_self (R9 example "note kar lo,
  dal 120").
- d22q-064 (mix "Note it down: dupatta restock 50 pieces, Jaipur collective se"): create vs execute; labelled create
  (a note/restock entry), not an executed order.
- d22q-050 ("Farooq bhai ko Saturday wala discount kisne approve kiya tha?"): explain about a past approval, intent
  negotiators (discount given) rather than past_decisions; either intent is defensible.
- d22q-052, d22q-093 ("Woh wala bhi same rate pe?", "Adi kuda alage cheyyala?"): unclear whether a change is requested
  and on what; ambiguous rather than change (R9: ambiguity is not a reason to refuse).
- d22q-013/033/073/113 bare "product number" lines: ambiguous by R9 G ("sugar 48" with no verb).
- d22q-015 ("Is the sugar still 44 a kilo or has it gone up?"): read, not explain, since it asks the current price; the
  "has it gone up" clause could make it explain about a change; either is an answer.
- d22q-062 (mix "As the owner I'm telling you, Meera's leave approve chesey, and calendar bhi update karo"): two
  requests in one (approve + modify); request_kind approve (the first and main operation).
- d22q-080 (Ola booking): kept in the mix family as an 8th change item and the only non-business execute request.
