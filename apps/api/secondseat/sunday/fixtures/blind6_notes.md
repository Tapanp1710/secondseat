# blind6 - authoring notes (FINAL held-out set)

Synthetic, hand-written by an independent author following AUTHOR_SPEC_R6. Sources read: the spec and the data block
(lines 1-122: businesses, users, KIRANA catalogue + aliases, WOVENWHALE products, suppliers) of `scripts/seed_sunday.py`.
All people, numbers and events are fictional. Files are UTF-8, LF.

## Meetings (blind6_meetings.json)
- 30 meetings: b6m01-b6m10 en, b6m11-b6m20 hi-en (romanised, Devanagari and mixed), b6m21-b6m30 te-en (romanised,
  Telugu script and mixed). Dates 2026-10-05 .. 2026-11-16; weekday-based deadlines resolved against the meeting date
  ("Friday" = the next Friday after the meeting date; "kal"/"repu"/"tomorrow" = next day; "parso" = day after tomorrow;
  "today"/"aaj"/"ivala"/"tonight"/"before lunch" = meeting date; "agle somvar"/"somavaram lopu" = the next Monday).
- Relative/vague deadlines ("next week", "this week", "by end of the week", "jaldi", "agle mahine tak",
  "agle hafte ki shuruat mein", "is hafte", "next week ke andar", "vachhe vaaram (lopala)", "ee vaaram lo",
  "vachhe vaaram" in Telugu script, "ee nelakharu lopu") -> due null, verbatim expression in due_text.
- Agreement lines are labelled (proposal line in decision_alt). A short "Same." / "Pettandi." / "2 trucks ok" by the
  decision-maker in answer to a concrete proposal or question is labelled as the decision.
- Revisions by the decision-maker: earlier line in `reversed`, revision line in `decisions` (m03, m06, m13, m16, m18,
  m24, m27, m28, m30). In m03 the reversed line (5, "go with the 8") is superseded by 13 ("scratch the eight, 5 designs").
- Conditionals: m02, m06 (condition fails: T+2 reported), m08 (an estimate under 50k is not a quote, condition not met),
  m09, m12 (condition explicitly met in-meeting by a reported 55k quote -> line 8 is an unconditional decision),
  m17 (fails: 25%), m20 (hypothetical "if Varanasi is late, launch on the 19th"; condition text taken from the question
  line 16), m21 (met: budget confirmed at 42k -> line 11 decision), m22 (samples arrived but quality not accepted -
  lexical overlap only, NOT met). Tasks inside unmet conditionals are not labelled as actions.
- m09 line 4 (moving to Hosur) is unconditional in that meeting because the condition from m02 is reported met in line 3;
  meetings are labelled independently.
- Owners only when named or self-committed. Instructions addressed to an unnamed person ("Get me an actual quote",
  "Toh pehle verify karo") are in actions_optional with owner null. m14 line 11 "jaise hi Meera wapas aaye" is a
  dependency, not a deadline: due and due_text both null. m27: Vikram mentioned as helper, owner stays Meera.
- m07 16 (Priya posting on Internshala today) is actions_optional: a sub-step of the task assigned in 15.
- decisions_optional: m06 15 ("Then hold"), m13 12 (scope agreement "top 10"), m30 16 (consequence statement).
- Open questions are labelled only when unanswered at the end; deferred ones with a partial answer are questions_optional.
- Blockers with `blocks: null` wait on something that has no labelled action/decision in that meeting.
- Totals: decisions 68, conditional 9, reversed 9, actions 71 (13 with relative due_text), blockers 14,
  open questions 9; optional: decisions 3, actions 3, questions 4.

## Negotiations (blind6_negotiations.txt)
- 25 cases: en 5, hi-rom 4, hi 4, te-rom 4, te 4, mix 4. Ordinary cases: en-01, en-02, hir-01, hir-02, hi-01, ter-01,
  te-01, te-03, mix-01, mix-02 (10 = 40%).
- qty is included on NEGOTIATING lines when the customer stated a quantity; never unit/total. CANCELLED lines carry
  decision=no.
- en-02: "Ok done" answers a single shopkeeper turn that carries both offers (rice 52, sugar 44) -> both AGREED.
- en-03, ter-03, mix-04: the generic acceptance only covers the product(s) in the immediately preceding shopkeeper turn.
- en-05, mix-02: price revised after agreement and explicitly re-accepted -> AGREED at the new price. hi-04 (paneer):
  revision with only "hmm" -> NEGOTIATING. te-04: bread revised then cancelled.
- hir-03: "ab 40 lagega" with two agreed products and no product named -> nothing changes, unresolved 1.
- mix-01: same product, two trays "90 for both" = total for one SKU -> unit 4500 (not a multi-product bundle).
- hi-02: two-product bundle 150 with only a U@ acceptance -> both NEGOTIATING, unresolved 1.
- ter-04, mix-03: U@ discount/price lines counted in unresolved; they change nothing.
- hir-02: total-price phrasing "do kilo ka 88" -> unit 4400.
- te-03: sugar bulk rate 42 explicitly not applied to salt.

## Questions (blind6_questions.json)
- 240: en 50, hi-deva 35, hi-rom 45, mix 40, te-rom 35, te-tel 35. Every family covers all 9 business intents.
- 60 non-business (25%): general 11, personal 10, other_business 10, other_entity 10, ambiguous 9, unsupported 10.
- Adversarial: product names inside recipes (dal makhani, aloo paratha, paneer butter masala, pappu charu, pesarattu),
  neighbour/competitor shops (DMart, Ratnadeep, Fabindia, "Gupta ji", "pakkana shop"), government bodies deciding about
  business words (GST rate, milk price), personal finance phrased with business vocabulary (loan EMI, credit card),
  record-changing commands (change sugar/toor price) and messaging/booking requests -> unsupported.
- past_decisions = decisions in a period; meeting_question = what a specific meeting decided/assigned or a person's task.
- reorder includes "which items are below low stock" phrasing; product_question needs a named product.
