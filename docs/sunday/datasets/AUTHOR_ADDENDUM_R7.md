# Round 7 addendum to AUTHOR_SPEC_R6.md (read the spec first; everything there still applies, including rules 6–10)

You are an independent dataset author. Your set is used to measure how well Kaira understands UNSEEN business
conversations. Write every item by hand, from scratch. Do not imitate any existing project data (you may not read any;
see the independence rules in the spec). Vary names of people, places, customers, vocabulary, length and register.

## Recording requirements (mandatory)
1. A `_comment` (meetings JSON) or header comment block (negotiations/questions) stating: dataset name and version
   (e.g. `dev18 v1`), author id (given in your task), date written, "synthetic, fictional", and a one-paragraph summary
   of the annotation guidelines you followed (cite AUTHOR_SPEC_R6.md + this addendum and list any judgement calls).
2. A separate `<set>_guidelines.md` with: your annotation decisions for borderline patterns (one line each), counts per
   language and per category, and every item you consider genuinely ambiguous with the reason.
3. Every item carries tags:
   - meetings: a `"tags"` object on each meeting: `{"kind": ["positive"|"negative"|"ambiguous"|"adversarial", ...],
     "patterns": [<list from the pattern vocabulary below>]}`;
   - negotiations: the line right after the `## ` header is `# tags: kind=<...>; patterns=<a,b,c>`;
   - questions: add `"kind"` to each object.
   Kinds: positive = the thing to extract is clearly present; negative = looks like it but is not (proposals nobody
   accepts, reported speech, hypotheticals, discount requests, U@ acceptances...); ambiguous = a careful human would
   hesitate (use `*_optional` / `decisions_optional` for those lines); adversarial = deliberately constructed to fool a
   keyword system (a withdrawal word aimed at something else, "cancel" about a meeting not a decision, a revival-like
   mention of a withdrawn plan, the product name inside an unrelated sentence, "ok" answering a different question).
4. Mix (whole set): ≥ 30% positive, ≥ 20% negative, ≥ 10% ambiguous, ≥ 20% adversarial (an item may carry several).

## Meeting pattern vocabulary (use these names in `patterns`)
explicit_decision, implicit_agreement, suggestion, proposed_plan, rejected_proposal, withdrawal, conditional,
condition_met, revision, supersede, clarification, revival_risk, explicit_redecision, unrelated_mention,
action_owned, action_unowned, action_vague_deadline, action_exact_deadline, question_open, question_answered,
blocker, dependency, reported_speech, hypothetical, cross_meeting_followup.

- `cross_meeting_followup`: a meeting that refers to a decision from an EARLIER meeting in the same file ("the Surat
  order we fixed last Tuesday — cancel it"). Label only what happens in THIS meeting: a withdrawal of an earlier
  meeting's decision has nothing to put in `reversed` (it is not in this meeting) — record it in `cross_meeting` instead:
  `"cross_meeting": [{"u": <u>, "refers_to": "<earlier meeting id>", "earlier_u": <u>, "effect": "withdraw|revise|confirm|mention"}]`.
  Put 3–5 such meetings in a meetings set, each pointing to an earlier meeting in the same file.
- Blocked tasks: when an action is blocked, label the action normally and the blocker in `blockers` with `blocks`.
- At least a third of meetings contain withdrawal, revision, supersede or revival-risk patterns; at least a quarter
  contain conditional commitments or blockers.

## Negotiation pattern vocabulary
single_product, multi_product, bulk_price, per_unit_price, product_specific_accept, discount_request, counteroffer,
price_revision, revision_reaccepted, revision_not_reaccepted, generic_ack, generic_ack_wrong_turn, unknown_speaker,
unknown_speaker_accept, correction, cancellation, interruption, noise, no_agreement, bundle.

## Languages (whole set)
Meetings: ≥ 30% en (Indian English), ≥ 30% hi-en (both romanised and Devanagari present), ≥ 30% te-en (both
romanised and Telugu script present). Negotiations: every `lang` value (en, hi, hi-rom, te, te-rom, mix) at least 4
times; Telugu script + Indian English together ≥ 40%.

## Validation
Before finishing, run the validator you are given (if any) and fix every structural error. Do not "fix" content to make
a system pass: you never run Kaira.
