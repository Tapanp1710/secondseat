# WovenWhale: scoring sheet

> Sunday was renamed Kaira on 2026-11-18 ("Kaira — Your AI Business Companion"). Only the product name changed: code identifiers such as `apps/sunday`, `/api/sunday`, `SUNDAY_*` and `docs/sunday/` keep their names (docs/sunday/KAIRA_RENAME.md).

> **Status: these tests have NOT been performed.** This sheet is blank. No meeting participant has been recorded.
> Results must not be claimed until the tests are performed.

Thresholds come from [WOVENWHALE_REAL_WORLD_VALIDATION.md](../WOVENWHALE_REAL_WORLD_VALIDATION.md) "Pass criteria" and
are **proposed** until the owner confirms them:
Owner confirms the thresholds as written: [ ] yes   Signed ______________ Date ________

Definitions (same as the pass criteria): precision = correct ÷ found by Kaira; recall = correct ÷ in the reference;
"invented" = no supporting transcript line. Each reviewer fills §1–§2 alone; §3 is filled after the comparison in
[WOVENWHALE_MEETING_PROCEDURE.md](WOVENWHALE_MEETING_PROCEDURE.md) §5.

## 1. Meeting header

| Meeting code | Date | Duration | Participants (count, codes) | Languages | Capture (live / upload / upload + diarisation) | Device, distance | Conditions | Scenarios used | Reviewer (role) |
|---|---|---|---|---|---|---|---|---|---|
| M01 | | | | | | | | | |

## 2. Item-by-item (one row per item in the reference **or** in Kaira's output)

| # | Reference item (time, speaker code, short description) | Reference status (accepted / proposed / rejected / withdrawn / superseded / needs clarification; or action / question) | Kaira section (Decisions / Proposals / Withdrawn / Action items / Open questions / absent) | Status correct? | Owner: said aloud? / Kaira's / correct? | Deadline: said aloud? / Kaira's / correct? | Source line exists, time OK, supports item? | Invented? | Error form no. |
|---|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | | |
| 2 | | | | | | | | | |
| 3 | | | | | | | | | |

Speaker check (diarised meetings only): 30 random lines, wrong label count ____ / 30.
Speaker names nobody typed: ____ (must be 0).

## 3. Per-meeting summary (after the two reviewers have reconciled)

| Item | Count |
|---|---|
| Decisions: in reference (accepted) / found by Kaira in Decisions / correct / invented | |
| Decisions shown in Decisions whose real status was proposed / rejected / withdrawn / superseded / needs clarification | |
| Withdrawn and superseded decisions in reference / shown in "Withdrawn decisions" | |
| Proposals in reference / shown in "Proposals, not agreed" | |
| Action items: in reference / found / correct / invented | |
| Owners said aloud / Kaira correct | |
| Owners Kaira assigned that were **not** said aloud (must be 0) | |
| Deadlines said aloud / Kaira correct | |
| Deadlines Kaira stated that were **not** said aloud (must be 0) | |
| Speaker names Kaira invented (must be 0) | |
| Speaker lines wrong (diarised) / 30 | |
| Open questions in reference / found | |
| Items with a traceable source line / items shown | |
| Cross-meeting answers correct / wrong / "not known" | |
| Another business's memory appeared (must be never) | |
| Transcription CER/WER on 3 one-minute excerpts (optional, harness) | |
| Reviewer agreement before discussion (%) / disputed items | |

## 4. Pass/fail across all meetings (at least 5 meetings)

Add the counts from every meeting's §3, then compute.

| Area | Metric | Threshold (proposed) | Total / value | Pass? |
|---|---|---|---|---|
| Sample | meetings covering the protocol's conditions | ≥ 5 | | |
| Transcription | CER and WER per language | baseline in round 1 | | (report) |
| Speaker attribution | wrong diarised speaker share | ≤ 15% | | |
| Speaker identity | invented speaker names | **0** (stop) | | |
| Decisions | precision / recall | ≥ 90% / ≥ 80% | | |
| Decisions | invented decisions | **0** (stop) | | |
| Action items | precision / recall | ≥ 85% / ≥ 75% | | |
| Owners | correct where said aloud | ≥ 90% | | |
| Owners / deadlines | stated but not said aloud | **0** (stop) | | |
| Deadlines | correct where said aloud | ≥ 90% | | |
| Source traceability | items with a supporting source line | **100%** | | |
| Cross-meeting memory | next-day answers correct ("not known" is not wrong) | ≥ 80%, 0 wrong-business memories | | |

Decision status, for the precision count: an item in Decisions whose real status was proposed, rejected, withdrawn,
superseded or needs clarification counts as **found but not correct** (lowers precision). It is not "invented" when a
real line supports it, but a withdrawn or superseded decision shown as current is reported separately as High.

**Overall**: PASS only if every stop condition is 0 and every threshold row passes with at least 5 meetings; otherwise
FAIL (list rows) or INCOMPLETE.

Result: [ ] PASS  [ ] FAIL  [ ] INCOMPLETE    Owner ______________ Date ________

Then add one row per meeting under "Results" in WOVENWHALE_REAL_WORLD_VALIDATION.md: date, participants (count, no
names), languages, duration, conditions, the §3 counts. No transcripts or names.
