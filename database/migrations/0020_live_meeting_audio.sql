-- 0020: live meeting intelligence (feat/live-meeting-intelligence). Additive; depends on 0012-0019.
-- * meeting_audio_streams: one row per capture stream the organiser starts (microphone or a browser tab they choose).
--   Raw audio is NEVER stored: it lives in API process memory only until it is transcribed, then it is dropped.
--   The row records the consent, the declared speaker policy, the transcription provider and counters, never content.
-- * meeting_utterances gains transcript provenance (origin, stream, audio offsets, STT confidence, language, attribution).
-- * meeting_insights gains an explicit epistemic status and the surface the intervention policy chose.
-- * meeting_speaker_mappings: append-only, organiser-confirmed mapping of an utterance to an existing participant.
--   A mapping never changes a participant's identity status.
-- * meeting_captures: blocker / follow_up / commitment_change kinds, and the commitment a change refers to.

create table ss.meeting_audio_streams (
  id                 uuid primary key default gen_random_uuid(),
  session_id         uuid not null references ss.meeting_sessions(id),
  organiser_user_id  uuid not null references ss.app_users(id),
  source_kind        text not null check (source_kind in ('microphone', 'tab_audio')),
  -- organiser_only: the organiser declared that the microphone hears only them (e.g. a headset);
  -- unknown: anything else (shared room microphone, any tab audio). Tab audio is always 'unknown'.
  speaker_policy     text not null check (speaker_policy in ('organiser_only', 'unknown')),
  provider           text not null check (length(provider) between 1 and 60),
  provider_kind      text not null check (provider_kind in ('local_stt', 'development')),
  language           text check (language is null or length(language) between 2 and 16),
  sample_rate        int not null check (sample_rate = 16000),
  capture_consent    boolean not null check (capture_consent),
  audio_retention    text not null default 'memory_only_until_transcribed'
                       check (audio_retention = 'memory_only_until_transcribed'),
  state              text not null default 'active' check (state in ('active', 'paused', 'stopped')),
  stop_reason        text check (stop_reason is null or stop_reason in
                       ('organiser', 'meeting_ended', 'idle_timeout', 'access_revoked', 'provider_failed', 'server_restart')),
  started_at         timestamptz not null default clock_timestamp(),
  stopped_at         timestamptz,
  last_seq           int not null default -1,
  chunks_received    int not null default 0 check (chunks_received >= 0),
  chunks_duplicate   int not null default 0 check (chunks_duplicate >= 0),
  chunks_missing     int not null default 0 check (chunks_missing >= 0),
  segments_final     int not null default 0 check (segments_final >= 0),
  check (source_kind <> 'tab_audio' or speaker_policy = 'unknown'),
  check ((state = 'stopped') = (stopped_at is not null))
);
create index on ss.meeting_audio_streams (session_id);
create index on ss.meeting_audio_streams (organiser_user_id);

alter table ss.meeting_utterances
  add column transcript_origin  text check (transcript_origin is null or transcript_origin in ('typed', 'meet_import', 'live_stt', 'dev_fixture')),
  add column stream_id          uuid references ss.meeting_audio_streams(id),
  add column audio_start_ms     int check (audio_start_ms is null or audio_start_ms >= 0),
  add column audio_end_ms       int,
  add column stt_confidence     numeric(3,2) check (stt_confidence is null or stt_confidence between 0 and 1),
  add column language           text check (language is null or length(language) between 2 and 16),
  add column attribution_source text check (attribution_source is null or attribution_source in
                                  ('organiser_selected', 'device_owner_declared', 'unknown', 'meet_import')),
  add constraint meeting_utterances_audio_span check (audio_end_ms is null or audio_start_ms is null or audio_end_ms >= audio_start_ms),
  add constraint meeting_utterances_live_has_stream check (transcript_origin not in ('live_stt', 'dev_fixture') or stream_id is not null);
create index on ss.meeting_utterances (stream_id);

alter table ss.meeting_insights
  add column epistemic_status text check (epistemic_status is null or epistemic_status in ('verified', 'inferred', 'unresolved', 'ignored')),
  add column surface          text check (surface is null or surface in ('room', 'private_alert', 'private_quiet'));
alter table ss.meeting_insights drop constraint meeting_insights_room_decision_check;
alter table ss.meeting_insights add constraint meeting_insights_room_decision_check
  check (room_decision in ('room', 'client_mode', 'confidential_mode', 'unverified_participant', 'personal_data', 'role',
                           'project_access', 'low_confidence', 'private_by_policy', 'cooldown'));

alter table ss.meeting_captures drop constraint meeting_captures_kind_check;
alter table ss.meeting_captures add constraint meeting_captures_kind_check
  check (kind in ('commitment', 'decision', 'client_request', 'blocker', 'follow_up', 'commitment_change'));
alter table ss.meeting_captures add column related_commitment_id int references ss.commitments(id);
create index on ss.meeting_captures (related_commitment_id);

create table ss.meeting_speaker_mappings (
  id              bigint generated always as identity primary key,
  session_id      uuid not null references ss.meeting_sessions(id),
  utterance_id    bigint not null references ss.meeting_utterances(id),
  participant_id  int not null references ss.meeting_participants(id),
  confirmed_by    uuid not null references ss.app_users(id),
  confirmed_at    timestamptz not null default clock_timestamp()
);
create index on ss.meeting_speaker_mappings (session_id);
create index on ss.meeting_speaker_mappings (utterance_id, id);
create index on ss.meeting_speaker_mappings (participant_id);
create index on ss.meeting_speaker_mappings (confirmed_by);
create trigger meeting_speaker_mappings_immutable before update or delete on ss.meeting_speaker_mappings
  for each row execute function ss.tg_reject_mutation();

-- ───────────────────────── grants and RLS ─────────────────────────
revoke all on ss.meeting_audio_streams, ss.meeting_speaker_mappings from public, anon, authenticated;
grant select, insert on ss.meeting_audio_streams, ss.meeting_speaker_mappings to ss_api;
grant select on ss.meeting_audio_streams, ss.meeting_speaker_mappings to ss_seeder;
grant update (state, stop_reason, stopped_at, last_seq, chunks_received, chunks_duplicate, chunks_missing, segments_final)
  on ss.meeting_audio_streams to ss_api;
-- An organiser-confirmed speaker mapping may set the owner of a still-proposed capture (enforced in the API and by the
-- trigger below: only while proposed, and only to the mapped participant's verified employee).
grant update (owner_employee_id) on ss.meeting_captures to ss_api;

create or replace function ss.tg_capture_owner_only_while_proposed() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.owner_employee_id is distinct from old.owner_employee_id then
    if old.status <> 'proposed' then
      raise exception 'capture owner can change only while proposed';
    end if;
    if new.owner_employee_id is not null and not exists (
         select 1 from ss.meeting_participants mp
         where mp.session_id = new.session_id and mp.employee_id = new.owner_employee_id
           and mp.identity_status = 'verified' and not mp.external) then
      raise exception 'capture owner must be a verified internal participant of the meeting';
    end if;
  end if;
  return new;
end $$;
create trigger meeting_captures_owner_while_proposed before update on ss.meeting_captures
  for each row execute function ss.tg_capture_owner_only_while_proposed();

do $$
declare t text;
begin
  foreach t in array array['meeting_audio_streams', 'meeting_speaker_mappings'] loop
    execute format('alter table ss.%I enable row level security', t);
    execute format('create policy app_read on ss.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy api_insert on ss.%I for insert to ss_api with check (true)', t);
  end loop;
end $$;
create policy api_update on ss.meeting_audio_streams for update to ss_api using (true) with check (true);
