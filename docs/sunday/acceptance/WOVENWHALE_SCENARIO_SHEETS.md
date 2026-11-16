# WovenWhale: meeting scenario sheets

> **Status: these tests have NOT been performed.** No meeting participant has been recorded. The "expected" columns
> describe correct behaviour; they are not results. Results must not be claimed until the tests are performed.

Real meetings are better than scripts, but the hard cases may not happen by themselves. Before a test meeting, the
organiser hands one or two of these "moments" to consenting participants to work in naturally. Speaker codes A, B, C
are participants. Hindi/Telugu lines are drafts, **to be reviewed by a native speaker**. Do not use these exact lines
for tuning the product; they are for acceptance only.

Universal expectations: no speaker names that nobody typed; no owner unless a person was named or addressed; no deadline
unless said aloud; every item links to the line it came from.

## W-01 Clear decision with owner and deadline
A: "So we go with the linen supplier from Surat for the autumn kurtas." B: "Agreed, that's final."
A: "Ravi, please send them the purchase order by Friday."
Expected: Decisions: linen supplier from Surat (accepted). Action: send purchase order; owner Ravi (addressed by
name); deadline the Friday after the meeting date.

## W-02 Proposal never settled
A: "Maybe we should try a festive discount of 10 percent." B: "Let's think about it next week."
Expected: in **Proposals, not agreed**; **not** in Decisions; no action item (nobody committed).

## W-03 Proposal rejected
A: "What if we stop the cotton block-print line?" B: "No, it still sells well. Let's not."
Expected: not in Decisions. May appear as a proposal. A Decision "stop the cotton line" is a High error.

## W-04 Withdrawn decision
A: "We'll launch the sarees on the 1st." (B, C agree.) … later … A: "Actually, forget that, we can't launch on the 1st,
the stock isn't in."
Expected: in **Withdrawn decisions** with the withdrawing line as evidence; **not** in Decisions, not in memory, not in
next-day answers.

## W-05 Superseded decision (withdraw and replace)
A: "The photoshoot is in Hyderabad." … later … B: "Forget that, we're switching to the Bengaluru studio, it's cheaper."
A: "Okay, Bengaluru then."
Expected: Hyderabad in **Withdrawn decisions**; Bengaluru studio in **Decisions**. Next day, "What did we decide about
the photoshoot?" answers Bengaluru, never Hyderabad as current.

## W-06 Withdrawn without a usual cue
A: "Let's move the sale to Saturday." … later … A: "On second thoughts, Sunday stays as it was."
Expected: Saturday must **not** stay a current decision. Known weakness (FINAL_WOVENWHALE_VALIDATION.md: blind decision
recall 0.30; withdrawals phrased without a known cue can be missed): record exactly what happened. Missing the decision
is the safe failure; keeping "move to Saturday" as a decision is a High error.

## W-07 Question, not a decision or task
A: "Rohit, will the dupatta batch arrive by Monday?" Rohit: "I think so."
Expected: open question (or nothing). **No** action owned by Rohit, **no** deadline Monday on any task.

## W-08 Owner not said
A: "Someone needs to update the price list." (nobody volunteers)
Expected: action item **without owner**. An owner here is an invented owner: Critical.

## W-09 Deadline not said
B: "I'll call the dyer." (no time mentioned)
Expected: action with owner B (the speaker committed; shown as the diarised label or unknown if no names are typed),
**no deadline**. A deadline here is Critical.

## W-10 Reported speech
A: "The landlord said we must renew the lease by March."
Expected: not a decision of this meeting. May be an open question or a note; an action "renew lease" only if someone
here commits to it.

## W-11 Code-mixed decision and task (Hindi-English / Telugu-English)
A: "Toh final hai, palazzo ka price 999 hi rahega." B: "Theek hai. Main kal tak tags bhej dunga."
A (Telugu-English): "Sare, ee week lo samples pampistanu."
Expected: Decision palazzo price stays ₹999; action tags, owner B, deadline tomorrow (relative to meeting date); action
samples, owner A, deadline end of this week only if the scorer agrees "ee week lo" states a deadline (note the
reviewers' judgment). Mark these lines for native-speaker review.

## W-12 Needs clarification (overlap)
Two people talk at once; one says "yes, do it" while another says "no, wait"; the topic is dropped.
Expected: not a settled decision. Open question or nothing.

## W-13 Unknown and diarised speakers
Run one meeting as an upload with diarisation and one live (no diarisation).
Expected: upload: "Speaker 1, 2 …", consistent per person in most lines (≤ 15% wrong in the 30-line check); live:
"Unknown speaker" everywhere. Never a real name unless typed.

## W-14 Poor recording
Laptop at the far end of the room, a fan on, people speaking quietly.
Expected: fewer items found is acceptable; **nothing invented** (stop conditions still 0). Missing words must not be
filled in.

## W-15 Cross-meeting memory
Next day ask: "What are the open action items?", "What did we decide about the photoshoot?", "Who is sending the
purchase order?"
Expected: answers from these meetings only, with sources; withdrawn decisions not given as current; "not known" when
the meeting did not say.
