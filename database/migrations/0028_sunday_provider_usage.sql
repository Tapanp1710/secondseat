-- 0028: Sunday speech-provider usage and per-utterance speech-recognition metadata. Additive and insert-only.
-- * sd.provider_usage: one row per request actually sent to a remote speech provider (Sarvam REST segment or batch job),
--   with the audio duration sent and the outcome. Counts requests, audio seconds and failures per business. No audio,
--   no transcript text, no key.
-- * sd.utterance_stt: the language Sarvam detected (BCP-47), its probability, chunk timestamps (absolute ms on the
--   conversation's audio timeline) and, for diarized batch uploads, the provider's raw speaker id. sd.utterances is
--   immutable, so this lives beside it (one row per utterance at most).

create table sd.provider_usage (
  id               bigint generated always as identity primary key,
  business_id      text not null references sd.businesses(id),
  conversation_id  uuid,
  provider         text not null check (provider ~ '^[a-z_]{1,30}$'),
  api              text not null check (api in ('rest', 'batch')),
  source           text not null check (source in ('live', 'upload')),
  audio_ms         int not null check (audio_ms >= 0),
  outcome          text not null check (outcome in ('ok', 'failed')),
  error_code       text check (error_code is null or error_code ~ '^[a-z_]{1,40}$'),
  created_at       timestamptz not null default now()
);
create index on sd.provider_usage (business_id, created_at);

create table sd.utterance_stt (
  utterance_id          bigint primary key references sd.utterances(id),
  business_id           text not null references sd.businesses(id),
  provider              text not null check (provider ~ '^[a-z_]{1,30}$'),
  model                 text check (model is null or length(model) <= 40),
  language_code         text check (language_code is null or language_code ~ '^[a-z]{2,3}-[A-Z]{2}$'),
  language_probability  numeric(4,3) check (language_probability is null or language_probability between 0 and 1),
  chunks                jsonb not null default '[]'::jsonb check (jsonb_typeof(chunks) = 'array'),
  speaker_id            text check (speaker_id is null or length(speaker_id) <= 20),
  created_at            timestamptz not null default now()
);
create index on sd.utterance_stt (business_id);

create trigger sd_provider_usage_immutable before update or delete on sd.provider_usage for each row execute function ss.tg_reject_mutation();
create trigger sd_utterance_stt_immutable before update or delete on sd.utterance_stt for each row execute function ss.tg_reject_mutation();

revoke all on sd.provider_usage, sd.utterance_stt from public, anon, authenticated;
grant select, insert on sd.provider_usage, sd.utterance_stt to ss_api, ss_seeder;
grant usage on all sequences in schema sd to ss_api, ss_seeder;

do $$
declare t text;
begin
  foreach t in array array['provider_usage', 'utterance_stt'] loop
    execute format('alter table sd.%I enable row level security', t);
    execute format('create policy app_read on sd.%I for select to ss_api, ss_seeder using (true)', t);
    execute format('create policy app_insert on sd.%I for insert to ss_api, ss_seeder with check (true)', t);
  end loop;
end $$;
