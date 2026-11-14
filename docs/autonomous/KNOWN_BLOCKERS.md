# Known blockers

| Blocker | Type | Impact | Safe alternative |
|---|---|---|---|
| Creating a second Supabase project was denied by the permission system | BLOCKED | No isolated production database for new organisations | Local docker databases |
| Cleanup SQL for the local Saanjh copy was denied | BLOCKED | That copy holds probe rows | A disposable clean database (`saanjh_clean_disposable`) |
| Paid LLM, STT/TTS and meeting-bot services | COST_BLOCKED | No hosted speech or LLM | Browser Web Speech API; deterministic planner |
| Production migrations / merge / deploy need explicit authorisation | BLOCKED (by directive) | New features stay local | Local verification only |
| Google Meet live media access: to be researched (the Meet Media API may require enrolment or Workspace) | UNVERIFIED | Possibly no free real-time audio | A browser-tab or microphone companion with explicit consent; provider-agnostic interface |
| ChatGPT reviewer channel: the owner relayed iteration 3 and got a review (15 Nov). Claude's own submission of the iteration 4 report is **unconfirmed**: the Chrome renderer froze while typing. Earlier: no replies to Claude's iteration 1 report. The account sidebar shows "Update payment" (not touched). | PARTIALLY BLOCKED (browser renderer; billing must not be touched) | No external architectural review of iterations 1–2 | Reports saved in `docs/autonomous/reports/`; continue only with work in the approved order; resubmit when the channel works |
| Live meeting audio (remote participants, tab or system audio) and diarisation | NOT IMPLEMENTED / BLOCKED (Meet Media API preview) / COST_BLOCKED (hosted vendors, Workspace transcription) | Demos use typed transcripts and the offline Meet v2 import | `docs/VOICE_AND_MEETING_CAPTURE_LIMITATIONS.md` §12 lists the requirements |
| Physical-device voice test not recorded | UNVERIFIED | Voice claims are limited to scripted-speech tests | `docs/VOICE_DEVICE_TEST.md` procedure |
| Migrations 0010–0013 not applied to production | BLOCKED (needs explicit authorisation) | New features run only locally and in CI | Apply after review; 0013 is independent of PR #6's 0008/0009 (no shared objects) |
| Production duplicate check for `app_users.employee_id` before 0010 (risk R1) | OWNER_APPROVAL_REQUIRED | 0010 cannot be applied to production safely without it | Read-only query by the owner |
| Manager UI for reassignment | NOT BLOCKED (deferred) | Reassignment is API-only on the manager side | Next iteration |
