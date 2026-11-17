# blind4: conventions and expectations the formats cannot fully express

Written blind: no code under `apps/`, no tests, no extraction/routing/cue docs, no `*_blind.*`/holdout/dev fixtures were
read. Formats were learned from the blind3 headers, notes, first examples and distinct label values only. All
conversations are new; none is a rewrite of a blind3 item.

## Meetings (blind4_meetings.json)

* Schema identical to blind3: `truth` holds `decisions`, `reversed`, `actions`, `actions_optional`, `open_questions`,
  `questions_optional`; `decision_alt` and `hard_negatives` sit at meeting level. `lang` uses blind3's codes:
  `en` (5), `hi-en` (8: five Hinglish + three mostly Devanagari b4m11-13), `te-en` (7: four romanised Telugu b4m14-17 +
  three Telugu script with English words b4m18-20). That's fewer English meetings than blind3 (10) and more Indic ones.
* **Conditional agreements are decisions** when the decision-maker commits to a course of action that depends on a
  condition (b4m05 u3 "thirty days, but only if they lock the price", b4m08 u7 "pattern pass hua toh 250", b4m17 u3
  "isdam, kani ... unte ne"). Conditional *proposals* (b4m05 u2, b4m08 u6) and hypotheticals that nobody commits to
  ("Imagine if...", "agar Rohit hota toh...") are not decisions. A scorer that drops conditional decisions will lose 3.
* **Agreement** is labelled at the agreement utterance, with `decision_alt` pointing to the proposal. This includes
  agreement to *reported* speech (b4m01 u5 "Fine, add the Nehru jackets" after "Rohit was saying we should...", alt 4;
  b4m18 u8 "సరే, ఈమెయిల్ కూడా పంపుదాం" after the reported suggestion, alt 7). The reported speech itself is a hard negative.
* **Agreement with modified terms** (b4m06 u4 "sarees ko chhod ke", b4m13 u4 "दो लाख नहीं, पौने दो लाख") is a decision
  at the modifying utterance, alt to the proposal.
* **Withdrawal without replacement** (b4m08 u4 "order abhi cancel, mat bhejo") goes into `reversed` for the earlier
  decision and is not itself a decision. **Withdrawal/correction with a replacement or keep-old** (b4m03 u5, b4m04 u8,
  b4m12 u5, b4m16 u4, b4m19 u4) is a decision and the old one is `reversed`. b4m04 u8 only removes part of u6 (the post,
  keeping the story); I label u6 reversed and u8 as the decision.
