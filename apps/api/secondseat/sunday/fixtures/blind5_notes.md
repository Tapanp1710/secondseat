# blind5: conventions and judgement calls

Final held-out set, round 5. Everything is synthetic and fictional. The author read only the round-5 author spec and the
data block of `scripts/seed_sunday.py` (businesses, users, Kirana catalogue with aliases, WovenWhale products,
suppliers). WovenWhale team names (Ananya, Kabir, Meera, Farhan, Lakshmi, Pooja, Deepak, Rahul, Divya, Venkat, Sravani,
Harish) are invented. "Kartly", "Peenya box supplier", creators "Tanvi"/"Rohan" and "Gopal ji" are invented too.

## Meetings (`blind5_meetings.json`)

- 24 meetings: b5m01-08 en, b5m09-16 hi-en (romanised, Devanagari and mixed), b5m17-24 te-en (romanised, Telugu
  script and mixed). Dates 2026-10-05 to 2026-11-16. Long, messy ones: b5m04, b5m12, b5m19, b5m22 (22-25 lines).
- Ananya (founder) is treated as the person entitled to decide. A proposal from anyone else becomes a decision only
  when Ananya agrees; the agreement line is labelled and the proposal line goes in `decision_alt`.
- Revisions: the revised line is the decision and the earlier line goes in `reversed` (b5m02, b5m06 x2, b5m10, b5m15,
  b5m22, b5m24).
- Withdrawal with no new policy: b5m18 withdraws both the stall booking and the stock plan for it, so the meeting has
  no current decision. The restatement at u6 falls with u4 and is left unlabelled (neither decision nor reversed).
  The packing commitment at u10 belonged to the withdrawn plan and is not an action.
- Conditionals (9): confirmed later in the meeting, with a separate unconditional decision: b5m03 (u12), b5m11 (u7),
  b5m16 (u6), b5m21 (u5). Condition fails and the idea is dropped (no decision): b5m05, b5m13, b5m23. Unresolved at
  the end: b5m08, b5m19. Lines such as "then no reorder for now" / "wholesale ippudu cheyyam" after a failed condition
  are deliberately NOT decisions (spec: label nothing when the condition fails). In b5m13 the follow-up
  "keep selling old stock at 2299" is in `decisions_optional` because it restates the status quo.
- Conditional suggestions by someone who is not committing (b5m08 u3, b5m16 u2) are not conditional decisions.
- Rejections: an explicit, final "we are not doing X" (b5m07 u5, b5m14 u10) is a decision; softer "not for now"
  rejections are in `decisions_optional` (b5m04 u21, b5m20 u6). Pure deferrals ("let's see", "baad mein dekhte hain",
  "next week discuss cheddam") are never decisions.
- A team lunch (b5m16 u10) is social logistics, kept optional.
- Actions: owner only when named or self-committed; "this week"/"is hafte"/"ee week" is not a deadline (due null).
  When the deadline is given on a later line (b5m05 u13-15) the action is labelled on the assignment line with that
  deadline. In b5m23 the assignment (u14, no deadline) is optional and Sravani's own commitment with "repu" (u15) is
  the action. Tasks attached to a conditional plan that later fails are optional (b5m05 u6, b5m23 u4). Unaddressed
  "I'll check" replies are optional.
- An action may sit on the same line as a decision (e.g. b5m03 u12, b5m07 u11, b5m14 u6).
- Open questions: business questions with no answer by the end (a guess such as "I think it's late deliveries, not
  sure" leaves it open). Questions that are deferred or delegated go in `questions_optional`.
- Null speaker only for unidentified voices on calls (b5m12 u10, b5m19 u17, b5m22 u14).

## Negotiations (`blind5_negotiations.txt`)

- 25 cases: en 5, hi-rom 4, hi 4, te-rom 4, te 4, mix 4. Spoken numbers are written as words in many cases.
- Shared per-product price for several products ("both forty a kilo", "రెండూ పావు కిలో యాభై చొప్పున"): each product
  AGREED at that price (not a bundle). The Telugu case quotes per quarter kilo: unit = ₹200/kg.
- Bundles ("both together 65", "दोनों मिलाकर 160"): NEGOTIATING decision=yes for each product, even when the customer
  accepts the bundle. b5-mx-03: a bundle quote followed by explicit per-product prices that the customer accepts is
  AGREED per product.
- "Wait, 60 now" / "aagandi, nalabhai ippudu" with two products under discussion: nothing changes, `unresolved: 1`;
  earlier quotes that the customer had pushed back on stay NEGOTIATING. With one product (b5-hr-03) it applies.
- Price corrected by the shopkeeper after agreement: AGREED at the new price only if the customer explicitly accepts
  (b5-en-03, b5-te-02); otherwise NEGOTIATING decision=yes without unit (b5-hd-02).
- Unidentified acceptance (U@0.4, U@0.5) counts as AGREED.
- Withdrawals ("rehne do", "vaddu", "సబ్బులు వద్దు") are CANCELLED decision=no, including a withdrawal after
  agreement (b5-te-04). qty given when it was stated.
- Quoted, never agreed at the end: NEGOTIATING decision=yes with qty only (b5-en-05, b5-tr-04).
- b5-mx-04 is small talk plus a change request: `expect: none`. Price-only queries per kilo ("kilo entha?") do not set qty.

## Questions (`blind5_questions.json`)

- 200: en 40, hi-deva 30, hi-rom 40, mix 30 (Hindi-English and Telugu-English code-switching), te-rom 30, te-tel 30.
- Every intent appears in every family; `meeting_question` is WovenWhale only; `negotiators` is Kirana only.
- Period-based decision questions ("decisions this week / in October / reversed this month") are `past_decisions`;
  questions about a specific meeting, task owner or deadline are `meeting_question`. Questions about repeated
  stock-outs, repeated deferrals, daily discounting on one item or overdue tasks piling up are `recurring_problems`.
- Clarify: 32 (16%): 18 unrelated/general (weather, cricket, tax, EMI, gold, stock market, recipes, maths) and 14
  antecedent-less ("how much is that one?", "usne kar diya kya?", "అది ఎంతకి ఇచ్చాము?"). Question ids:
  b5q-<family>-NN.
