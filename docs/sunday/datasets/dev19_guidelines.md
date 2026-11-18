# dev19 v1 annotation guidelines (author A7-v19, written 2026-11-19)

Synthetic, fictional validation set for Kaira: `dev19_meetings.json` (24 WovenWhale meetings, d19-m01..m24,
2026-09-01 to 2026-11-11, chronological) and `dev19_negotiations.txt` (30 Kirana cases, d19-n01..n30). Base rules:
AUTHOR_SPEC_R6.md sections 1-2 and AUTHOR_ADDENDUM_R7.md. Only the seed data block (catalogue, products, suppliers,
the founder's name) was used as reference. Every other name, company and number is invented.

## Borderline decisions: meetings (one line each)
- When someone agrees to another person's proposal, the agreement line is the decision and the proposal goes in `decision_alt`. This also applies when the founder adopts her own earlier proposal after the others agree (m01 u7, alt u4).
- A bare "no X" that rejects someone's proposal ("No free shipping", "agency nahi", "not switching", "combo vaddu", "Normal shipping" for fabric) goes in `decisions_optional`.
- A "no" that sets a rule for a feature being built (m22 u8, no COD on pre-orders) is a decision.
- A restatement of a decision already made in the same meeting (m02 u18, m18 u18) goes in `decisions_optional`.
- A hedged trial ("try chesi chuddam, oka nela varaku", m06 u8) goes in `decisions_optional`.
- A choice made by a non-founder with no sign-off (m23 u17 screen print) goes in `decisions_optional`.
- A self-revision inside one utterance ("Teal bhi le lo... nahi ruko, sirf maroon") is one decision with its final content, and nothing goes in `reversed`.
- A partial revision (m22: full payment changed to 50% advance) puts the earlier line in `reversed`.
- Chained revisions (m18: 14 days, then 7, then 10) put every superseded line in `reversed`, and only the last one is a decision.
- A contingency phrased "if X, then we escalate" (m14 u9) is `conditional`. The condition text is quoted verbatim from the previous speaker's question, so it appears in the transcript.
- Condition met (m08): only Ananya's own explicit "3,900 confirmed hai toh 25 pieces final karo" (u9) counts. The supplier's reply relayed by Harish (u8) does not.
- Look-alike conditions are not met: m13 u5 (Bangalore at 15 degrees, but the condition is Delhi); m09 u6 (fabric confirmed after the Thursday deadline); m15 u13 (the m05 sales condition never happened).
- Cross-meeting: a withdrawal or revision of an earlier meeting's decision goes only in `cross_meeting`, never in `reversed`. If it states a new current policy, that utterance is also a decision in this meeting (m09 u5/u9, m15 u4, m21 u3). Plain references use effect "mention".
- When a task is assigned in one line and accepted with a deadline in the next, the acceptance is the action and the assignment line goes in `actions_optional` (m02 u9/u10, m11 u13/u14, m17 u13/u14). When the assignment already carries the deadline (m23 u13), only that line is labelled.
- An imperative with no named addressee ("Debit note పంపండి", "Ask, but no commitment", "reshoot them") gets owner null.
- Answers to a person's own "should I...?" question give that person ownership (m12 u9 Harish, m16 u18 Ramesh).
- Relative or vague expressions ("the day after you sign", "after Safari", "Two days", "Next batch lo", "Is weekend", "next month review lo", "with the linen drop", "mahine ke end tak", "इस हफ़्ते", "వచ్చే వారం లో", "Agle hafte se") get `due: null` with the text in `due_text`.
- Weekdays resolve to the next such day after the meeting date. "Today", "aaj", "ivvala", "ఈరోజే" and "tonight" resolve to the meeting date. "kal", "రేపు" and "tomorrow" resolve to the next day.
- A blocker that holds up an unlabelled step (m16 u7, releasing dupattas until the lab report arrives) has `blocks: null`. A self-dependent action ("I'll flip it back once Deepak confirms counts") is both the action and its own blocker (m21 u8).
- Meeting logistics are never decisions, even when they use "cancel": cancelling a catch-up or standup (m04 u12-13, m21 u15-16) or "Next week dobara baithte hain".
- "Cancel/delete the ad draft" (m15 u17-18) is an action, not a withdrawal.
- Status updates, opinions, reported speech ("Suresh sir ne bola tha", "mere boss kehte the", "Vivek ne bola tha") and hypotheticals ("agar hum 30 dete", "ఒకవేళ manam ... open chesthe") are never labelled.
- Open question: a business question still unanswered or explicitly deferred at the end of the meeting. A question answered only by a vague "not sure" or by a conditional goes in `questions_optional`.

## Borderline decisions: negotiations (one line each)
- "do kilo ka 68", "moodu ki 102", "two ke liye 86", "bag ki 1280" and "ఐదు కిలోలు మొత్తం" are totals, so unit = total / qty. "5 kilo lete ho toh 38" is a per-unit price.
- A product that is only mentioned (curd in a complaint, n17; paneer in a self-correction, n07; atta asked about by an unknown voice, n27; a rival store's toor price, n22) gets no expect line. The rival price is not a quote.
- A U@ line that resembles an acceptance or a price question counts 1 in `unresolved`, even when C separately accepts (n14, n27).
- "ghee baad mein", "pappu taruvatha chuddam" and "ullipaya baad mein chusta" mean NEGOTIATING decision=yes (a quoted price that was never agreed), not CANCELLED.
- "Sare, rendu ivvandi" in n10 accepts both prices quoted in the S turn it answers. The later "240 ippudu" names no product while two are under discussion, so both stay AGREED and `unresolved` is 1 (rule 3).
- n19: "Ok" answers the carry-bag question, not the prices, so nothing is agreed.
- n08: "Thik hai 295" accepts a bundle price, so both products are NEGOTIATING.
- n28: "cancel the delivery" refers to the delivery, not a product. The oil is accepted product-specifically at its earlier quoted price ("Oil at one-forty is fine also"). Rule 8 limits only generic acks.
- n12: C's quantity correction at the agreed rate, confirmed by S, gives AGREED at the corrected quantity.
- n13: "[inaudible]" inside a C line is noise. It is not counted as unresolved because it carries no price, quantity or acceptance.

## Counts
Meetings by language: en 8, hi-en 8 (both romanised and Devanagari: m05, m14 and m23 are Devanagari-heavy), te-en 8 (both romanised and Telugu script: m03, m10, m16 and m22 are script-heavy).

Meeting kinds (an item can carry several): positive 22, negative 6, ambiguous 6, adversarial 11.

Meeting labels:

| Label | Count |
|---|---|
| decisions | 48 |
| decisions_optional | 13 |
| reversed | 8 |
| conditional | 8 (1 met in-meeting) |
| actions | 54 (11 with a relative due) |
| actions_optional | 9 |
| blockers | 8 |
| open_questions | 14 |
| cross_meeting refs | 9, in 3 follow-up meetings: m09→m01, m15→m05, m21→m16 (plus a mention of m18) |

- Withdrawal, revision, supersede or revival-risk appears in 10 of 24 meetings: m03, m05, m09, m10, m12, m15, m18, m21, m22, m24.
- A conditional, blocker or dependency appears in 11: m01, m04, m05, m07, m08, m13, m14, m16, m19, m20, m22.

Negotiations by language: en 7, te 6, hi 4, hi-rom 4, te-rom 5, mix 4. Telugu script + Indian English = 13/30 (43%).

Negotiation kinds: positive 18, negative 9, adversarial 14, ambiguous 4.

Negotiation outcomes: AGREED lines 24, NEGOTIATING lines 19, CANCELLED lines 2. `ended=false` in 2 cases (n15, n22). `unresolved: 1` in 6 cases (n05, n10, n13, n14, n23, n27).

## Genuinely ambiguous items
- m01 u12 "No free shipping": a rejection or a policy decision? Kept optional.
- m02 u9 "ek temp banda le lo festive tak": a hiring decision or only an instruction? Optional as both decision and action.
- m06 u8: a time-boxed trial with "tarvatha chuddam". Optional.
- m11 u18 "Abhi kuch counter mat karo": a hold instruction rather than a business decision. Optional. m11 u11 is a rhetorical uncertainty, so it is an optional question.
- m12 u17: "set restock to zero in the forecast" could be read as an implementation detail of u7. Optional.
- m14 u9: the condition sits in Kabir's question while Vivek gives the consequence. Someone could reasonably treat it as discussion, not a commitment.
- m16 u13 and m12 u15: imperatives where the addressee is obvious from context but not named. Owner is null.
- m21 u5 "Tomorrow, yes": the timing of the hold being lifted. Optional.
- m21 u8: a dependency labelled as blocking its own action.
- m22 u13: the cap question is answered only conditionally. Optional question.
- m23 u17: a method chosen without the founder. Optional.
- n10: rule 3 keeps both lines AGREED despite an announced (unnamed) price rise. A human might flag the whole sale.
- n14: whether the stray "Haan theek hai" should count in `unresolved` when C also accepts. Counted as 1.
- n25: "घी बाद में" could be heard as a soft cancellation. Labelled NEGOTIATING.
- n27: whether the stranger's atta question deserves an expect line. None; counted 1 unresolved.
