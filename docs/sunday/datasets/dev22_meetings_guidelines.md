# dev22 v1, meetings part: annotation guidelines (author A9-dm22)

Written 2026-11-21. Synthetic and fictional: WovenWhale team members, places and figures are invented; products and
suppliers come from the seed data block. Guidelines: R9.1 (AUTHOR_SPEC_R6 + ADDENDUM_R7 + R8.1 + R9). File:
`dev22_meetings.json`, 30 meetings `d22m-m01` to `d22m-m30`, dated 2026-09-01 to 2026-11-02 (about 9 weeks, in file order).

## Annotation decisions (one line each)
- Decision: only words that commit. An agreement goes on the agreement line, with the proposal in `decision_alt`.
- Short contextual reply ("Fix. 60 pieces.", "4499 ही रहेगा", "Kukatpally final.", "Thirty is fine.", "15 ही लिखो", "500."): it is a decision only when it settles the single open proposal or question just before it. That line goes in `responds_to` and in `decision_alt`.
- A chair's question back ("60?"), "Hmm", "haan haan", "Okay.", "Noted.", "Sare", "Yeah": `abstain` with `ack_only` or `no_commitment`. These are never decisions or ownership.
- An acceptance line for a task that is already labelled ("Sare, nenu cheptha", "Done, Wednesday.", "हाँ, मैं मँगवा लूँगा") is `abstain ack_only`. The action stays on the assignment line, so the task is not counted twice.
- A plural or unnamed imperative ("cheyandi", "someone should", "किसी को") has owner null. Two exceptions: when a named person takes the task in the next line (m18 u11 to Ritika, m30 u9 to Meghana), and when the founder names the person.
- Owner participation only: the founder speaking or listing tasks never makes her the owner.
- Restatement: the first commitment is the decision. Summaries and confirmations that change nothing go in `abstain restatement`, including a bare "1699." that re-asserts an earlier decision (m19 u12).
- Conditional: listed in `conditional` with the condition copied verbatim. When a later line explicitly states the condition is met, it goes in the added list `truth.condition_met` = [{u, conditional_u}]. The line that then commits ("Then that's it…", "तो order पक्का") is a decision. Talking about the condition (an informal wash test, an unverified invoice GSM, "advance का status?") is not confirmation.
- Vague deadlines ("agle hafte tak", "अगले हफ्ते", "jaldi", "vachhe vaaram lopala", "త్వరగా", "sometime next week", "end of month, around then", "month end के आस पास तक", "this week", "early next week", "jaldi ga") get `due` null. The phrase is copied verbatim into `due_text` and into the evidence span. Weekdays, "kal"/"రేపు", "today"/"आज ही"/"ivvale" and "the 19th" are resolved to dates.
- Revision on the same subject (for example "200 नहीं, 150 करो", "Kraft box కాదు, pouch", "8 नहीं, 10 रखो", "iddaram kaadu, mugguram"): the new line is the decision and the old line goes in `reversed`.
- A rejection of a never-decided proposal is not a decision ("Camel vaddu" style: m21 u8, m29 u11). The exception is when the rejection states a standing policy (m05 u8 "full price pe hi bechenge", m14 u8 "cash रखो"). The m08 u9 rejection carries a positive choice (charcoal and navy, 30-30), so it is a decision.
- An ambiguous withdrawal ("ఆ order ఆపేయండి" with two candidate orders, or "the tote thing we decided earlier"): nothing is withdrawn. The line goes in `clarify` with its candidates and in `abstain relation_unclear` or `unclear_target`.
- Cross-meeting: the entry is recorded only in `cross_meeting`, never in `reversed`, when the words explicitly point back ("पिछली meeting में", "ముందు అనుకున్న", "last month", "two weeks back"). `unrelated` marks lines that share words or a product with an earlier decision but are not about it.
- Meeting logistics ("cancel the 4 pm standup", "cancel the Friday all-hands") are not business decisions; they are tagged `unrelated_mention` and abstained.
- Reported speech ("Rohit bhai ne bola tha", "Jaipur वाले बोल रहे थे", "Farhan kuda cheppadu") and hypotheticals ("Agar…", "Okavela…", "if it fails") are abstained.
- A blocked task is labelled as an action, and the blocker goes in `blockers` with `blocks` = the action's u. When no labelled action exists, `blocks` is null.

