# dev20 v1 meetings: annotation guidelines and counts

- Dataset: dev20 v1 (meeting DEVELOPMENT set), WovenWhale team meetings. File: `dev20_meetings.json`.
- Author: A8-md20. Date written: 2026-11-19. Guidelines: R8.1. Synthetic, fictional.
- Sources followed: AUTHOR_SPEC_R6.md, AUTHOR_ADDENDUM_R7.md, AUTHOR_ADDENDUM_R8.md (R8 wins on conflict). Products and suppliers come only from the seed data block.

## Annotation decisions (one line each)

- A decision is labelled only where the words commit. The speaker's role (founder or chair) is never the reason for a label.
- When someone agrees to another person's proposal, the agreeing line is labelled and the proposal line goes in `decision_alt`.
- A short contextual reply ("Twenty. Done.", "Okhla final.", "Fix.", "2499 ही रहेगा", "సరే, అదే చేద్దాం", "Pampinchu.") is a decision only if it settles one identifiable line on the same subject. That line goes in both `responds_to` and `decision_alt`.
- A bare "Hmm", "Ok", "Sare", "Theek hai" or "Haan" that only shows someone is listening goes in `abstain` (ack_only).
- A reply that could answer either of two open proposals also goes in `abstain`, with reason relation_unclear. Examples: m02 u10 and m30 u17.
- A chair's question back ("Toh Okhla lein?", "Do?", "So, we're doing it?") is not a decision.
- An in-meeting revision on the same subject puts the old line in `reversed` and the new line in `decisions`. Examples: m06 u10→u12, m07 u8→u10, m15 u10→u15, m24 u9→u11, m26 u9→u11.
- A new figure on a different subject is a new decision and reverses nothing. Examples: m30 u13 (old linen shirts) and m10 u5 (staff discount).
- A withdrawal followed by an explicit re-decision is a NEW decision. The old line stays in `reversed`. Example: m28, u4 reversed by u6, then u10 re-decides.
- A withdrawal line that states no new policy (m28 u6) is not itself a decision.
- When an earlier meeting's decision is withdrawn or revised, nothing goes in `reversed` here. The change is recorded only in `cross_meeting`, and the current-meeting revision line is still a decision. Examples: m09 u5, m22 u4, m18 u7, m30 u8, m11 u4, m15 u4, m27 u2.
- A cross-meeting withdrawal that states no new policy is not a decision. Examples: m14 u4, m25 u5.
- An ambiguous withdrawal ("drop that one", "woh wala rehne do", "park one of them") leaves every candidate decision in `decisions`. The withdrawal line goes in `clarify` with its candidates. Examples: m08 u11, m17 u13, m23 u9, and m18 u2 (cross-meeting).
- Rejecting a proposal that was never decided ("poly mailer vaddu", "Pop-up ippudu vaddu", the creator reel in m12) reverses nothing. It is not a decision. m06 u4 is the only exception: it is in `decisions_optional` because it borders on stating packaging policy.
- Restating the current decision ("Adi later. Ippudu Kraft box.", "Ledu, 25 ఏ", "Off.", "Nahi, stole hi.", "Manesar stays") is not a new decision.
- A restatement is optional only when it re-commits after doubt. Example: m18 u5 "ShipKart रहेगा", after m17's ambiguous hold.
- "Hmm. Okay." or "Ok." immediately after a single proposal goes in `decisions_optional`, because commitment versus acknowledgement is unclear. Examples: m11 u8, m15 u13, m21 u13.
- A conditional is never assumed met. A prediction ("Returns will be high", m25 u11) does not meet a condition.
- "Abhi pata nahi" (m18 u14) means the condition is not met.
- A condition is met only when a later line says so explicitly. m11 u4 ("So samples are good") and m27 u2 ("4 lopale vachindi") do this and are recorded as cross-meeting `confirm`.
- The "Lekapothe drop post-Diwali" branch in m19 u5 is part of the same conditional, so it gets one `conditional` entry.
- "Cancel" about a meeting, call, pickup slot or roster (m01 u22, m08 u16, m20 u11, m23 u13, m25 u9) is never a withdrawal. Such lines are at most tasks.
- Actions have an owner only when a named person is assigned or takes the task. The speaker's own "I'll…" makes the speaker the owner.
- Exact deadlines are resolved against the meeting date ("Friday", "Wednesday tak", "kal", "repu", "ivala", "aaj shaam", "tonight", "tomorrow morning").
- "Next week", "is hafte", "sometime next week" and "by next Friday" go in `due_text` with `due` null.
- "By next Friday", said on Thursday 10 Sep, could mean 11 or 18 Sep. It is kept as `due_text`.
- Reported speech ("Rohit from Kosha told me…", "Sravani cheppindi kada", "Ananya garu cheppaaru kada pampinchu ani") goes in `abstain` (reported).
- Hypotheticals ("If we do it…", "Agar woh maan gaye toh…") go in `abstain` (hypothetical).
- Unknown speakers are written as null (m05 u12, m20 u9, m24 u14). An unknown speaker's suggestion is never a decision.
- Cross-meeting `unrelated` entries point at the earlier line they could be confused with. Examples: m10 staff saree discount vs the m02 sale discount; m20 courier's Okhla hub vs the m04 Okhla warehouse; m29 alteration voucher vs the m20 courier voucher.
- Evidence spans are the shortest verbatim substring in the original script.
- The `script` field lists every script present. All hi-en meetings contain Devanagari and all te-en meetings contain Telugu script; each also has romanised lines.

## Counts

