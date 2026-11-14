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

## ADR-008: One organisation clock; event time vs recorded time (2026-11-15, overnight T1)
- **Clock:** `apps/api/secondseat/clock.py` is the single source of "now" on the business timeline.
  - `org_tz` comes from `org_settings.timezone` (default Asia/Kolkata; invalid values fall back safely).
  - `sim_today` is `sim_as_of`.
  - `sim_now = min(real now, end of the sim day in org tz − 1 s)`.
  - `SIM_NOW` is the SQL form; it reads the timezone from `org_settings`.
  - `workspace.SIM_NOW` and the workspace day boundaries now use it.
- **Semantics:**
  - **Recorded time** is real and never altered: `started_at`, `spoken_at`, `created_at`, `decided_at`, `audit_events.at`.
  - **Event time** is when the business event happened on the org clock: `occurred_at` (meetings and utterances, migration 0014), `made_at`, `approved_at`, …
  - **Business dates** (due and delivery dates) may be in the future.
- **Late ingestion:**
  - A session may state `occurred_at`. An utterance may state `occurred_at` within [meeting start, sim_now].
  - The Meet import maps `startTime`.
  - A future or pre-meeting time, or one with no timezone, is **rejected (422)**, never clamped. One bad import entry means nothing is imported.
- **Default utterance time:** meeting event start plus the real time elapsed since recording began, capped at sim_now. A late-ingested meeting's turns therefore stay on its day.
- **Ordering:** cross-meeting memory compares only statements whose event time is earlier than the current statement's, latest first, with id as the tiebreak. Delayed ingestion of an older meeting can no longer pose as the newest statement.
- **Legacy rows:** rows written before 0014 keep `occurred_at` NULL and are shown as `time_basis: recorded`. Nothing is backfilled.
- **Display:** the web shows event time in the org timezone, plus "recorded <day>" when the recording day differs.
- **Out of scope (documented):**
  - The forecasting ledger keeps its IST cutoffs; changing them would alter append-only predictions.
  - Decision-room `final_decided_at` and `outcome_recorded_at` are recorded time; they are not used for overdue maths.
  - There is no meeting scheduling feature, so there is no `scheduled_at`.
- **Corrections after ChatGPT review O1r (T1b):**
  - **Provenance** (migration 0015): `occurred_at_source` is one of `source` (supplied), `session_offset` (derived: meeting start +
    recorded elapsed) or `sim_clock` (org clock at capture). It is exposed as `time_source`. A derived time is never presented as source evidence.
  - **Comparison:** by event time only when both statements have one; otherwise by recording time.
    - Statements with event chronology are preferred; recording-only (legacy) statements are a labelled fallback.
    - Each unresolved insight states its temporal certainty: event times on both, tied organisation time ordered by recording, or
      only a recording time.
  - **Monotonicity** of `sim_now` holds only while `sim_as_of` and the timezone are unchanged (tested). There is no persistent monotonic clock.
  - **Meet import:**
    - Atomic, in one transaction. All entries are validated first, and the error lists entry ids without their text.
    - Idempotent: keys are a SHA-256 of the source entry id. The previous key used Python's per-process `hash()`, so a re-import
      in another process would have duplicated utterances.
  - **Negative elapsed time** for the derived default is rejected.
  - **Session end:** turns can't be added after a meeting ends (409), so no event-time end bound is needed yet.
- **Candidate pools:** event-time and recording-only statements are queried separately (T3 fix).
  - Before this, a 300-row limit over a mixed ordering let a large event-time history silently crowd out the legacy fallback.
  - **Remaining limit:** within a pool, only the 300 most recent statements on the project are compared (keyword topic matching is done in Python).

## ADR-007 addendum: discrepancy classes for dates and quantities (overnight T5)
- **Facts compared:**
  - one date;
  - one quantity per unit (units, pieces/pcs, shirts, kurtas, cartons, boxes, metres, kg, sets, dozens).
  - A statement with several values of one kind, including an alternative or range ("30 or 40 boxes", "30–40 boxes"), is ambiguous for that kind and is never paired on it.
  - Different units are different facts.
- **Classes**, compared against the most recent earlier comparable statement on the same project (at least two shared topic words):
  - **consistent:** the same value, said in a different meeting. A private note, inferred; agreement is not verification. Silent within the same meeting.
  - **superseded:** a different value that is in the current approved scope. A verified change citing the scope item.
  - **unresolved:** any other different value. Inferred, confidence 0.6, both statements cited.
  - **unresolved, announced revision:** the speaker says the value changed (moved, revised, postponed, …) but there is no approved record.
- **SecondSeat never picks the authoritative value.** Temporal certainty is stated on each note.
