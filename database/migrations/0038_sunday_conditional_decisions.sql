-- 0038: conditional meeting decisions (owner-approved policy, round 5).
-- "If the samples look good, we're going with Jaipur." is stored as kind 'conditional_decision', never as an accepted decision:
--   status conditional          the condition has not been confirmed (time passing, silence or a vague "ok" change nothing)
--          accepted             a later line stated the condition was met AND someone committed to the consequence
--          condition_failed     a later line stated the condition was not met
--          withdrawn            the conditional proposal was dropped
--          needs_clarification  the evidence is ambiguous (condition reported met without a go-ahead, consequence restated
--                               without the condition, or a negated condition)
--   condition_text                   the condition, verbatim from the evidence line (`text`)
--   condition_evidence_utterance_id  the line stating the condition met / failed
--   resolved_by_utterance_id         the line that settled it (the go-ahead, the failure, the withdrawal)
--   clarification                    why it needs clarification (a fixed sentence written by the analysis, never transcript words)
-- Tasks that depend on a conditional decision are action items with status 'blocked' and depends_on_utterance_id = the
-- conditional line; they are never open, overdue or a current commitment until the condition is confirmed (then 'open'),
-- and are 'cancelled' when it fails or is withdrawn.
-- kind 'condition_resolution': a line in THIS meeting that settles a conditional decision of an EARLIER meeting
-- (supersedes_utterance_id = the conditional line; status = the outcome). The earlier row is updated from these links by
-- the analysis code (as for cross-meeting supersession in 0034), never deleted.

alter table sd.meeting_outputs drop constraint meeting_outputs_kind_check;
alter table sd.meeting_outputs add constraint meeting_outputs_kind_check
  check (kind in ('summary', 'decision', 'action_item', 'open_question', 'topic', 'proposal', 'withdrawn_decision',
                  'disputed_decision', 'withdrawal', 'conditional_decision', 'condition_resolution'));

alter table sd.meeting_outputs drop constraint meeting_outputs_status_check;
alter table sd.meeting_outputs add constraint meeting_outputs_status_check
  check (status is null or status in ('proposed', 'accepted', 'rejected', 'withdrawn', 'superseded', 'needs_clarification',
                                      'open', 'cancelled', 'conditional', 'condition_failed', 'blocked'));

alter table sd.meeting_outputs add column condition_text text;
alter table sd.meeting_outputs add column condition_evidence_utterance_id bigint;
alter table sd.meeting_outputs add column resolved_by_utterance_id bigint;
alter table sd.meeting_outputs add column depends_on_utterance_id bigint;
alter table sd.meeting_outputs add column clarification text check (clarification is null or length(clarification) <= 300);
alter table sd.meeting_outputs add constraint meeting_outputs_condition_evidence_biz_fk
  foreign key (business_id, condition_evidence_utterance_id) references sd.utterances(business_id, id);
alter table sd.meeting_outputs add constraint meeting_outputs_resolved_by_biz_fk
  foreign key (business_id, resolved_by_utterance_id) references sd.utterances(business_id, id);
alter table sd.meeting_outputs add constraint meeting_outputs_depends_on_biz_fk
  foreign key (business_id, depends_on_utterance_id) references sd.utterances(business_id, id);
alter table sd.meeting_outputs add constraint meeting_outputs_conditional_shape
  check (kind <> 'conditional_decision' or (condition_text is not null and status in
         ('conditional', 'accepted', 'condition_failed', 'withdrawn', 'needs_clarification')));

create index meeting_outputs_depends_on on sd.meeting_outputs (business_id, depends_on_utterance_id)
  where depends_on_utterance_id is not null;

-- cross-meeting confirmation / failure re-derives the earlier meeting's conditional row and its blocked actions
grant update (status, ref_utterance_id, resolved_by_utterance_id, condition_evidence_utterance_id, clarification)
  on sd.meeting_outputs to ss_api;

-- Redaction (0037): the condition is quoted transcript text, so it is masked with the rest of the words. Same function as
-- 0037 with one more whitelisted column (meeting_outputs.condition_text).
create or replace function sd.redact_value(p_business text, p_conversation uuid, p_table text, p_id bigint, p_column text,
                                           p_value jsonb) returns boolean
language plpgsql
security definer
set search_path = pg_catalog
as $$
declare
  kind text;
  old jsonb;
begin
  if p_business is null or p_business is distinct from sd.current_business() then
    raise exception 'redact_value: not scoped to this business' using errcode = 'insufficient_privilege';
  end if;
  if not exists (select 1 from sd.conversations where business_id = p_business and id = p_conversation and redacted_at is not null) then
    raise exception 'redact_value: the conversation is not redacted' using errcode = 'insufficient_privilege';
  end if;
  kind := case p_table || '.' || p_column
    when 'decisions.evidence' then 'jsonb' when 'decisions.uncertainty' then 'text[]' when 'decisions.note' then 'text'
    when 'decision_events.detail' then 'jsonb'
    when 'counter_transactions.uncertainty' then 'text[]'
    when 'meeting_outputs.text' then 'text' when 'meeting_outputs.owner_evidence' then 'text'
    when 'meeting_outputs.condition_text' then 'text'
    when 'memories.content' then 'text' when 'memories.subject' then 'text' when 'memories.source_label' then 'text'
    when 'memory_events.detail' then 'jsonb'
    when 'notifications.title' then 'text' when 'notifications.body' then 'text' when 'notifications.evidence' then 'jsonb'
    when 'actions.title' then 'text' when 'actions.rationale' then 'text' when 'actions.evidence' then 'jsonb'
    when 'actions.payload' then 'jsonb' when 'actions.result' then 'jsonb' when 'actions.error' then 'text'
    when 'action_events.detail' then 'jsonb'
    else null end;
  if kind is null then
    raise exception 'redact_value: % is not redactable', p_table || '.' || p_column using errcode = 'insufficient_privilege';
  end if;
  execute format('select to_jsonb(%I) from sd.%I where business_id = $1 and id = $2 for update', p_column, p_table)
     into old using p_business, p_id;
  if old is not distinct from p_value then
    return false;
  end if;
  if not sd.is_redaction(old, p_value) then
    raise exception 'redact_value: only quoted text can be replaced by the marker' using errcode = 'insufficient_privilege';
  end if;
  if kind = 'text' then
    execute format('update sd.%I set %I = $3 #>> ''{}'' where business_id = $1 and id = $2', p_table, p_column)
      using p_business, p_id, p_value;
  elsif kind = 'text[]' then
    execute format('update sd.%I set %I = array(select jsonb_array_elements_text($3)) where business_id = $1 and id = $2',
                   p_table, p_column) using p_business, p_id, p_value;
  else
    execute format('update sd.%I set %I = $3 where business_id = $1 and id = $2', p_table, p_column) using p_business, p_id, p_value;
  end if;
  return true;
end $$;
revoke all on function sd.redact_value(text, uuid, text, bigint, text, jsonb) from public;
grant execute on function sd.redact_value(text, uuid, text, bigint, text, jsonb) to ss_api;
