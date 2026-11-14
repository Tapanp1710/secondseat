-- 0017: 'unknown' event-time provenance for legacy rows (ChatGPT review O2r).
-- Sessions written after 0014 but before 0015 have occurred_at but no occurred_at_source. 0015's NOT VALID constraint
-- would still reject a later update of such a row (e.g. ending the meeting), so they are classified 'unknown' here and
-- the constraint is validated. The event time itself is not changed. Utterances are append-only (never updated), so
-- their legacy rows keep a NULL source; readers report them as 'unknown'.

alter table ss.meeting_sessions drop constraint meeting_sessions_occurred_at_source_check;
alter table ss.meeting_sessions add constraint meeting_sessions_occurred_at_source_check
  check (occurred_at_source in ('source', 'sim_clock', 'unknown'));
alter table ss.meeting_utterances drop constraint meeting_utterances_occurred_at_source_check;
alter table ss.meeting_utterances add constraint meeting_utterances_occurred_at_source_check
  check (occurred_at_source in ('source', 'session_offset', 'sim_clock', 'unknown'));

update ss.meeting_sessions set occurred_at_source = 'unknown' where occurred_at is not null and occurred_at_source is null;
alter table ss.meeting_sessions validate constraint meeting_session_time_provenance;
