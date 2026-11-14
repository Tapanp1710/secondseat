SECONDSEAT, ITERATION 1 RESULTS: AUTHORISATION FOUNDATION AND EMPLOYEE WORKSPACE (from Claude Code)

1. Phase: 3 (employee workspace) is IMPLEMENTED and TESTED (local). Overall completion estimate: about 25%.

2. Branch and commits: feat/org-colleague, from main e0d2880.
- e6d5f78: iteration 1.
- 2d396ce: removes an accidentally committed local file (see 10).
- Pushed; CI result is in item 9. Not merged, not deployed, no PR yet.

3. Migration decision (ADR-001): 0010_people_work.sql.
- The runner (scripts/migrate.py) applies unapplied files in sorted order with checksums; there are no parent links and gaps are accepted.
- 0010 depends only on 0001 and touches only its own tables plus nullable/defaulted columns on employees and app_users. It has no schema-wide loops.
- VERIFIED: applied main 0001-0007 + PR #6's 0008/0009 + 0010 in BOTH orders on scratch databases. Both succeed, with RLS on every table. Scratch databases dropped.
- Production: not applied.

4. Schema (0010):
- teams, team_members (multiple teams per employee);
- employees.manager_id with an acyclic-reporting trigger; employees.active;
- app_users.active; app_users.employee_id stays NULLABLE with a unique partial index;
- projects, project_members;
- tasks, where the assignee must be a project member (trigger) and done ⇔ completed_at;
- task_dependencies: no self-dependency, acyclic (trigger);
- clients, client_projects;
- client_requests: approval_status 'approved' requires approver + timestamp (check);
- project_scope_items: append-only (trigger), supersession by a new row;
- work_journal: append-only (trigger); epistemic_status stated/observed/inferred/unverified; privacy private/team/project/organisation; unique idempotency_key; an observed entry must cite evidence (check);
- disclosure_approvals (item + client + approver).
- Grants: ss_api reads all of these and may only INSERT journal notes.
- Organisation = database (ADR-002): there is no org_id column, and cross-organisation references are physically impossible.

5. Permission engine (apps/api/secondseat/permissions.py)
- authorize(conn, principal, action, resource) -> Decision, deny by default; require() raises 403/404.
- Principal is built from the session user plus the database. Inactive accounts or employees are unmapped.
- Scopes: SELF, MANAGER_OF (transitive reporting line), PROJECT_MEMBER, TEAM, ORGANISATION. EXPLICITLY_SHARED is reserved and grants nothing.
- Private records are owner-only, never visible to a manager or executive.
- Executives may read non-private work.
- CLIENT_SAFE is the action 'disclose'. It needs: the principal can read the project, the client is linked to the project, and a disclosure_approvals row exists for that exact item and client.
- Request parameters, confidence and content are never inputs.
- Manager reads of a report's work are audited (workspace.read_other).

6. Permissions tested (37 new tests, all passing)
- Allowed:
  - own data, including own private;
  - manager → direct report (non-private only);
  - project member;
  - TEAM via multiple teams.
- Denied:
  - peer → another employee's work;
  - manager outside their reporting line;
  - manager or peer → a report's private assistant conversation (404);
  - non-member → project;
  - forged/edited JWT (401);
  - client-supplied org/employee params and headers (ignored);
  - unknown or cross-tenant employee ids;
  - unmapped account (403 unmapped_account, and the assistant says so);
  - disclosure without an approval, of a superseded item, to another client, or by a non-reader;
  - confidence 0.99/1.0 with no authority;
  - private records to manager and executive.
- Scope follows reassignment (and remains transitive).
- Disabled employee or account → unmapped.
- Database integrity (owner, rolled back): self-dependency, dependency cycle, reporting cycle, own manager, non-member assignee, journal update/delete, scope update, observed-without-evidence, approved-without-approver, duplicate identity mapping. All rejected.
- Supersession links without rewriting; duplicate note ingestion is idempotent; the weekly summary is evidence-backed with explicit not_recorded sections; an empty workspace states nothing is recorded; an unapproved client request is never flagged in_approved_scope.

7. APIs:
- GET /api/me/{profile, projects, tasks, commitments, journal, blockers, decisions, deadlines, client-requests, weekly-summary, handover}
- POST /api/me/journal (stated note, idempotent, project must be your own)
- GET /api/employees/{id}/{weekly-summary, journal} (authorised and audited)
- GET /api/projects/{id}/client-view?client_id= (only disclosure-approved items)
- Assistant tools get_my_work{section} and get_colleague_work{person}. A denial reveals nothing about the person's work.
- docs/API_CONTRACT.md updated.

8. UI: /me ("My work" in the nav).
- Sections: overview, weekly summary with basis badges (Verified / Recorded statement / Inference / Unverified) and evidence chips, tasks with waiting-on, blockers, commitments (overdue), deadlines, client requests ("Not approved scope" badge), work history (privacy and epistemic badges; private = "Only you can see this"), handover, add a note, and an "Ask about my work" entry point.
- Loading, empty, error, permission-denied and unlinked-account states; no hardcoded values.

9. Tests (local, isolated database colleague_dev: main migrations + 0010 + Saanjh seed + people/work seed):

| Suite | Result |
|---|---|
| Backend | 218 passed / 0 failed / 0 skipped (181 existing + 37 new) |
| Web lint, tsc | clean |
| Web Vitest | 18 passed |
| Web build | OK |
| Playwright (full) | 31 passed (28 existing + 3 /me) |
| Seed idempotency | 163 then 0 journal inserts |

CI on the pushed branch: GREEN — CI #42 (e6d5f78) and #43 (2d396ce): api, web and secrets jobs succeeded.

10. Security findings:
- Fixed during this iteration: inactive accounts were not rejected. Now enforced at login and on every request.
- MY MISTAKE: commit e6d5f78 accidentally included .demo/wovenwhale_clean.dump, a 3.7 MB synthetic pg_dump from the WovenWhale demo work. main's .gitignore lacked .demo/. It holds synthetic data and bcrypt hashes of the public local demo password only; no credentials. Removed in 2d396ce and .demo/ is now ignored. It remains in branch history because no force-push is allowed.

11. Production changes: none. No production DB connection was opened; no deploy; no money spent.

12. Remaining limitations:
- ss.commitments come from the existing synthetic generator (retail), and few belong to the new demo employees.
- Meeting prep is not done yet.
- Action approvals/orchestration are not done yet.
- Synthetic seed only (Saanjh org, local).
- "Now" = org sim date 2026-11-10.

13. Recommended next iteration: the manager console.
- Team-scoped APIs and /team UI using the same engine: team progress, project health, commitments, delivery risks, blockers and dependencies, client requests (approval queue), decisions awaiting approval, workload, an evidence-backed team summary, manager-overreach tests.
- Plus the action permission model: action_requests / approvals with audit, starting with "approve client request into scope" (which creates the append-only scope item + disclosure).

Then meeting intelligence. Please review and send the iteration 2 prompt.
