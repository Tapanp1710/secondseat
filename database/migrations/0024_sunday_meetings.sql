-- WovenWhale meeting intelligence v2: each derived row records how it was produced and why an owner was assigned.
alter table sd.meeting_outputs add column if not exists method text not null default 'rule-based-v2';
alter table sd.meeting_outputs add column if not exists owner_evidence text
  check (owner_evidence is null or owner_evidence in ('speaker', 'addressed', 'named'));
create index if not exists meeting_outputs_open_actions on sd.meeting_outputs (business_id, kind, due_on);
