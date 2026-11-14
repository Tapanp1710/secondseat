## **Architecture review: Iteration 0**

**I approve the proposed direction, with four important changes before implementation.**

1\. **Do not make&#x20;**`app_users.employee_id`**&#x20;mandatory immediately.** Existing accounts need a safe identity-mapping and backfill process. Introduce it as nullable first, enforce uniqueness and organisation ownership, then make it mandatory only after every applicable account has been mapped.

2\. **Resolve the migration sequence before creating migration 0010.** Main currently ends at 0007, while PR #6 contains 0008 and 0009 on a separate branch. Creating 0010 on main without those dependencies could break migration ordering. Inspect both migration histories and establish a safe integration strategy. Do not merge PR #6.

3\. **Treat&#x20;**`client_safe`**&#x20;as an explicit publication permission, not an ordinary privacy class.** An internal fact must never become client-visible merely because it is relevant. Client-facing disclosure requires an authorised source, explicit disclosure eligibility and permission for that particular audience.

4\. **Make the permission engine the first implementation priority.** Every API, assistant tool, memory retrieval and manager query must use server-side authorisation. Frontend hiding is not security.

The proposed order is correct:

**Permission engine → employee workspace → manager console → meeting intelligence → real-time meeting participation.**

One additional constraint: using the employee's microphone does not necessarily capture other meeting participants, especially when headphones are connected. Browser speech recognition is not proof of a working Google Meet integration. Start with a reliable transcript-based demonstration and investigate supported live capture separately.

## **Iteration 1 — executable Claude Code prompt**

# SECONDSEAT — ITERATION 1: AUTHORISATION FOUNDATION AND EMPLOYEE WORKSPACE

You have received architectural review of Iteration 0.

Your next assignment is to implement the first secure, usable employee-intelligence foundation.

Do not merely produce another architecture document. Inspect, implement, test, document and report verified results.

## 1. APPROVED SCOPE

Implement:

1. A central server-side permission engine.
2. People and organisational structure.
3. Projects, tasks and dependencies.
4. Client and approved-scope data structures.
5. Evidence-backed personal work journal.
6. Employee workspace APIs.
7. Initial `/me` employee interface.
8. Deterministic synthetic demonstration data.
9. Comprehensive security and regression tests.

Do not implement the manager console or real-time meeting bot in this iteration. Prepare the architecture so those features can use the same authorisation system.

## 2. FIRST: REVALIDATE THE REPOSITORY

Before changing anything:

- Check the current branch and working tree.
- Preserve uncommitted changes.
- Verify the current main commit.
- Inspect PR #6 and its current migration files without merging it.
- Inspect migration 0001–0007 on main.
- Inspect migrations 0008 and 0009 on PR #6.
- Inspect the migration runner and checksum mechanism.
- Inspect the existing user, organisation, role, memory, commitment, meeting and audit models.
- Inspect the current authentication and RLS implementation.
- Read the existing autonomous project reports.

Do not rely on the previous audit if the repository has changed.

Create a dedicated feature branch from the current approved base.

## 3. CRITICAL MIGRATION REQUIREMENT

Do not create migration 0010 until its position in the migration graph is established.

Main currently ends at 0007. PR #6 contains 0008 and 0009 but remains unmerged.

You must not create a migration that assumes unavailable parent migrations.

Determine:

- Whether migrations are strictly sequential.
- Whether 0008 and 0009 depend on one another.
- Whether the proposed people/work/client schema depends on PR #6.
- Whether the migration runner accepts gaps.
- How future integration can avoid migration collisions.

Choose the safest reversible strategy.

If migration numbering cannot safely be resolved, implement and test the schema in an isolated local development database without creating a misleading production migration.

Do not alter production.

Do not merge PR #6.

Do not reset or truncate any database.

## 4. PEOPLE AND ORGANISATIONAL STRUCTURE

Implement the minimum viable schema for:

- Teams.
- Employee records.
- Reporting relationships.
- Employee-to-team memberships.
- Project membership.
- User-to-employee identity mapping.

Requirements:

- Every employee belongs to an organisation.
- Employee identifiers must be organisation-scoped.
- Reporting relationships must not cross organisations.
- Prevent circular reporting relationships.
- Support employees with no manager.
- Support multiple project memberships.
- Avoid assuming that every employee has exactly one team.
- Preserve existing authentication identities.

### Important identity requirement

