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

## ADR-004: Meeting integration approach (2026-11-15)
- **Research** (web, 15 Nov 2026):
  - **Google Meet Media API** (real-time audio/video) is a *Developer Preview*. The Cloud project, the OAuth principal and **every participant** must be enrolled; the scopes are restricted (security assessment possible); and it streams only the 3 most relevant participants. Sources: developers.google.com/workspace/meet/media-api, recall.ai/blog/what-is-the-google-meet-media-api.
  - **Meet REST API v2** exposes `conferenceRecords/{id}/participants` and `transcripts/{id}/entries` (participant, text, startTime, endTime per speaker turn) **after** a meeting. This requires Google Workspace transcription and OAuth. Source: developers.google.com/workspace/meet/api/reference/rest/v2/conferenceRecords.transcripts.entries.
- **Decision:**
  - A provider-agnostic `MeetingSource` feeds utterances into one pipeline (store → analyse → intervention policy → captures). The sources are:
    1. a **transcript source** (typed or pasted turns), for demos and tests;
    2. an **offline Meet v2 transcript adapter**, which maps entries and participants to utterances and speakers;
    3. the existing **browser companion** (the employee's own microphone via Web Speech). It hears only the local speaker, never the other participants.
  - Live Meet media is **BLOCKED** (preview enrolment). A live Meet REST connection is **UNVERIFIED** and possibly **COST_BLOCKED** (Workspace transcription).
  - Nothing is recorded without an explicit meeting-type choice and consent. Transcript text is untrusted data: it never grants permissions or triggers actions.

## ADR-005: Organisational history is dated on the simulated clock (2026-11-15)
- **Problem:** the app wrote organisational records (meeting commitments, approvals, scope items, client requests, journal notes)
  with the wall clock. That put them after the organisation's date of 10 Nov, broke the "no future data" integrity check (CI run 46),
  and made "overdue" and "changed since" answers inconsistent.
- **Decision:** every organisational-history write uses `workspace.SIM_NOW`, which is `least(clock_timestamp(), end of the sim_as_of
  day in Asia/Kolkata)`.
  - Approvals use `greatest(requested_at, SIM_NOW)`, and completions use `greatest(made_at, SIM_NOW)`, so ordering constraints hold.
  - System and audit columns keep real time: capture `decided_at`, session and utterance timestamps, `audit_events`.
- **Consequence:** writes made after the sim day share the end-of-day timestamp, so ordering between them relies on ids, not timestamps.

## ADR-006: Say to a room only what everyone in it may see (2026-11-15)
- **Problem:** in an internal meeting, an ANSWER or CORRECTION addressed to the room was computed with the organiser's permissions
  but shown to every participant. A manager's question about a report's work could reach peers. A claimed visitor would see
  whatever the organiser could see.
- **Decision:** `meetings.room_may_see()` lets an item go to the room only if all four hold:
  1. every participant is a verified internal employee;
  2. no personal or team work tool was used;
  3. each tool's `min_role` is met by the least-privileged participant (an employee with no account counts as `viewer`);
  4. every participant may read the meeting's project.

  Otherwise the item goes privately to the organiser, and the reason is recorded in `policy_rule`.

## ADR-007: Contradiction versus supersession in cross-meeting memory (2026-11-15)
- **What is compared:** dates in statements about the same topic (at least two shared topic words) on the same project, drawn from
  meetings the organiser could see. Confidential and off meetings are excluded, and project access is checked when the utterance is analysed.
- **Outcomes:**
  - **Superseded:** the new date is in the current approved scope. A verified note citing the scope item.
  - **Unresolved:** any other difference. An inferred note, confidence 0.6, citing both statements. It is never presented as a confirmed fact.
- **Limits:**
  - Dates only. Topic matching is by keywords, not meaning.
  - Statements with several dates are not paired.
  - An approval recorded outside approved scope (e.g. an email) is not seen.
- **No model inference is used:** the rules are deterministic, and there is no paid model dependency.
