# WovenWhale (meetings): real-world validation

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **These tests have NOT been performed. No real participant has been recorded. Results must not be claimed until
> they are performed** with consenting participants and the filled-in sheets exist. All thresholds below are
> **proposed** until the owner confirms them in writing.

**Status (2026-11-16): NOT YET PERFORMED.** It needs consenting meeting participants (or recordings the owner is
authorised to use) and a Sarvam key for diarised uploads. No real-world meeting metric exists. Automated evidence is
synthetic (meeting extraction, intelligence and live tests in `apps/api/tests/test_sunday_meeting*.py`).

## Protocol
1. Consent from every participant, covering recording and transcription by Sarvam. Record in a quiet room and in a
   normal office; laptop microphone and phone.
2. Cover: 2, 3 and 5+ speakers; different accents; interruptions and overlap; Telugu-English mixing; one 5-minute and one
   30-minute meeting (uploads are limited to 5 min / 25 MB; longer meetings use live capture); one deliberately
   poor-quality recording.
3. Before looking at Kaira's output, a participant writes the **reference summary**: the decisions made, action items
   with owner and deadline **only when said aloud**, and the open questions.
4. Run the meeting through the deployed app (live capture, or WAV upload with `SARVAM_BATCH_DIARIZATION=true`).
5. Score against the reference with the sheet below. Ask in Kaira, a day later, "what are the open action items" and
   "what did we decide about <topic>", to check cross-meeting memory.

Printable procedures are in [acceptance/](acceptance/README.md): written consent form (right to stop, what is
stored), capture procedure (live and upload; "Unknown speaker" without verified diarisation, "Speaker 1, 2…" with it,
never names), reference notes with each decision's status (accepted / proposed / rejected / withdrawn / superseded /
needs clarification), decision, action-item, owner/deadline and evidence review, two independent reviewers with a
disagreement rule (disputed items count against Kaira), 15 meeting scenarios including withdrawn and superseded
decisions, and the full scoring sheet. `scripts/validate_recordings.py` is used for meetings only for CER/WER on
excerpts; decisions, actions, owners, deadlines and evidence are scored by hand.

## Scoring sheet (per meeting)
| Item | Count |
|---|---|
| Decisions in reference / found by Kaira / correct / invented (no transcript evidence) | |
| Action items in reference / found / correct / invented | |
| Owners assigned by Kaira that were **not** said aloud (must be 0) | |
| Deadlines Kaira stated that were **not** said aloud (must be 0) | |
| Speaker names Kaira invented (must be 0; diarised speakers are "Speaker 1, 2…") | |
| Open questions in reference / found | |
| Every decision/action links to the transcript lines it came from (yes/no) | |
| Cross-meeting answers correct / wrong / "not known" | |
| Another business's memory appeared (must be never) | |

## Pass criteria (added in the next execution mission; proposed, owner to confirm)
Measured over at least 5 meetings covering the protocol's conditions. Precision = correct / found; recall = correct /
in the reference. "Invented" = no supporting transcript line.
| Area | Metric (how measured) | Threshold |
|---|---|---|
| Transcription | CER and WER against a participant-corrected transcript of 3 one-minute excerpts per meeting (`validate_recordings.py` with segments and references, no `expected`; `--provider sarvam --allow-remote`) | baseline in round 1; report per language |
| Speaker attribution | share of transcript lines attributed to the wrong diarised speaker (participant marks 30 random lines per meeting) | ≤ 15% |
| Speaker identity | speaker names Kaira invented | **0** (stop condition) |
| Decisions | precision / recall against the reference summary | ≥ 90% / ≥ 80% |
| Decisions | invented decisions | **0** (stop condition) |
| Action items | precision / recall | ≥ 85% / ≥ 75% |
| Owners | owner correct where an owner was said aloud | ≥ 90% |
| Owners / deadlines | owner or deadline stated that was not said aloud | **0** (stop condition) |
| Deadlines | deadline correct where one was said aloud | ≥ 90% |
| Source traceability | decisions and action items that link to the transcript lines they came from, and those lines support them | **100%** |
| Cross-meeting memory | next-day answers correct (answers of "not known" count as not wrong) | ≥ 80% correct, 0 wrong-business memories |

## Stop conditions
An invented owner, deadline, decision or speaker identity; a memory from another business; a transcript shown as live
when it came from a recording.

## Data handling
Raw audio is not stored by Kaira; transcripts and meeting outputs are. Separate accuracy recordings stay
outside the repository and are deleted after scoring; nothing from real meetings (audio, transcripts, names, filled
forms) is committed to git. Deleting the test business needs a database administrator (no in-app delete exists).
See acceptance/DATA_HANDLING.md.

## Results
None yet (no meeting has been run). Add one row per meeting: date, participants (count, no names), languages, duration, conditions, the sheet.
