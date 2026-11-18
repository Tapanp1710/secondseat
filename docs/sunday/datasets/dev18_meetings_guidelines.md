# dev18 v1 meetings: annotation guidelines

Author A7-dm18, written 2026-11-19. Synthetic, fictional. File: `dev18_meetings.json` (ids `d18-m01`..`d18-m30`, WovenWhale,
2026-08-04 to 2026-11-12, in date order). Rules: AUTHOR_SPEC_R6.md section 1 and AUTHOR_ADDENDUM_R7.md.

## Decisions on borderline patterns (one line each)
- Agreement to a proposal: label the agreement line, proposal in `decision_alt` (also for optional decisions).
- A founder's synthesis of a proposal with changes (m14 u5) is a decision with no `decision_alt`.
- A rejection that states the standing policy ("4499 ही रहेगा", "Keep 449 for two weeks") is a decision; a bare rejection ("Camel vaddu", "Sarees nahi", "No. Same answer as before") is not.
- Hedged agreement to a concrete proposal ("haan, dekhte hain, shayad", "Yeah... probably", "Hmm, sare, chuddam", "Ok, ok", "Sure, list it") goes to `decisions_optional`.
- "Sare, chuddam" / "park it" / "alochiddam" with no concrete proposal on the table is not a decision.
- Restating a decision for a latecomer or as a clarification (m01 u11, m11 u10, m25 u10) is not a new decision.
- Two decisions in one utterance (m01 u6 band collar + launch date) are one labelled utterance.
- An utterance can be both a decision and an action (m19 u10: delay email + 10% voucher).
- Revision within a meeting: new line in `decisions`, old line in `reversed`; this includes "keep current X" later changed (m15 u1).
- Flip-flop (m28): pause → don't pause → "final answer: pause"; first two go to `reversed`, last one is the decision (explicit_redecision).
- Withdrawal with a new policy in the same line (m07 u8, m19 u8, m26 u5) is the current decision.
- Conditional: only in `conditional`, condition copied verbatim; a line that shares words with the condition but concerns another product/supplier (m12 u6, m22 u4) does not meet it.
- Condition met in the same meeting (m12 u10-u11): the confirming line (u11) is the decision; the conditional line stays in `conditional`.
- Condition met in a LATER meeting (m27 → m30): the later meeting labels its own confirmation as a decision and records `cross_meeting` effect `confirm`.
- Cross-meeting withdrawal/revision: nothing in `reversed`; the line goes in `cross_meeting`; a new current policy stated in this meeting is a decision (m11 u5, m17 u4, m30 u10).
- A cross-meeting reaffirmation that adds a new commitment ("1.5 lakh ही रहेगा, बढ़ाना नहीं है", m23 u2) is a decision plus `confirm`; a pure restatement (m11 u10) is `confirm` only.
- Owner: only the named addressee or the self-committing speaker; "koi/somebody/evaraina/किसी को" → owner null; an unnamed "dekh lo" to the previous speaker → `actions_optional`, owner null.
- An offer by a person ("I can get their numbers") approved by the founder is an action owned by the offerer, labelled on the offer line.
- Due: weekday → next such day strictly after the meeting date (a "Thursday" said on a Thursday = 7 days later); kal/repu/tomorrow → next day; aaj/today/ippude/ఈ రోజు/tonight → meeting date.
- Vague: "next week", "agle hafte tak", "ee week lo", "ఈ వారం లోపల", "is hafte", "इस हफ्ते", "by end of the week", "जल्दी", "दो दिन", "eppudu kudirithe appudu", recurring "हर Monday" → `due` null, `due_text` set.
- "from this week" (start time, not a deadline) → no due and no due_text (m03 u5).
- Tasks of a withdrawn decision are not actions (m07 u4, m19 u3).
- Blocked action: action labelled normally, blocker line in `blockers` with `blocks`; a blocker on something that is not a labelled action/decision has `blocks: null` (m19 u12, m29 u12, m30 u5).
- A dependency-gated action ("the moment you get the numbers, update the chart", m16 u8) is an action with blockers, not a conditional.
- Open question: still unanswered at end; a deferral ("let me think", "Next meeting lo cheptha") leaves it open; a borderline deferral to data (m20 u12) → `questions_optional`.
- Meeting logistics ("cancel Friday's sync", "cancel that meeting", "Evening sync") are never decisions; "withdraw" of cash and "cancel" of customer orders are status.

## Counts (from validate_r7.py, ERRORS 0)
- Meetings 30; languages: en 10, hi-en 10 (Devanagari-heavy: m05, m11, m17, m23, m29; romanised: m02, m08, m14, m20, m26), te-en 10 (Telugu script: m03, m09, m15, m21, m27; romanised: m06, m12, m18, m24, m30).
- Labels: decisions 37, decisions_optional 7, reversed 10, conditional 7, actions 58 (14 with relative due_text), actions_optional 4, blockers 10, open_questions 9, cross_meeting entries 7 (5 meetings: m11, m17, m23, m28, m30).
- Kinds (multi-label): positive 24, negative 8, adversarial 12, ambiguous 6.
- Patterns: explicit_decision 23, implicit_agreement 11, suggestion 8, proposed_plan 2, rejected_proposal 7, withdrawal 5, revision 5, supersede 2, revival_risk 3, explicit_redecision 1, conditional 7, condition_met 2, clarification 7, unrelated_mention 7, action_owned 29, action_unowned 4, action_exact_deadline 22, action_vague_deadline 13, question_open 9, question_answered 13, blocker 9, dependency 6, reported_speech 5, hypothetical 5, cross_meeting_followup 5.
- Meetings with withdrawal/revision/supersede/revival: 12 of 30; with conditional or blocker: 13 of 30.

## Genuinely ambiguous items
- m08 u9 "Hmm... haan, dekhte hain, shayad" (notify-me button): hedge reads as yes or as maybe → decisions_optional.
- m13 u6 "Yeah... probably. Let's see how September closes" (flat October spend): agreement immediately conditioned on data → decisions_optional.
- m13 u10 "Somebody should chase the CA": a wish or an unowned task → actions_optional.
- m20 u11 "Woh Farhan ke saath dekh lo": addressed to Rakesh without naming him → actions_optional, owner null.
- m20 u12 sarees after the pilot: answered only with "we'll talk after the numbers" → questions_optional.
- m22 u10 "Sure, list it": approval of Farhan's offer may or may not be a business decision → decisions_optional.
- m24 u5 "Hmm, sare, chuddam" after the colour-correct suggestion, and u9 "Ok, ok" after Dhruv's 10-day window (u15-u16 then say it is not final) → both decisions_optional.
- m24 u12 "Cheyyochu, evaraina chudandi": permission more than assignment → actions_optional.
- m25 u6 "Small one for stoles. Big push for jackets": a spend direction or just commentary → decisions_optional.
- m28 u13 "Yes, post them organically" to Lakshmi's "Should I...": owner implied by her question, not named → actions_optional (owner Lakshmi).
- m29 u10 "Metres में" from finance answering a counting question: a choice or a fact → decisions_optional; u13-u14 repair task whose owner only says "ठीक है" → action, owner null.
- m05 u9 "कर दो Imran": the "दो दिन" duration comes from Imran's u8; recorded as due_text on the assignment line.
- m08 u6 "Thursday" said on a Thursday: taken as next Thursday (2026-09-03); "this Thursday" reading is impossible since the meeting is that day.
