SECONDSEAT, ITERATION 4 RESULTS: DEMO READINESS, CROSS-MEETING QA, VOICE LIMITATIONS, FINAL REGRESSION (from Claude Code)

1. **Commits** (branch `feat/org-colleague`; not merged, not deployed):
   - Start: `0042673`.
   - Iteration work: `fc1ebfb`.
   - This report and logs: the commit after `fc1ebfb`.
2. **CI:**

   | Run | Commit | Status |
   |---|---|---|
   | #47 | `1e6e018` | completed successfully (2m24s) |
   | #48 | `0042673` | completed successfully (2m11s); confirmed before any change this iteration |
   | #49 | `fc1ebfb` | **completed successfully (2m10s)** |

   The api, web and secrets jobs run in CI. Playwright is not in CI; it was run locally (item 6).
3. **Demo scenarios A–E:** `scripts/demo_scenarios.py` checks every expectation over HTTP against a fresh local database built by
   `scripts/build_local_demo_db.py`. The builder is local only, creates a new database, never drops anything, and uses the same steps as CI.
   - **Two full runs: 64/64 checks each, at default rate limits.** Evidence: `docs/autonomous/evidence/demo_run_1.json` and `demo_run_2.json`.
     Steps, accounts, expected evidence, permission behaviour, negative tests and cleanup are in `docs/DEMO_RUNBOOK.md`.
   - **A, employee memory:**
     - `/api/me/{responsibilities, overdue-tasks, project-decisions, changes-since-last-meeting, focus}`, and the 6 questions in the assistant.
     - Every line is dated "as of 2026-11-10" and labelled record / stated / observed / inferred / unverified, with evidence.
     - Focus order is labelled as a stated rule. "Overdue tasks: nothing recorded" is true for Priya; nothing is invented.
   - **B, manager:**
     - Covers only the reporting line, with project health, dependencies, risks and approvals with evidence.
     - Reading a direct report is allowed and audited, but never shows private notes; the team summary has no private text.
     - An unrelated employee and a peer are denied. A manager who doesn't own the project can't approve its request (403).
   - **C, cross-meeting memory:**
     - An earlier "20 Nov" followed by a later "24 Nov" gives a private INSIGHT titled "Unresolved: …", basis inferred, confidence 0.6.
       Both statements are cited (speaker, date, text, meeting). SecondSeat states it has not decided which date is correct.
     - The earlier statement can be inspected in its transcript, and the client view stays empty.
     - Changing to 28 Nov (the date in approved scope) is reported as a verified change citing scope #1, **not** as a discrepancy.
     - Negative cases contribute nothing: a different project, a confidential meeting, an off meeting (409), and another person's meeting.
   - **D, prep and follow-through:**
     - Prep: every talking point cites a record or is labelled [Policy]; requests are flagged "not approved scope"; task #9 shows it waits on #11.
     - Captures wait for the organiser. Once confirmed, the commitment is 5 days overdue against the simulated clock.
     - A fellow attendee never receives someone else's commitment.
     - A manager can't complete a report's commitment (404). The owner completes it: done, then closed; a second attempt gets 409; audited.
   - **E, internal vs client:**
     - Internal: a verified correction and a business answer go to the room; a minor remark gets silence.
     - A question about a person's work is answered **privately**. An uncertain speaker gives a CLARIFY. An unverified owner can't be confirmed (422).
     - Client: out-of-scope request and pricing warnings are private; the suggested response is employee-only; an injection gives INJECTION_IGNORED only.
     - Client view empty, mode unchanged, manager gets 404. Confidential is organiser-only. Off gives 409. No consent gives 422.
     - **Typed transcripts, not live Meet.**
4. **Cross-meeting memory findings (ADR-007):**
   - **Implemented:** unresolved vs superseded; ambiguous statements (several dates) are never paired; repeated dates report nothing;
     dateless statements are ignored; project isolation; confidential and off exclusion.
   - **Retrieval-time access:** project access is re-checked for every utterance and on capture confirmation. If access is revoked, no
     project data or earlier meetings are used (tested).
   - **Limits:** dates only; keyword topic matching; approvals recorded outside approved scope are not seen; insights are always labelled
     inferred unless approved scope explains them.
