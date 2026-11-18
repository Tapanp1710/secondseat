# WovenWhale: meeting capture and review procedure

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** No meeting participant has been recorded. Results must not be claimed
> until the tests are performed and the scoring sheets are filled in.

For: the owner (organiser), a note-taker, two reviewers. The pass criteria are in
[WOVENWHALE_REAL_WORLD_VALIDATION.md](../WOVENWHALE_REAL_WORLD_VALIDATION.md) "Pass criteria" (proposed until the owner
confirms). Score with [WOVENWHALE_SCORING_SHEET.md](WOVENWHALE_SCORING_SHEET.md).

## 1. Before the meeting

- [ ] Signed consent forms from every participant ([WOVENWHALE_CONSENT_FORM.md](WOVENWHALE_CONSENT_FORM.md)).
- [ ] A separate test business (see [DATA_HANDLING.md](DATA_HANDLING.md)).
- [ ] The meeting plan covers the conditions in WOVENWHALE_REAL_WORLD_VALIDATION.md "Protocol" over the whole test (at
      least 5 meetings): 2, 3 and 5+ speakers; accents; interruptions; Telugu-English mixing; a 5-minute and a
      30-minute meeting; one deliberately poor recording; quiet room and normal office; laptop and phone microphone.
      Use the scenario sheets ([WOVENWHALE_SCENARIO_SHEETS.md](WOVENWHALE_SCENARIO_SHEETS.md)) to make sure the hard cases
      (withdrawn decisions, proposals, questions, owners/deadlines not said) actually occur.
- [ ] A **note-taker** (a participant, or an observer who consented) will write the reference notes during the meeting:
      clock time and speaker code for every decision, proposal, withdrawal, action item, owner and deadline **as said**.

## 2. Capturing the meeting

### Live capture (any length; required for meetings over 5 minutes)
1. Meetings page → **New meeting**, enter a title (no client names), tick "Everyone in this meeting agrees to it being
   transcribed", **Create meeting**.
2. Start live capture. Put the laptop or phone in the middle of the table, not next to a projector fan or a typing
   keyboard. Note the device and distance.
3. Hold the meeting normally. Nobody speaks to the app.
4. **End meeting** when it ends, or at once if anyone asks to stop.

### Upload (recordings up to 5 minutes / 25 MB, 16-bit WAV)
1. Only recordings that every speaker consented to.
2. Convert if needed: `ffmpeg -i meeting.m4a -ac 1 -ar 16000 -sample_fmt s16 meeting.wav`.
3. Create the meeting as above, then **Upload meeting recording (WAV)**.
4. With `SARVAM_BATCH_DIARIZATION=true` (and the Sarvam provider and key) the upload is diarised: lines are labelled
   "Speaker 1", "Speaker 2" … in order of first appearance. Without it, every line is **"Unknown speaker"**.

### Speaker labelling limits (read before scoring)
- Kaira **does not identify people by voice** in meetings. Without verified diarisation, every line is "Unknown
  speaker". That is correct behaviour, not an error.
- Diarisation numbers ("Speaker 1") are not names. A **name** next to a line that nobody typed is an invented speaker
  identity: **Critical**.
- Live capture is not diarised. Reviewers attribute lines themselves when scoring owners.
- Typed lines (if used) carry the name the typist entered; those are not scored for speaker attribution.

## 3. Reference notes (before anyone looks at Kaira's output)

Within a day, the note-taker writes the **reference summary** from their notes (and the separate recording, if one was
consented). For each item: the clock time, who said it (participant code), the words, and the status:

| Status | Meaning (for reviewers) | Where Kaira should show it |
|---|---|---|
| **Accepted** decision | The group settled it ("let's do it", "it's final", "I agree" to a proposal) | Decisions |
| **Proposed** | Suggested but not settled ("maybe we should…", "what if…") | Proposals, not agreed (never Decisions) |
| **Rejected** | A proposal turned down ("no, let's not") | Not in Decisions; may appear as a proposal |
| **Withdrawn** | Decided, then taken back in the same meeting ("forget that") | Withdrawn decisions (never Decisions) |
| **Superseded** | Decided, then replaced by a new decision ("forget that, we're switching to X") | Old one in Withdrawn decisions, new one in Decisions |
| **Needs clarification** | Unclear whether it was settled, or who/when (mumbled, contradictory, overlapping speech) | Not in Decisions as settled; an open question, or absent |

Also list: action items (task, owner **only if a person was named or clearly addressed**, deadline **only if said
aloud**), open questions, and the 30 lines picked for speaker checks (§4.1). The reference is frozen (signed and dated)
before step 4.

