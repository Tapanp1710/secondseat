# Next action (iteration 5, from ChatGPT's acceptance of iteration 4)
0. **Clock consistency (found in ChatGPT's check):** meeting sessions, utterances and insights are stamped with the wall clock (e.g. 15 Nov),
   while the organisation's date is 10 Nov. The meetings list and prep's "earlier notes" can show dates after "today".
   - Due and target dates such as 20, 24 and 28 Nov are legitimate future business dates and are fine.
   - Fix: separate capture time (real, for audit) from the event date (sim clock) for meeting records, and show the event date in the UI.
1. **P0:** audit meeting creation, mode and consent (S13): who, project, mode, consent state; no transcript content in the audit record.
   Also test that a meeting can't be created under an inaccessible project (the code returns 403; add an explicit test).
2. **P0:** room-permission explanations in the UI, e.g. "Not said to the room: a participant is not a verified employee". Never name or expose another participant's data.
3. **P0:** more S1 regression tests (role mix, an employee without an account, a deactivated participant).
4. **P1:** deterministic discrepancy classes: revision, confirmation and supersession, for dates and quantities; keep both statements and their provenance.
5. **P2:** physical-device voice test. If Claude can't run it, record it as BLOCKED, physical device validation.
6. **P2, separate release-readiness workstream:** migration dependency audit for 0010–0013 against main, production history and PR #6;
   a staging rehearsal on an authorised no-cost disposable database; a migration approval report. No production migration in iteration 5.