5. **Privacy and security findings** (`reports/iter4_security_review.md`):
   - **S1 (High, fixed):** an internal-meeting answer or correction to the room used the organiser's permissions but was visible to everyone.
     It now reaches the room only if every participant may see it themselves (ADR-006):
     - every participant is a verified employee;
     - no personal or team work data is involved;
     - the least-privileged participant meets each tool's role requirement;
     - every participant can read the project.
   - **S2 (Medium, fixed):** project access is checked when each utterance is analysed and when a capture is confirmed.
   - **S3 (Medium, integrity, fixed):** approvals, scope items, meeting client requests and journal notes were stamped by the wall clock,
     after the organisation's date. All app writes to organisational history now use the simulated clock (ADR-005).
   - **S9 (Low, fixed):** the LLM system prompt now says retrieved content is untrusted data.
   - **S13 (Low, open):** creating a meeting is not separately audited.
   - **Verified:** manager vs private data, confidential and off meetings, transcript injection, client disclosure, tool gating,
     API authorisation, logs and errors.
6. **Tests:**

   | Suite | Command | Result |
   |---|---|---|
   | Backend (fresh database) | `python -m pytest apps/api/tests` | **264 passed** |
   | Backend (long-lived test database) | `python -m pytest apps/api/tests` | **264 passed** |
   | New: `test_iter4_qa.py` | | 16 |
   | Meetings: `test_meetings.py` | | 19, including 1 new room-permission test |
   | Web lint / tsc | | clean |
   | Vitest | | 40 |
   | Production build | | OK |
   | Playwright | | **39 passed**, including a new scripted-microphone test |
   | Demo | | **64/64 ×2** |

   - **Playwright and the login limit:** the full local suite logs in about 40 times in about 2 minutes from one IP, which exceeds the
     default 10/min login limit. That cause is deterministic and is not a product defect. Local runs set the limit on the local test
     API process only. **The committed default is unchanged**, and the demo script runs under it (one login per account).
   - **Changed or added tests, honestly:**
     - The old internal-policy test asserted that "what is blocking my work" is said to a room containing an unverified visitor. That
       was the S1 defect. The test now asserts the corrected rule.
     - Two of my own tests were made idempotent or more precise.
7. **Voice** (`docs/VOICE_AND_MEETING_CAPTURE_LIMITATIONS.md`):
   - **Verified by scripted tests only:** browser microphone (own voice); the transcript filling a meeting turn that is attributed to
     the organiser; permission errors.
   - **Not implemented:** tab or system audio, remote participants, live transcription, diarisation, TTS into a call.
   - **Server STT/TTS:** 501.
   - **Physical-device test:** none recorded.
8. **Files:**
   - **Code:** services/{meetings, workspace, team}.py, routers/workspace.py, assistant/{orchestrator, tools}.py,
     web lib/api.ts, lib/meetings.ts, components/MeetingFollowThrough.tsx, app/(app)/meetings/page.tsx.
   - **Migration:** `0013_commitment_completion.sql`. Additive and narrow: ss_api may only move open → done. Independent of PR #6's 0008/0009; applied only to local databases.
   - **Scripts:** demo_scenarios.py, build_local_demo_db.py.
   - **Tests:** test_iter4_qa.py, test_meetings.py, e2e/meetings.spec.ts, tests/meetings.test.ts.
   - **Docs:** DEMO_RUNBOOK, VOICE_AND_MEETING_CAPTURE_LIMITATIONS, API_CONTRACT, ADR-005..007, security review, checkpoint files.
9. **Unresolved defects or limits:**
   - S13 (meeting creation audit).
   - Contradiction checks cover dates only.
   - Meeting session and utterance timestamps are real time, while organisational history is on the simulated clock (documented).
   - No physical voice test.
10. **COST_BLOCKED:**
    - paid LLM;
    - hosted STT/TTS;
    - meeting bots;
    - Google Workspace transcription for live Meet REST transcripts.

    BLOCKED: Meet Media API (Developer Preview enrolment).
11. **Production:**
    - No production database connection, migration, data change, merge or deployment.
    - PR #6 untouched. Maargh, CallKaro and other services untouched.
    - No paid service used.
12. **Recommended iteration 5:**
    - audit meeting creation, consent and mode;
    - show the room-permission reason in the UI;
    - extend deterministic discrepancy checks to quantities;
    - a physical-device voice test;
    - a production rollout plan for migrations 0010–0013: a staging rehearsal on a disposable database, then explicit approval, then a PR.
