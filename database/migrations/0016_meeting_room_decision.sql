-- 0016: why an insight was (not) said to the room (ADR-006, overnight T3). Additive, nullable for legacy rows.
-- The code names a reason class only; it never identifies which participant caused a restriction.
alter table ss.meeting_insights add column room_decision text
  check (room_decision in ('room', 'client_mode', 'confidential_mode', 'unverified_participant', 'personal_data', 'role',
                           'project_access', 'low_confidence', 'private_by_policy'));