Do not immediately make `app_users.employee_id` NOT NULL.

First introduce a nullable mapping.

Implement a safe process to associate existing authenticated accounts with employee records.

Test:

- Unmapped account.
- Valid mapping.
- Duplicate mapping.
- Cross-organisation mapping.
- Disabled employee.
- Deleted or inactive account.

Only enforce mandatory mapping after a verified backfill strategy exists.

## 5. PROJECT, TASK AND CLIENT DATA

Implement:

### Projects

- Organisation.
- Name.
- Description.
- Status.
- Owner.
- Dates.
- Relevant team and membership.

### Tasks

- Project.
- Title and description.
- Assigned employee.
- Status.
- Priority.
- Due date.
- Completion metadata.

### Dependencies

- Source task.
- Dependent task.
- Dependency type.
- Status.

Prevent:

- Cross-organisation references.
- Self-dependencies.
- Circular dependency graphs.
- Invalid task ownership.

### Clients

- Organisation.
- Name.
- Status.
- Permitted project relationships.

### Client requests

- Client.
- Project.
- Request description.
- Source evidence.
- Status.
- Approval status.
- Responsible owner.

### Project scope

- Approved scope items.
- Approval identity.
- Approval timestamp.
- Source evidence.
- Supersession history.

Do not treat an unapproved client request as approved project scope.

## 6. CENTRAL PERMISSION ENGINE

This is the most important part of the iteration.

Create one reusable server-side authorisation module.

Proposed interface:

`authorize(user, action, resource)`

Adapt this interface to the existing codebase rather than introducing unnecessary abstraction.

Support:

### Scopes

- SELF
- MANAGER_OF
- PROJECT_MEMBER
- TEAM
- ORGANISATION
- EXPLICITLY_SHARED

### Privacy classifications

- PRIVATE
- TEAM
- PROJECT
- ORGANISATION
- CLIENT_SAFE

Important: CLIENT_SAFE must not automatically mean that the information can be disclosed to every client.

It must additionally require:

- An explicitly eligible disclosure source.
- The correct client or audience.
- An authorised disclosure action.
- Any required approval.

### Permission principles

1. Deny by default.
2. Enforce on the backend.
3. Never rely on frontend visibility.
4. Never allow client-supplied organisation IDs to override authenticated organisation identity.
5. Never allow confidence to grant permission.
6. Never let a transcript or retrieved document grant permissions.
7. Never allow a manager to access all employee information by default.
8. Never allow one employee to access another employee's private conversations.
9. Apply the same policy to API endpoints and assistant tools.
10. Record consequential access and actions in the existing audit system.

### Required negative tests

- Employee accessing own information: allowed.
- Employee accessing another employee's private information: denied.
- Manager accessing authorised direct-report work information: allowed.
- Manager accessing an unrelated employee's private conversation: denied.
- Manager accessing an employee outside their reporting scope: denied.
- Project member accessing authorised project information: allowed.
- Non-member accessing restricted project information: denied.
- Forged organisation ID: denied.
- Cross-tenant employee ID: denied.
- Unmapped identity: safely denied for employee-specific operations.
- Client-safe information without disclosure approval: denied.
- High-confidence request without authority: denied.

Test both positive and negative cases.

## 7. EMPLOYEE WORK JOURNAL

Implement an append-only work journal.

Journal entries may originate from:

- Tasks.
- Commitments.
- Meetings.
- Decisions.
- Employee-authored notes.
- Verified project events.

Each entry must include:

- Organisation.
- Employee.
- Event type.
- Event timestamp.
- Recorded timestamp.
- Source type.
- Source identifier.
- Evidence reference.
- Epistemic status.
- Privacy classification.
- Relevant project.
- Relevant client where applicable.

Support:

- STATED.
- OBSERVED.
- INFERRED.
- UNVERIFIED.

Do not silently convert an inference into a verified fact.

### Important data-integrity requirements

Do not duplicate existing commitments, meeting summaries or decisions unnecessarily.

Prefer references to authoritative source records.

Use idempotency keys for ingestion.

Corrections should create new linked records rather than silently rewrite historical journal entries.

Do not create journal entries from arbitrary LLM-generated statements without source attribution.

## 8. EMPLOYEE WORKSPACE API

Implement employee-specific endpoints following existing routing and response conventions.

Required capabilities:

