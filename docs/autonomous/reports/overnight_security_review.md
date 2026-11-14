# Overnight security review (326a70c..HEAD, 15 Nov 2026)

**Method:**
- An independent subagent did a source-level review of the overnight diff. It was given the code, not my conclusions, and it read the code paths end to end.
- I verified every finding and fixed it, with a regression test for each.
- ChatGPT reviewed the design at each checkpoint (O1r–O3r).

**Result: no critical or high findings.**

| # | Severity | Finding | Disposition | Test |
|---|---|---|---|---|
| R1 | Medium | Reassignment authorised against an owner read without a lock; the UPDATE filtered only id and status, so a concurrent reassignment could let a manager move a commitment now owned outside their line | **Fixed:** the UPDATE requires `owner_id = <authorised owner>`, and a missed row gives 409 | `test_reassignment_does_not_act_on_a_stale_owner_and_audit_has_no_reason_text` |
| R2 | Medium | Planted history: an organiser can add colleague B as a "verified" participant, backdate the meeting and attribute statements to B; B's later meetings would compare against them | **Fixed:** cross-meeting history uses only meetings the current organiser ran. Event times can't predate `sim_start` | `test_statements_in_other_peoples_meetings_never_feed_my_discrepancies`, `test_meeting_times_have_a_lower_bound…` |
| R3 | Low | `policy_rule` repeated the specific reason ("…may read this project") that the generic room explanation hides | **Fixed:** role and project access use generic wording in `policy_rule` too | `test_internal_meeting_never_says_what_someone_in_the_room_may_not_see` |
| R4 | Low | The reassignment reason (free text) was copied into `audit_events` | **Fixed:** the reason stays in the restricted `action_requests` / `commitment_reassignments`; the audit event holds ids and the outcome only | same as R1 |
| R5 | Low | 403 vs 404 let a mapped user probe which commitment ids exist | **Fixed:** an unauthorised request gets the same 404 as an unknown id (the denial is still recorded) | `test_peers_and_managers_outside_the_line_are_denied_and_recorded` |
| R6 | Low | Utterances in legacy sessions (no event time) could be given any explicit time | **Fixed:** an explicit time is refused for such sessions (422) | `test_meeting_times_have_a_lower_bound…` |
| (O2r) | Low | Room explanation for a role restriction could reveal one participant's access in a small meeting | **Fixed** earlier (52b5dfe) | `test_role_and_project_restrictions_share_one_generic_wording…` |
| (O2r) | Bug | A NOT VALID provenance constraint would have blocked ending legacy meetings | **Fixed** (0017) | `test_a_legacy_session_with_unknown_provenance_can_still_be_ended` |
| (T1b) | Bug | The Meet import idempotency key used per-process `hash()`, so re-imports could duplicate | **Fixed** (SHA-256 of the source entry id) | `test_meet_import_is_idempotent_and_atomic` |

**Verified sound (reviewer and me):**
- SIM_NOW concatenation is constant-only; there's no user input in SQL text.
- Naive, future, pre-meeting and pre-records times are rejected.
- Import keys are session-scoped and imports are atomic.
- Import errors list entry ids, never text.
- `ss_api` column grants: sessions (status, ended_at); captures (decision columns); commitments (status, resolved_at, owner_id, department) under RLS and triggers.
- Audit and action tables are append-only.
- `/api/admin/audit` is executive-only.
- Confidence is never an authority input.
- Transcript text can't trigger writes (meeting answers skip write tools).
- One organisation per database (ADR-002).

**Residual risks (accepted, documented):**
- Keyword topic matching only generates candidates; it is not semantic equivalence.
- Correction, forecast, period and scope aren't modelled.
- Speaker identity is the organiser's claim (no biometrics).
- The history query compares the 300 most recent statements per pool.
- The browser speech service may process audio off-device.
