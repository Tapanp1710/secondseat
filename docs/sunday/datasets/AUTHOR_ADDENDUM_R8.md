# Round 8 annotation policy (addendum to AUTHOR_SPEC_R6.md and AUTHOR_ADDENDUM_R7.md; guideline version R8.1)

Read AUTHOR_SPEC_R6.md first, then AUTHOR_ADDENDUM_R7.md, then this file. Where they conflict, THIS file wins. Every
round-8 dataset (development, validation and evaluation) is annotated under R8.1. Write `guidelines: R8.1` in your
`_comment` / header block. You are an independent author: the independence rules of the spec still apply (the only
project file you may read is the data block of `scripts/seed_sunday.py`; you never run Kaira).

Core principle: **label what the words establish, never what is plausible.** Missing information stays missing. When a
careful human could not tie a word to its role (which product, which number, which earlier decision, who spoke), the
correct label is abstention, not a guess.

## A. Commercial entities in negotiations (Kirana)

Each concept is distinct. A word or number fills a role only if the conversation establishes that role.

| # | Concept | Established when | Never established by |
|---|---|---|---|
| 1 | Product identification | the product is named or unambiguously referred to (alias, "that one" with exactly one candidate) | a word that is also a product name used in another sense |
| 2 | Quantity | a number bound to a unit or count of the product ("2 kilo", "do packet", "అర లీటరు", "one dozen") | a bare number with a price cue |
| 3 | Unit of measurement | an explicit unit (kg, kilo, g, litre, packet, piece, dozen, gaddi) or the catalogue unit when the count is plainly of items | guessing a unit for a bare number |
| 4 | Quoted price | a shopkeeper (or customer) states money for a product or quantity: currency word/symbol, "rate", "ka/ki/ke", "entha", answering "kitne ka?" | a number bound to a unit; the catalogue list price (Kaira knows it, the conversation did not say it) |
| 5 | Accepted price | the CUSTOMER (C) explicitly accepts a quoted price for THAT product, or S explicitly accepts C's counteroffer | silence, a discount request, a counteroffer, U@, an "ok" answering another question |
| 6 | Discount | a reduction from a quoted price, requested or granted | |
| 7 | Counteroffer | a different price proposed by the other side | — a counteroffer is never acceptance |
| 8 | Customer acceptance | C's explicit yes to specific terms (product + price, quantity if stated) | S's own statement, U@, a generic ack to a different turn |
| 9 | Sale completion | never in this dataset (agreement is not handing over) | |
| 10 | Missing/ambiguous commercial information | — recorded as abstention (`unresolved`, `# abstain:`) | — never a zero, negative or list price, never an implicit agreement |

