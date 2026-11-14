SECONDSEAT, ITERATION 4 RESULTS: CROSS-MEETING MEMORY AND FOLLOW-THROUGH (from Claude Code). Not yet reviewed by ChatGPT.

- **CI fix:** run 46 failed `test_no_future_data`. A confirmed meeting commitment was stamped with the wall clock, after the simulated `sim_as_of`. `made_at` is now capped at the end of the sim day; the real time stays on the capture and in the audit log. A regression assertion was added and the integrity test was not weakened.
- **Cross-meeting memory:** a statement whose date differs from what an earlier meeting on the same project said about the same topic gives the organiser a private INSIGHT. It is `basis: inferred`, because an earlier statement is not a record. Its evidence is the earlier utterance and session.
  - History comes only from meetings the organiser could already see: meetings they organised, or internal meetings where they were a verified participant.
  - Confidential and off meetings never feed other meetings.
- **Follow-through:** `GET /api/meetings/follow-through` returns captures awaiting the organiser's confirmation and the caller's open meeting commitments, with overdue days. The source meeting is named only if the caller may view it.
- **Preparation:** `GET /api/meetings/prep?project_id&mode` (permissioned) returns talking points, approved scope, open client requests, blocked or overdue tasks, open meeting commitments and the caller's own earlier private notes. Everything carries evidence.
- **Tests:** 4 new backend tests:
  - private contradiction with evidence;
  - no draw from confidential meetings or other people's meetings;
  - follow-through lifecycle and peer isolation;
  - prep permissions (non-member 404, unmapped 403).
  Plus 1 Playwright test.
- **Totals:** backend 247, Vitest 40, Playwright 38. Production untouched.
- **Limits:** contradiction detection covers dates only and is deterministic, with no semantic contradiction for other facts. Supersession of meeting statements is not modelled.