* **Rejection without replacement** (b4m16 u6 "Adi vaddu", b4m18 u5 "వద్దు, జాకెట్ స్టాక్ తక్కువ") is not a decision.
  Rejection that states what *will* happen (b4m02 u3 "No, free returns stay. But we'll add...", b4m09 u3 "Band nahi
  karenge, lekin ₹49 fee", b4m14 u8 "Ledu, sarees kuda pettali") is a decision.
* **Negative commitment** b4m13 u8 ("कॉन्ट्रैक्ट हम रिन्यू नहीं करेंगे", a firm "we will not renew") is a decision;
  contrast with deferrals ("उस पर अभी कुछ तय नहीं करेंगे", "Let's park", "Chuddam ... decide cheddam"), which are not.
* **Answer-to-question decisions**: b4m06 u6 ("Agle Friday se") and b4m11 u5 ("899 रखेंगे") decide something the previous
  question asked. b4m11 u5 has alt 4 because the question offered the options; b4m06 u6 has no alt (u5 offers nothing).
  The answered question is `questions_optional`.
* **Actions**: owner and due only when stated. Self-commitments ("I'll ...", "nenu ... chestanu") own the speaker; vocative
  imperatives ("Meera, please send...", "Rohit, Monday tak...") own the addressee. b4m06 u9 ("banner Thursday tak live
  hona chahiye") is an action with owner null and a due date. b4m18 u8 is both a decision and an action (Kabir, no due).
  Bare acknowledgements ("Sure.", "Ji, le aaunga.") are `actions_optional`. b4m12 u4 (Rohit will visit Bhiwandi tomorrow)
  is made moot by u5, so it is `actions_optional`.
* **Due dates** resolved from the meeting date: weekday = next such day; "tomorrow"/"kal" (future verb)/"repu" = +1;
  "tonight"/"aaj shaam"/"ee roju"/"ఈ రోజే" = same day; "the 3rd", "ఇరవై ఐదు" etc. = that day of the current month.
* `open_questions` are questions nobody answers or that are explicitly left for later; questions answered within the
  meeting are `questions_optional`. b4m20 u8 (party after the audit?) is a joke question, `questions_optional`.

## Negotiations (blind4_negotiations.txt)

* `lang` codes follow blind3's: en, hi-rom, hi (Devanagari), te-rom, te (Telugu script), mix. Counts: en 6, hi-rom 4,
  hi 4, te-rom 4, te 4, mix 3. About half are ordinary (list price accepted or a simple counter that settles).
* **Unagreed quote at end** (b4-en-04, b4-hd-03, b4-cs-03): NEGOTIATING decision=yes, no unit. b4-hd-03 ends with "सोचता
  हूँ, बाद में आता हूँ" (I'll think and come back). I treat this as *not* a refusal, so it stays NEGOTIATING. If the team
  treats "come back later" as leaving, it would be CANCELLED; I think NEGOTIATING is the correct business reading.
* **Revision after agreement**: re-accepted -> AGREED at new price, one transaction (b4-hd-02 bare "रुको, अब 42" with a
  single product; b4-cs-02 named "mustard oil 175"). Not re-accepted -> NEGOTIATING (b4-hi-03 named "lal mirch 50" with
  turmeric still AGREED; b4-tr-03 "120" with a single product). Only one transaction per product in every case.
* **Bare "wait, X now" with two products** (b4-en-05 onions 45 / potatoes 40, "50 now"; b4-tr-04 bread 45 / eggs 48,
  "ippudu 50"): earlier agreements stand at the original prices plus `unresolved: 1`. 50 is plausible for both products
  in each case on purpose.
* **Bundles** (b4-en-06 bread+2 milk for 105; b4-ts-02 soap+detergent for 140): NEGOTIATING decision=yes, no qty.
* **Declines**: b4-en-03 ("leave the ghee"), b4-hi-04 ("basmati rehne do"), b4-tr-02 ("nune vaddu") are partial: the
  declined product is CANCELLED, the other AGREED. b4-hi-02 ("Rehne do phir") and b4-ts-03 ("అయితే వద్దు") cancel the
  only product. CANCELLED lines carry no attributes.
* **Unknown speakers**: b4-en-06 U@0.5 "okay fine" (the customer then accepts anyway), b4-hd-04 U@0.3 "30 में दो" (a
  counter nobody answers; the customer accepts the shop's prices), b4-ts-04 U@0.3 "నాకు కూడా ఒకటి" (me too: must NOT
  double the tea quantity, qty stays 1000), b4-cs-02 U@0.5 "India 3 wickets down" (cricket, not a price or quantity).
  No `maxconf` is asserted because no outcome depends on the unknown speaker.
* Per-unit conversion: half-kilo/quarter-kilo quotes are expressed per catalogue unit (b4-en-04 not agreed; b4-hd-01
  ginger 80 for 500 g -> unit 16000; b4-hd-04 chilli 40 for 500 g -> unit 8000). Totals on multi-kilo counters are converted
  to per-kg (b4-hi-01 ₹85 for 2 kg -> 4250; b4-tr-01 ₹290 for 2 kg -> 14500; b4-ts-01 ₹110 for 2 kg -> 5500).
  b4-hi-04 "52" is per kilo (5 kg -> 26000 total).

## Questions (blind4_questions.json)

* 160 questions, per-family counts identical to blind3 (en 20, hi-deva 30, hi-rom 30, mix 20, te-rom 30, te-tel 30), only
  blind3 intents. Intent totals: clarify 22, sales_change 16, past_decisions 16, recurring_problems 16, product_question
  16, unavailable_demand 15, reorder 15, attention_today 15, meeting_question 15, negotiators 14. The per-intent split is
  not identical to blind3 (more `clarify`, fewer `product_question`), because the brief asked for ~10% off-topic questions
  in addition to ambiguous references.
* `clarify` (22) = 16 off-topic/general (weather, cricket/IPL, GST/PAN, petrol price, RBI governor, history, astronomy) +
  6 ambiguous references with no referent ("Did that one come in or not?", "उसका पैसा आया या नहीं?", "Uska kya karna hai
  ab?", "Usne paise diye ki nahi", "Adi vachinda leda?", "అతను ఇంకా రాలేదా?"). As in blind3, mapping clarify -> unknown is
  reasonable.
* Boundaries I applied: a question that names a meeting ("in Monday's meeting", "మీటింగ్ లో") is `meeting_question` even
  when it asks what was decided; "what did we decide/settle on X" without a meeting reference is `past_decisions`
  (kirana: a price fixed with customers/supplier; WovenWhale: the decision log). "Which item runs out every week/month"
  is `recurring_problems`, not `reorder`. "How much have we sold today/yesterday" is `sales_change`. "How much milk/curd
  should I order for tomorrow" and "how long will atta and rice last, do I need to order" are `reorder`. "Who did I give
  the biggest reductions to" / "on which customer did I give up the most money" are `negotiators`.
* `english` is filled for every item (for en it repeats the question).