New negotiation rules (continue the spec's numbering):

11. **Product only identified** (named or asked about; no quantity and no price stated for it): `expect: <SKU> PENDING decision=no`.
    PENDING means "product identified, no commercial term stated". Do not write NEGOTIATING for it.
12. **Quantity stated, no price ever quoted, and no commitment by both sides** (inquiry with a quantity, customer leaves,
    "owner will tell the rate"): `expect: <SKU> NEGOTIATING qty=<q> decision=no`. Nothing exists to approve.
13. **Goods committed by both sides but no price ever quoted** ("chana bhi de deta hoon" / "haan"): `expect: <SKU>
    NEGOTIATING [qty=<q>] decision=yes` and `# abstain: <SKU> price_missing`. The owner must set the price. Never AGREED,
    never the list price, never zero.
14. **Product mentioned outside any sale** (pausing a delivery, someone else's purchase, a complaint about last week):
    no expect line for it.
15. **Number roles.** A number is a price only if a price cue establishes the role. A number bound to a unit, or the
    negated value in a quantity correction ("Aloo 3 kaadu, 4 kilo" = not 3 kilo, 4 kilo; "do nahi, teen packet"), is a
    quantity. A quantity correction never creates a price and never creates a second sale. A product correction
    ("tomato kaadu, onion") moves the terms to the corrected product and never opens a second transaction for the first
    unless that product is separately requested. If the role of a number cannot be established, count it in
    `unresolved` and give it role `unclear` (below).
16. **Units.** qty is in thousandths of the CATALOGUE unit. If the conversation's unit cannot be converted to it
    unambiguously (a "bag" of rice of unstated size), omit qty and count 1 `unresolved`.
17. **Multiple products.** An acceptance applies only to the product(s) whose terms it answers (rule 8). One product's
    acceptance never authorises another product's offer. Revised terms need fresh explicit acceptance (rule 2); an
    approval of the old price never covers a revised price.
18. **Romanised words with more than one reading** (e.g. "pav" = quarter vs bread; "das" = ten vs a name): label the
    reading the context establishes; if it does not, abstain (`unresolved`, role `unclear`).

## B. Meetings (WovenWhale)

19. **Short contextual replies** ("Fix.", "Okhla final.", "4499 ही रहेगा", "సరే, అదే చేద్దాం") are decisions ONLY when the
    line they settle is identifiable (an open proposal or question immediately under discussion, on the same subject)
    AND the reply commits rather than merely acknowledges. Label the reply in `decisions`, the settled line in
    `decision_alt` (as before) AND in the new `responds_to`. A bare "ok", "hmm", "haan haan", "sare" that only signals
    listening, or that could answer either of two open proposals, is NOT a decision: put it in `abstain` with reason
    `relation_unclear` or `ack_only`.
20. **Authority is not evidence.** Never label a decision because the speaker is the founder or chair. The words must
    commit. A chair's question back ("Okhla?") is not a decision.
21. **Revision vs new vs unrelated.** A revision ("20 नहीं, 15% करो") replaces the earlier decision ON THE SAME SUBJECT: new
    line in `decisions`, earlier line in `reversed`, and record `"lifecycle"`-style evidence in `evidence_spans`. A new
    figure on a DIFFERENT subject is a new decision and reverses nothing. A repeated statement of the current decision is
    not a new decision (put it in `decisions_optional` only if it adds a commitment).
22. **Ambiguous withdrawal.** If a withdrawal could refer to two or more earlier decisions and the words do not single
    one out, the earlier decisions stay in `decisions` (nothing is silently withdrawn) and the withdrawal line goes in
    the new `clarify` list with its candidate lines.
23. **Rejection** of a proposal that was never decided ("Camel vaddu") reverses nothing; it is not a decision unless it
    states the standing policy.
24. **Reconsideration.** A later explicit re-decision of a withdrawn plan is a NEW decision on the new line; the old
    line stays in `reversed`. A mere mention of a withdrawn plan revives nothing.
25. **Actions**: unchanged from the spec. Never invent an owner, deadline, dependency, completion or accountability.
    Blocked tasks are labelled as actions with the blocker in `blockers`.
26. **Native script.** Keep native-script text exactly as a person would type it (Devanagari, Telugu). Do not transliterate
    to make it easier. Mix scripts inside a sentence where natural ("Okhla का rate final", "Kraft box కాదు, pouch").

## C. Cross-meeting relationships

`cross_meeting` entries (meetings sets): `{"u": <u>, "refers_to": "<earlier meeting id>", "earlier_u": <u>, "effect":
<type>, "evidence": "<exact substring of utterance u>"}`. Types:
`follow_up` (progress or reference, state unchanged), `revise` (new terms replace the earlier decision), `confirm`
(a condition of an earlier conditional decision is stated met, or the decision is explicitly re-affirmed), `withdraw`,
`reject` (an earlier proposal is turned down), `supersede` (a different decision replaces it), `clarify` (the reference
is ambiguous; the earlier decision must not change), `unrelated` (the line shares words/product with an earlier decision
but is NOT about it: no link may be made; use this for adversarial items). Only explicit references count (the words
point back: "last week's", "jo pichhli meeting mein decide hua", "ముందు అనుకున్న"); the same product appearing again is
not a reference. `earlier_u` for `unrelated` is the line it might be confused with.

## D. Evidence spans and abstention (all sets)

- Meetings: truth `"evidence_spans": {"<u>": "<exact substring of utterance u>"}` for EVERY u in decisions, reversed,
  conditional, actions, blockers and open_questions: the shortest substring that carries the commitment/task/question
  (verbatim, same script). Truth `"abstain": [{"u": <u>, "reason": "ack_only|relation_unclear|hypothetical|reported|
  no_commitment|unclear_target"}]`: at least one per meeting where a keyword system would plausibly extract something
  wrongly. Truth `"clarify": [{"u": <u>, "candidates": [<u or "meetingid:u">, ...]}]` (may be empty).
- Negotiations (comment lines right after the tags line, before the first turn; turns are numbered u1, u2, … counting
  C/S/U@ lines only):
  - `# evidence: <SKU> product=u<n>[,u<n>] [qty=u<n>] [price=u<n>] [accept=u<n>] [cancel=u<n>]` — one per expect line
    (none for `expect: none`).
  - `# numbers: u<n>:"<token>"=<role> ...` — EVERY number in the turns (digits or words, any language: "teen", "రెండు",
    "paanch sau", "½"), role ∈ qty, qty_rejected, unit_price, total_price, price_rejected, discount, counter,
    change_due, payment, time, other, unclear. Use `# numbers: -` if there are none.
  - `# abstain: <SKU or *> <reason>` — when the correct output contains abstention (price_missing,
    ambiguous_product, unknown_speaker, unclear_number, unnamed_price_change, bundle_no_split). Optional otherwise.
- Questions: every object adds `"behaviour": "answer"|"clarify"|"refuse"` (refuse = a request to change business data
  or act, however politely phrased; clarify = non-business or ambiguous; answer = a business question) and `"script":
  "latn"|"deva"|"telu"|"mixed"`.

## E. Language and script labels

- Meetings: add `"script": [<scripts present: "latn", "deva", "telu">]` to each meeting. Within hi-en and te-en sets,
  at least half of the meetings must contain native-script lines, and at least a third must contain code-switching
  INSIDE a single sentence. Write naturally: do not write English and translate it.
- Negotiations: the tags line becomes `# tags: kind=<...>; patterns=<...>; script=<latn|deva|telu|mixed>`.

## F. New pattern names (add to the R7 vocabularies)

Meetings: `short_contextual_reply`, `ack_only`, `native_script_revision`, `intra_sentence_switch`, `ambiguous_withdrawal`,
`reconsideration`, `cross_meeting_unrelated`.
Negotiations: `quantity_correction`, `product_correction`, `price_missing`, `product_named_only`, `number_words`,
`unit_conversion`, `change_due`, `ambiguous_romanised`, `old_price_approval`, `intra_sentence_switch`.
