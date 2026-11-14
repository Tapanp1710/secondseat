# Architecture decisions

## ADR-001: Migration numbering alongside PR #6 (2026-11-15)
- **Facts:**
  - `scripts/migrate.py` applies every `.sql` file not yet applied, in sorted order.
  - It records SHA-256 checksums and rejects edited files.
  - It does not enforce parent/child relationships and accepts gaps.
  - `main` ends at 0007; PR #6 (unmerged) adds 0008 (business extensions) and 0009 (a scenario-kind constraint).
- **Decision:** the people/work schema is `0010_people_work.sql`.
  - It depends only on 0001 (employees, app_users, `tg_reject_mutation`).
  - It touches only its own tables and adds nullable/defaulted columns to `employees` and `app_users`.
  - It contains no schema-wide loops, so it is correct whether or not 0008/0009 exist, and in either application order.
- **Verified:**
  - applied after 0001–0007 on a main-based database (`colleague_dev`);
  - 0001–0010 together with PR #6's 0008/0009, applied in **both** orders (0008→0009→0010, and 0010→0008→0009) on scratch databases: both succeed, with every `ss` table under RLS. The scratch databases were dropped afterwards.
- **Production:** not applied (not authorised).

## ADR-002: Organisation = database (2026-11-15)
- Main is single-organisation per deployment, and PR #6 adds database-per-organisation routing.
- Every employee, project, client and journal row therefore belongs to the organisation that owns the database. Cross-organisation references are physically impossible.
- No `org_id` column is added; a client-supplied organisation identifier is never read (tested).

## ADR-003: Central permission engine (2026-11-15)
- **Module:** `apps/api/secondseat/permissions.py`, with `authorize(conn, principal, action, resource) -> Decision` (deny by default) and `require(...)`.
- **Inputs:** only the session-derived principal and the stored resource. Confidence, transcript text and retrieved content are never inputs.
- **Scopes:** SELF, MANAGER_OF (transitive reporting line), PROJECT_MEMBER, TEAM, ORGANISATION. EXPLICITLY_SHARED is reserved and grants nothing yet, except recorded disclosure approvals.
- **Privacy classes:** private (owner only, never managers or executives) < team < project < organisation.
- **CLIENT_SAFE is an action (`disclose`), not a class.** It requires readability, a client–project link and an `ss.disclosure_approvals` row for that exact item and client.
- **Identity mapping:** `app_users.employee_id` stays nullable, with a unique partial index. Inactive accounts or employees are treated as unmapped.
