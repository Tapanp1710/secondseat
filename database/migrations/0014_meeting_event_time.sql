-- 0014: event time for meeting records (ADR-008). Additive and nullable.
-- started_at / spoken_at stay the real recorded time and are never altered. occurred_at is when the meeting or statement
-- happened on the organisation's clock. Rows written before this migration keep occurred_at NULL; readers fall back to
-- the recorded time and say so (time_basis = 'recorded'). No existing row is rewritten.

alter table ss.meeting_sessions add column occurred_at timestamptz;
alter table ss.meeting_utterances add column occurred_at timestamptz;

-- An utterance cannot happen before its meeting started (on the event timeline).
create or replace function ss.tg_utterance_event_time() returns trigger language plpgsql set search_path = ss, pg_temp as $$
declare s_occ timestamptz;
begin
  if new.occurred_at is not null then
    select occurred_at into s_occ from ss.meeting_sessions where id = new.session_id;
    if s_occ is not null and new.occurred_at < s_occ then
      raise exception 'an utterance cannot occur before its meeting' using errcode = '23514';
    end if;
  end if;
  return new;
end $$;

create trigger utterance_event_time before insert on ss.meeting_utterances
  for each row execute function ss.tg_utterance_event_time();

create index meeting_utterances_event_idx on ss.meeting_utterances (session_id, occurred_at);