- Meetings: 30, ids d20-m01..d20-m30, dated 2026-08-03 to 2026-11-12 (Mondays and Thursdays), 14–22 utterances each.
- Languages: en 10, hi-en 10, te-en 10.
- Scripts:
  - en: latn only (10).
  - hi-en: latn+deva (10).
  - te-en: latn+telu (10).
  - Native-script meetings: 20.
- Intra-sentence code-switching (`intra_sentence_switch` tag): 20 meetings. This covers all 20 hi-en/te-en meetings.
- Kinds (a meeting can carry several): positive 29, adversarial 15, negative 14, ambiguous 9.
- Truth totals:
  - Decisions: decisions 54, decisions_optional 8, reversed 6, conditional 6.
  - Actions: actions 67, actions_optional 9; relative-deadline actions 6.
  - Blockers 8, open_questions 14.
  - Relations: responds_to 26, abstain 78, clarify 4.
- Short contextual decisions (`responds_to`) appear in 20 meetings: m02, 04, 06, 08, 12, 13, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 29, 30.
- Native-script revisions and withdrawals: m06, m07, m09, m15, m18, m22, m24, m26, m28, m30 (10).
- Ambiguous withdrawals in `clarify`: m08, m17, m23 (in-meeting) and m18 (cross-meeting).
- `cross_meeting` entries: 27 in total. All 8 effect types are used:

  | Effect | Count |
  |---|---|
  | follow_up | 11 |
  | revise | 4 |
  | confirm | 4 |
  | unrelated | 3 |
  | withdraw | 2 |
  | reject | 1 |
  | supersede | 1 |
  | clarify | 1 |

- Pattern tags (number of meetings):

  | Pattern | Meetings |
  |---|---|
  | action_owned | 30 |
  | action_exact_deadline | 28 |
  | ack_only | 24 |
  | explicit_decision | 21 |
  | short_contextual_reply | 20 |
  | intra_sentence_switch | 20 |
  | cross_meeting_followup | 15 |
  | question_open | 13 |
  | suggestion | 10 |
  | native_script_revision | 10 |
  | rejected_proposal | 9 |
  | revision | 9 |
  | blocker | 8 |
  | question_answered | 8 |
  | unrelated_mention | 7 |
  | implicit_agreement | 7 |
  | action_vague_deadline | 6 |
  | conditional | 6 |
  | dependency | 6 |
  | hypothetical | 5 |
  | clarification | 5 |
  | proposed_plan | 4 |
  | reported_speech | 4 |
  | ambiguous_withdrawal | 4 |
  | revival_risk | 4 |
  | cross_meeting_unrelated | 3 |
  | withdrawal | 3 |
  | condition_met | 2 |
  | supersede | 2 |
  | action_unowned | 1 |
  | reconsideration | 1 |
  | explicit_redecision | 1 |

## Genuinely ambiguous items (with reason)

- **m02 u10 "Okay."** It could accept u7 (15% on cotton) or u9 (10% on linen), and u11 asks exactly that. Abstain (relation_unclear); u11 is an open question.
- **m06 u4 "Agreed, poly mailer vaddu."** It rejects an option. It might also state packaging policy. decisions_optional.
- **m07 u14 "Unko purana rule milega."** This transition rule from Pooja gets no explicit agreement. decisions_optional.
- **m08 u11 "let's drop that one then".** Candidates are u7 (web page 1 Sep) and u9 (printed lookbooks). It is never resolved: clarify, both stay decided.
- **m11 u8 "Hmm. Okay."** It comes after Lakshmi's 300-piece split, and it is unclear whether it commits or acknowledges. decisions_optional.
- **m12 u9 "by next Friday".** It was said on a Thursday, so the date is ambiguous. due_text only.
- **m12 u11 "Naveen's team."** The task goes to a team rather than a person who accepted it. actions_optional with owner Naveen.
- **m15 u13 "Ok."** It answers the proposal to use leftover Kraft boxes for saree gifting, but approval versus acknowledgement is unclear. decisions_optional.
- **m16 u15 "Fine."** Two items were open: the trunk show (u11) and staffing (u14). The trunk show had just been answered by "Hmm." (u12), so "Fine." is read as settling u14. A careful reader could hesitate.
- **m17 u13 "woh wala abhi rehne do".** Candidates are ShipKart (u4), the packers (u7) and the m16 pop-up just mentioned. u14 asks which and u15 never answers. Clarify.
- **m18 u2.** It still does not name which m17 decision is on hold. Cross clarify, candidates m17:4 and m17:7.
- **m18 u5 "ShipKart रहेगा".** This re-affirms a standing decision after doubt was raised. decisions_optional, and also a cross confirm.
- **m20 u6 "Do it."** Kabir agrees before Ananya's explicit u7. decisions_optional; u7 is the decision.
- **m21 u13 "Theek hai".** It follows the repair quote (u12), not directly the repair proposal (u11). decisions_optional.
- **m23 u9 "park one of them".** Explicitly unspecified between the size guide (u4) and the widget (u6). Clarify.
- **m25 u10.** A conditional decision whose condition is followed by a prediction (u11), not a statement that it is met. It stays conditional.
- **m30 u17 "Haan."** It answers "Toh final?", which could mean the whole EOS plan or only the old-linen line. Abstain (relation_unclear).

## Abstain reasons used

ack_only, relation_unclear, hypothetical, reported, no_commitment, unclear_target.

unclear_target is used for "cancel"/"hold"/"chhodo" lines whose target is not any decision. Examples: m14 u14, m17 u17, m20 u11. It is also used for m18 u2 and m08 u13, where the line cannot be tied to a decision.
