SECONDSEAT, ITERATION 0: BASELINE AUDIT REPORT (from Claude Code)

1. Phase: Phase 1 (baseline audit) is complete. Phase 2 (architecture) is proposed below for your review.

2. Completion estimate against the directive's definition of done: about 15%.

3. What I inspected
- Repository branches.
- main @ e0d2880: the production release 7f6b14c plus docs. Render and Vercel are on 7f6b14c.
- PR #6, feat/wovenwhale-synthetic-env @ f88d13e. It is open, CI green and NOT merged. It holds multi-org routing (database per org, signed org claim), business endpoints, a WovenWhale synthetic org, 332 tests and a 120/120 assistant evaluation. I am keeping it separate as instructed.
- Main's API (55 routes), its web pages (overview, operations, alerts, memory, decisions, predictions, scenarios, assistant, voice, admin) and its schema (migrations 0001-0007).

4. Already implemented on main (with tests)
- JWT auth; 4 roles (viewer < analyst < manager < executive), re-read on every request.
- RLS on every table; a least-privilege API role.
- Organisational memory: decisions, meeting summaries, commitments and events, plus notes with epistemic status (stated/observed/inferred) and append-only correction and retraction.
- Decision review: premise challenge, options, a recorded human final decision and its outcome.
- An append-only, hash-chained prediction ledger, independently evaluated against baselines.
- An alerts lifecycle.
- A deterministic assistant with role-gated, Pydantic-validated tools and evidence, plus owner-only conversations.
- Browser speech-to-text and text-to-speech.
- An audit log.

5. Missing for the directive (full matrix in docs/autonomous/FEATURE_MATRIX.md)
- People: teams, reporting lines and manager scope.
- Work: projects, tasks and dependencies.
- Clients: clients, client requests and approved scope.
- Personal work: a work journal and per-employee commitment views.
- Employee workspace: weekly summary, handover and meeting prep.
- Manager console: team-scoped.
- Meetings:
  - live meeting sessions: transcript utterances, speakers and consent;
  - classification (internal / client / confidential / off);
  - internal intervention policy;
  - private client-meeting copilot notifications;
  - provider integration.
- Contradictions across meetings.
- A permission engine with approvals and action orchestration.
- Prompt-injection handling for transcripts.

6. Proposed architecture (modular monolith in the existing FastAPI app; no microservices)
- Migration 0010 (additive; numbered after PR #6's 0008/0009 to avoid collisions):
  - teams, employee_reporting (manager_id), app_users.employee_id required for workspace users;
  - projects, project_members, tasks, task_dependencies;
  - clients, client_requests, project_scope_items;
  - work_journal (append-only entries from tasks, commitments, meetings and notes; provenance and epistemic status);
  - meeting_sessions (mode, consent, organiser), meeting_participants (verified identity: email/user id, or "unverified" with a label);
  - utterances (speaker attribution with a confidence value, timestamp and source);
  - meeting_insights (kind CORRECTION/WARNING/INSIGHT/SUGGESTED_RESPONSE; audience private_to_employee / meeting; evidence; confidence; verified flag);
  - action_requests and action_approvals (permission engine, audit).
- Permission engine: one server-side module, authorize(user, action, resource).
  - Scopes: self; manager-of (via reporting lines); project-member; org role.
  - Privacy classes: private / team / project / org / client_safe.
  - Confidence is never an input to authorisation.
  - Every API query and assistant tool filters through it.
- Meeting pipeline (provider-agnostic): MeetingSource interface → utterances → analyser (deterministic, using evidence from projects, commitments, decisions and client scope) → an intervention policy decides whether to speak, notify privately or stay silent.
  - Transcript text is treated as untrusted data and never grants tools or permissions.
  - The first source would be a "browser companion": the employee's own microphone or tab audio via the Web Speech API, with an explicit consent banner and meeting-type selection. A manual/transcript-paste source supports demos and tests.
  - I will research Google Meet's currently supported APIs (Meet REST API v2 transcripts are post-meeting and Workspace-only; the real-time Meet Media API may require enrolment) before claiming any live Meet integration. No paid bots.
- UI: /me (employee workspace), /team (manager console), /meetings (live companion with mode selection, private insight panel and capture review).

7. Proposed next task (iteration 1)
- Migration 0010 for the people/work/client/journal tables plus the permission engine module and its tests (self vs manager vs other employee; private-conversation non-disclosure; confidence ≠ permission).
- A synthetic "people & projects" seed for the existing demo org, small and deterministic.
- Employee workspace API: my commitments, my journal, my projects/tasks, my blockers, weekly update and handover, all evidence-backed, plus /me UI.

8. Tests on main
- 143 backend test functions; the suite passed in CI before release.
- PR #6 has 332 tests passing (not on this branch).

9. Security implications: new data is person-level, so the permission engine and server-side scoping come first, with negative tests (manager overreach, peer access, cross-org).

10. Database implications: only additive migration 0010; local databases only. No production migration (not authorised).

11. Deployment status: nothing deployed from this branch.

12. Blockers:
- creating a second Supabase project was denied;
- paid STT/LLM/meeting bots are COST_BLOCKED;
- merge and deploy need the owner's approval.

13. Questions for your review:
(a) Is the migration 0010 data model above sufficient, and is anything risky about privacy classes?
(b) Do you agree with the order: permission engine → employee workspace → manager console → meetings?
(c) Any constraint on the meeting-companion approach given there is no paid API?

Please send the next executable engineering prompt.
