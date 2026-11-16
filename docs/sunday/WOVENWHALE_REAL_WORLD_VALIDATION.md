# WovenWhale (meetings): real-world validation

**Status (2026-11-16): NOT YET PERFORMED.** It needs consenting meeting participants (or recordings the owner is
authorised to use) and a Sarvam key for diarised uploads. No real-world meeting metric exists. Automated evidence is
synthetic (meeting extraction, intelligence and live tests in `apps/api/tests/test_sunday_meeting*.py`).

## Protocol
1. Consent from every participant, covering recording and transcription by Sarvam. Record in a quiet room and in a
   normal office; laptop microphone and phone.
2. Cover: 2, 3 and 5+ speakers; different accents; interruptions and overlap; Telugu-English mixing; one 5-minute and one
   30-minute meeting (uploads are limited to 5 min / 25 MB; longer meetings use live capture); one deliberately
   poor-quality recording.
3. Before looking at Sunday's output, a participant writes the **reference summary**: the decisions made, action items
   with owner and deadline **only when said aloud**, and the open questions.
4. Run the meeting through the deployed app (live capture, or WAV upload with `SARVAM_BATCH_DIARIZATION=true`).
5. Score against the reference with the sheet below. Ask in Sunday, a day later, "what are the open action items" and
   "what did we decide about <topic>", to check cross-meeting memory.

## Scoring sheet (per meeting)
| Item | Count |
|---|---|
| Decisions in reference / found by Sunday / correct / invented (no transcript evidence) | |
| Action items in reference / found / correct / invented | |
| Owners assigned by Sunday that were **not** said aloud (must be 0) | |
| Deadlines Sunday stated that were **not** said aloud (must be 0) | |
| Speaker names Sunday invented (must be 0; diarised speakers are "Speaker 1, 2…") | |
| Open questions in reference / found | |
| Every decision/action links to the transcript lines it came from (yes/no) | |
| Cross-meeting answers correct / wrong / "not known" | |
| Another business's memory appeared (must be never) | |

## Stop conditions
An invented owner, deadline, decision or speaker identity; a memory from another business; a transcript shown as live
when it came from a recording.

## Results
None yet. Add one row per meeting: date, participants (count, no names), languages, duration, conditions, the sheet.
