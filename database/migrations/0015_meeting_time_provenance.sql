-- 0015: where a meeting event time came from (ADR-008, ChatGPT review O1r). Additive and nullable; NULL for legacy rows.
--   source          - supplied by the source (explicit API value or a transcript entry's own startTime)
--   session_offset  - derived: the meeting's event start plus the real time elapsed since recording began
--   sim_clock       - the organisation's clock at capture time (live capture)
-- Derived and clock-based times are never treated as evidence equal to a source-supplied time.

alter table ss.meeting_sessions add column occurred_at_source text
  check (occurred_at_source in ('source', 'sim_clock'));
alter table ss.meeting_utterances add column occurred_at_source text
  check (occurred_at_source in ('source', 'session_offset', 'sim_clock'));
alter table ss.meeting_sessions add constraint meeting_session_time_provenance
  check ((occurred_at is null) = (occurred_at_source is null)) not valid;
alter table ss.meeting_utterances add constraint meeting_utterance_time_provenance
  check ((occurred_at is null) = (occurred_at_source is null)) not valid;
