-- 0039: Kaira round 6, meeting deadlines and blockers (owner policy).
-- due_text: a vague or relative deadline ("next week", "agle hafte tak", "end of month", "jaldi") kept verbatim. Such an
--   action has due_on null (a made-up date is never stored, so it is never overdue); only expressions that pin a day give
--   due_on. Quoted transcript text: masked with the rest of the words on redaction (redact_value below).
-- kind 'blocker': a line stating that a task or decision cannot proceed until something else happens ("we can't launch until
--   the fabric arrives", "tab tak nahi jab tak budget approve na ho"). text = the line (verbatim), condition_text = what it
--   waits on (verbatim, may be null), ref_utterance_id = the task or decision it blocks when that is clear (else null).
--   A task it blocks is an action_item with status 'blocked' and depends_on_utterance_id = the blocker line: never open or
--   overdue. (Tasks blocked by a conditional decision keep pointing at the conditional_decision row, as in 0038.)

alter table sd.meeting_outputs add column due_text text check (due_text is null or length(due_text) <= 200);
alter table sd.meeting_outputs add constraint meeting_outputs_due_text_shape check (due_text is null or due_on is null);

alter table sd.meeting_outputs drop constraint meeting_outputs_kind_check;
alter table sd.meeting_outputs add constraint meeting_outputs_kind_check
  check (kind in ('summary', 'decision', 'action_item', 'open_question', 'topic', 'proposal', 'withdrawn_decision',
                  'disputed_decision', 'withdrawal', 'conditional_decision', 'condition_resolution', 'blocker'));

-- Redaction: same function as 0038 with one more whitelisted column (meeting_outputs.due_text).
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
    when 'meeting_outputs.condition_text' then 'text' when 'meeting_outputs.due_text' then 'text'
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