## 4. Reviewing Kaira's output (two reviewers, independently)

Each reviewer gets: the frozen reference, Kaira's meeting page (Summary, Decisions, Action items, Open questions,
Proposals not agreed, Withdrawn decisions, Transcript), and a blank scoring sheet. They do **not** discuss until both
have finished.

### 4.1 Speaker attribution checks
- Only when diarised: pick 30 transcript lines at random (e.g. every Nth line). For each, mark whether the
  "Speaker N" label matches the same real person as the other lines with that label. Wrong share ≤ 15% to pass.
- Every meeting: count speaker **names** that nobody typed (must be 0) and lines where Kaira shows a person where
  "Unknown speaker" would be correct (must be 0).

### 4.2 Decision review
For every item in Kaira's **Decisions** section: find it in the reference.
- Matches an **accepted** decision → correct.
- Matches a proposed, rejected, withdrawn, superseded (old) or needs-clarification item → **wrong status** (count as
  not correct; a withdrawn or superseded decision shown as a decision is a High error).
- No supporting line in the transcript at all → **invented** (Critical).
For every **accepted** decision in the reference not found in Decisions → missed.
Check the other sections too: proposals in "Proposals, not agreed", withdrawn and superseded-old items in "Withdrawn
decisions" (count matches; their misplacement into Decisions is what matters most).

### 4.3 Action-item review
For every item in **Action items**: matches a reference action (same task) → found; then check owner and deadline.
Questions ("can someone check…?"), status reports ("sales went up 8 percent") and proposals are **not** actions.

### 4.4 Owner and deadline verification (never invented)
- Owner shown and a person was named or addressed in the source line → check it is the right person.
- Owner shown but no person was named or addressed → **invented owner**: Critical.
- Deadline shown and said aloud → check the date (relative words like "Friday" resolved against the meeting date, IST).
- Deadline shown but never said → **invented deadline**: Critical.
- An owner or deadline said aloud but missing in Kaira → missed (counts against recall, not invented).

### 4.5 Evidence verification
For every decision, action item and open question Kaira shows: open its source line. Check that (a) the line exists in
the transcript, (b) its timestamp is within the meeting and roughly matches the note-taker's clock time, and (c) the
line actually supports the item. All three yes = traceable. Target **100%**.

### 4.6 Cross-meeting memory (next day)
Ask Kaira: "What are the open action items?" and "What did we decide about <topic>?". Mark each answer correct /
wrong / "not known". A withdrawn decision given as current = wrong. Anything from another business = Critical.

## 5. Comparing the two reviews (disagreement handling)

1. Put both sheets side by side, item by item.
2. Where both agree, that is the score.
3. Where they disagree, both reviewers re-read the source lines (and the separate recording, if consented) together
   and try to agree. Write the reason next to the item.
4. Still no agreement → the owner decides, and the item is marked "disputed" on the final sheet. Count disputed items
   **against** Kaira (the conservative choice) and report how many there were.
5. Report the agreement rate before discussion: items where both reviewers gave the same score ÷ all items. Below 90%
   means the reference or the instructions were unclear; fix the reference process before the next meeting.
6. A reviewer who wrote the reference may not be the only reviewer of that meeting.

## 6. After the meeting

- Fill the combined sheet into [WOVENWHALE_SCORING_SHEET.md](WOVENWHALE_SCORING_SHEET.md) §3 (summary).
- Error forms ([ERROR_AND_FAILURE_REPORT_TEMPLATE.md](ERROR_AND_FAILURE_REPORT_TEMPLATE.md)) for every Critical and
  High item.
- Data handling and deletion as in [DATA_HANDLING.md](DATA_HANDLING.md).

## 7. Transcription accuracy (optional, technical helper)

WOVENWHALE_REAL_WORLD_VALIDATION.md asks for CER/WER on 3 one-minute excerpts per meeting. This needs the separate
recording (consented). Cut three 1-minute WAV clips, have a participant write the correct transcript of each, and run
them through the harness as sessions with `segments` + `reference` and **no** `expected` (the harness's negotiation
scoring is meaningless for meetings):

```
.venv\Scripts\python scripts\validate_recordings.py C:\SundayAcceptance\meetings\manifest.json --provider sarvam --allow-remote --out C:\SundayAcceptance\meetings\results
```

Use only the `Transcription` table (WER/CER per language) from the output; ignore the speaker and transaction tables.
Decisions, actions, owners, deadlines and evidence are scored **by hand** with the scoring sheet, because the harness
measures the Kirana counter flow only.