- My profile.
- My projects.
- My assigned tasks.
- My commitments.
- My work journal.
- My blockers.
- My recent decisions.
- My weekly work summary.
- My handover summary.
- My upcoming deadlines.

Every result must be permission-filtered.

### Weekly summary

Generate a deterministic evidence-backed summary containing:

- Completed work.
- Work in progress.
- Outstanding tasks.
- Commitments.
- Blockers.
- Relevant decisions.
- Upcoming deadlines.

Do not fabricate progress or completion.

If information is unavailable, state that it is unavailable.

### Handover

Generate a handover containing:

- Active projects.
- Outstanding tasks.
- Commitments.
- Dependencies.
- Known blockers.
- Relevant decisions.
- Client requests where the employee has permission.

Distinguish verified facts from inferred information.

## 9. EMPLOYEE INTERFACE

Implement `/me` using the existing frontend conventions.

It should provide:

1. Personal overview.
2. Current projects.
3. My tasks.
4. My commitments.
5. Blockers.
6. Recent work history.
7. Weekly summary.
8. Handover preparation.
9. Employee AI assistant entry point.

Use real API data.

Do not hardcode demonstration values into the UI.

Provide:

- Loading states.
- Empty states.
- Error states.
- Permission-denied states.
- Clear source attribution where relevant.

Keep the design consistent with the existing SecondSeat interface.

## 10. SYNTHETIC DEMONSTRATION DATA

Create a small deterministic dataset for the existing demo organisation.

Do not seed production.

Do not overwrite existing records.

Include:

- Multiple employees.
- A manager and reporting relationships.
- Multiple teams.
- Projects.
- Project memberships.
- Tasks.
- Dependencies.
- At least one blocker.
- Client records.
- Approved and unapproved client requests.
- Work journal entries.

Include scenarios that prove:

- An employee can retrieve their own work.
- A manager can retrieve authorised team work.
- A peer cannot retrieve private employee data.
- An unapproved client request is not presented as approved scope.
- Weekly summaries contain only supported facts.

Use idempotent seed logic.

Keep the synthetic data isolated from WovenWhale and production data.

## 11. TESTING

Run:

- Existing backend regression tests.
- Permission-engine unit tests.
- Organisation-isolation tests.
- Database constraint tests.
- Employee API tests.
- Assistant permission tests.
- Work-journal integrity tests.
- Frontend unit tests.
- Type checks.
- Lint.
- Production build.
- Relevant browser tests.

Add tests for:

- Empty data.
- Missing employee mapping.
- Multiple teams.
- Manager scope changes.
- Reassigned employees.
- Superseded journal entries.
- Duplicate ingestion.
- Invalid dependencies.
- Client disclosure restrictions.

Fix regressions introduced by your changes.

Do not disable or weaken existing tests to obtain a passing result.

## 12. CHATGPT COLLABORATION

After implementation and verification, use the existing Chrome session to report to ChatGPT.

Include:

1. Branch and commit.
2. Migration decision and rationale.
3. Schema changes.
4. Permission-engine design.
5. Exact permissions tested.
6. API endpoints.
7. UI functionality.
8. Synthetic dataset details.
9. Test results.
10. Security findings.
11. Production changes (expected: none).
12. Remaining limitations.
13. Recommended next iteration.

Do not fabricate ChatGPT responses.

Wait for actual architectural feedback before making any major changes outside this scope.

## 13. CONTINUATION

After submitting your report:

- Read ChatGPT's next instructions.
- Continue to the next approved engineering iteration.
- Maintain all checkpoint files.
- Preserve the working branch.
- Do not merge.
- Do not deploy.
- Do not spend money.

If Chrome or ChatGPT becomes unavailable, save the report, update the checkpoint and continue only with already approved safe tasks.

Do not claim completion based on a successful build alone.

## 14. SUCCESS CRITERIA

Iteration 1 is complete only when:

- The permission engine exists and is used by backend operations.
- Negative access tests pass.
- Employee records and identity mapping work safely.
- Projects, tasks and dependencies work.
- The work journal is evidence-backed and append-only.
- Employee workspace APIs work.
- `/me` displays real data.
- Weekly summaries are evidence-backed.
- Handover generation works.
- Existing tests remain green.
- No production database has been modified.
- No paid services have been used.
- All work is documented and reported.

START IMPLEMENTATION NOW.

Do not return another proposal in place of implementation.

**Next expected milestone:** a working employee workspace with real, permission-filtered work history—not another dashboard prototype.