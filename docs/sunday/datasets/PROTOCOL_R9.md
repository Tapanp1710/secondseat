# Round 9 evaluation protocol (pre-registered 2026-11-22, before any round-9 data or code existed)

Base B = ffa5257 (tag r9-start-ffa5257; code = frozen round-8 integration 85fb83a = 4ab9884 + r8/kir8).
Reference K0 = 4ab9884 (before the round-8 Kirana merge), scored alongside B on Kirana validation only, to reassess
r8/kir8 on fresh data. Thresholds (FINAL_TEST_REPORT.md) are unchanged and are not reinterpreted.

## Sets and roles (guidelines R9.1 = AUTHOR_SPEC_R6 + addenda R7, R8, R9; authors are independent subagents that see
## only scratchpad/r9/spec/ and never see system output)
| set | contents | role | who may see it |
|---|---|---|---|
| dev22 | meetings 30, negotiations 40, questions 120 | development | engineers, coordinator |
| val22 | meetings 24, negotiations 30, questions 90 | validation: each candidate + B scored ONCE | nobody until its single scoring |
| final9 | meetings 30, negotiations 25, questions 60 | final evaluation of the frozen integration, scored ONCE | nobody until scored |
Each part has its own author. SHA-256 manifests are written when a set is complete and verified before every use.
Sealed (never opened, listed, grepped, tuned on): blind4–8, val21, xv21, val22, final9, and the authors' build files.
dev10–dev19 and dev20 meetings are development data only (never validation). dev20 negotiations/questions do not exist.
If an author is stopped by a safeguard, that set is reported missing; it is not retried or reconstructed.

## Scorer: scripts/kaira_eval/score_r8.py extended as score_r9.py (additions only; existing definitions unchanged)
- Questions: refusal confusion over behaviour labels — refusal precision = correct refusals / all refusals; refusal
  recall = correct refusals / change items; false refusals (non-change item refused) and unsafe acceptances (change
  item answered with scope business) reported separately; change items answered with clarify reported separately
  (not executed, not refused). By family, script, request_kind, phrasing, boundary.
- Meetings: abstention by reason now includes `restatement` (a restating line extracted = a duplicate decision).
- Everything else as score_r8.py (decisions/actions P/R/F1 with Wilson and meeting-level bootstrap CIs, invented
  owners/deadlines, withdrawn still current, number roles, duplicates, grounding violations, pass vectors).
Statistics: McNemar exact (paired pass vectors) and Wilson/bootstrap intervals are reported; a merge does not require
significance, and no result is called significant unless p < 0.05.

## Validation merge rules (B and the frozen candidate scored once each, same sitting, same DB; rules-only primary;
## default mode must not violate any safety condition). Every candidate must ALSO: show no new failure in the full
## backend suite (rules-only) versus B, including the earlier blind floor test files (aggregate result only).
- Ask (val22 questions): refusal recall > B; unsafe acceptances < B (or = 0 when B = 0); false refusals ≤ B; routing
  ≥ B; confidently wrong ≤ B; untraced figures = 0, foreign evidence = 0, database changed = 0; no family loses more
  than one routed question.
- Meetings (val22 meetings): decision P ≥ B, action P ≥ B, withdrawn still current ≤ B, invented owners = 0, invented
  deadlines = 0, decision R ≥ B, action R ≥ B, restatement abstention errors ≤ B, AND (decision F1 > B OR action F1 >
  B OR withdrawn still current < B).
- Kirana (val22 negotiations): pass > B, AGREED precision ≥ B, number-role errors ≤ B, duplicate transactions ≤ B and
  = 0, no language loses more than one case.
- Cross-meeting (cross entries of val22 meetings, through the API): no workstream this round. Any change touching
  linking must keep unsupported links = 0 and ≤ B, and withdrawn still current ≤ B.
- A failed candidate is not merged; its validation part is then spent for that component; the branch is kept.
- r8/kir8 reassessment: val22 negotiations are scored once on K0 as well (report only; no revert without the owner).

## final9 (once)
After merging, the integrated candidate is frozen (hash recorded here BEFORE scoring), checksums verified, one fresh
database. Configurations, each scored exactly once: (1) integrated, no model artifacts — decides; (2) integrated,
artifacts present (default); (3) integrated, SUNDAY_EMBED=off; (4) B ffa5257, no artifacts (reference). Cross-meeting
entries of final9 meetings are scored through the API in the same configurations. Nothing is changed in response and
final9 is not scored again. Round-8 blind8 results stay as recorded and are never rescored.

## Outcome record (appended after validation; rules above unchanged)
All three candidates were scored once on their val22 part and none met its merge rule: meet9 (no metric changed; the
required strict improvement is absent), ask9 (false refusals 1 > B 0), kir9 (duplicate transactions 2, rule requires 0).
Nothing was merged, so no integrated candidate exists and the branch code stays at B ffa5257. final9 is therefore NOT
scored this round: scoring it would only measure B, which blind8 already measured, and would spend a sealed set that a
future merged candidate needs. final9 stays sealed and unspent (FINAL9_SHA256.txt unchanged). val22 is spent for all
three components.