## Counts
- Languages: en 10, hi-en 10, te-en 10.
- Scripts: every hi-en meeting has both Devanagari and Latin (romanised Hindi), and every te-en meeting has both Telugu script and Latin. That makes 20 meetings with native script. 19 meetings are tagged `intra_sentence_switch`.
- Kinds: positive 27, adversarial 26, negative 10, ambiguous 5.
- Truth totals: decisions 35, decisions_optional 4, reversed 5, conditional 9, condition_met entries 7 (in 5 meetings), actions 57 (14 with a relative due_text), actions_optional 5, blockers 8, open_questions 22, responds_to 11, abstain 101, clarify 2.
- Cross-meeting: 10 entries in 5 meetings (m14, m17, m21, m25, m28). By type: follow_up 2, withdraw 1, confirm 1, revise 1, reject 1, supersede 1, clarify 1, unrelated 2.
- R9.1 patterns:
  - restatement 7 (m01, m08, m13, m19, m20, m27, m29)
  - conditional_confirmation 6 (m04, m11, m17 cross-meeting, m18, m19, m26)
  - vague_deadline_verbatim 9 (m02, m05, m07, m12, m16, m22, m23, m29, m30)
  - owner_participation_only 5 (m03, m09, m16, m23, m28)
- Other patterns:
  - Withdrawal, revision, supersede or revival risk: 11 meetings (m02, m06, m12, m14, m15, m20, m21, m25, m29, m30, plus m17 unrelated).
  - Conditional or blocker: 13 meetings.
  - Other counts: short_contextual_reply 8, native_script_revision 3, ack_only 20, rejected_proposal 6, reported_speech 4, hypothetical 5, ambiguous_withdrawal 2, reconsideration 1.

## Genuinely ambiguous items
- m06 u12, "Avunu, adi correct." This agrees with u11 (use the old boxes for sarees), but it comes from a non-decider and the founder only says "సరే చూద్దాం". Labelled decisions_optional.
- m09 u12, "Chustanu" ("I'll see"). It is a weak take of the damp-carton task. Labelled actions_optional (Lakshmi), with the action at u11 kept unowned.
- m11 u11, online-only versus store. It is partly answered ("no store yet, maybe a pop-up"). Labelled questions_optional.
- m12 u12, "Haa, adi kuda" (Meghana will book the hotel too). It is elliptical. Labelled actions_optional.
- m14 u5, "उसे cancel करो". It commits to cancelling, but the object is an earlier meeting's decision (d22m-m05 u5). It is recorded as a cross-meeting withdraw and is decisions_optional in this meeting.
- m15 u9, "ఆ order ఆపేయండి". The candidates are u7 (dupatta order) and u8 (stole order); the founder never answers. Labelled clarify, and u10 stays open.
- m15 u14, a bare "సరే" to the single open proposal (Thursday pickup). Labelled decisions_optional.
- m16 u8, "Then it should go in this week." It is an action with no owner and might also imply a decision to add the size-up note. Labelled decisions_optional.
- m17 u11, "मैं Saturday रहूँगी". This is a partial staffing commitment. Labelled actions_optional (Ananya, 2026-10-10).
- m19 u5, Farhan preps creatives before the condition is met. It is part of the conditional launch, so it is actions_optional. u4 (Kabir checks with the supplier) is a real action because it serves the condition.
- m22 u8 versus u9. The assignment "start looking" (u8) and the self-take with a vague deadline (u9) are the same task. The action is on u9 and u8 is optional.
- m25 u6, "the tote thing we decided earlier — hold it". The candidates are d22m-m07:7 (free tote above 2999) and d22m-m13:4 (Tiruppur supplier). Labelled clarify; the cross_meeting earlier_u points to m13 u4 as the nearer candidate.

## Judgement calls (summary)
1. `truth.condition_met` is an added list [{u, conditional_u}]. The committing line after it is also in `decisions` (R6 plus R9 H). In m18 and m26, both the claim line and the verification line are listed.
2. A withdrawal of an earlier meeting's decision is decisions_optional in the current meeting (m14 u5).
3. Acceptance lines for already-labelled assignments are abstain ack_only.
4. Cross-meeting entries are kept to 5 meetings (R7: 3–5), with two entries each so that all eight effect types occur.
5. "today" / "आज ही" / "ivvale" pin the meeting date itself as `due`.
