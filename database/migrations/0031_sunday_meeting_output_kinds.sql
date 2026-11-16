-- 0031: meeting outputs keep proposals and withdrawn decisions apart from decisions.
-- The extractor distinguishes five kinds of statement; until now only decisions, action items and open questions were
-- stored, so a proposal nobody agreed to and a decision withdrawn later in the same meeting were silently dropped.
-- kind 'proposal'            : suggested, not agreed (never a decision, never remembered as a fact)
-- kind 'withdrawn_decision'  : decided, then withdrawn in the same meeting; ref_utterance_id is the withdrawing line
-- For a ratified decision ("I agree", "sounds good, let's do it"), ref_utterance_id is the agreeing line.
-- Every existing reader filters by explicit kinds, so the new kinds reach none of them unless they ask for it.

alter table sd.meeting_outputs drop constraint meeting_outputs_kind_check;
alter table sd.meeting_outputs add constraint meeting_outputs_kind_check
  check (kind in ('summary', 'decision', 'action_item', 'open_question', 'topic', 'proposal', 'withdrawn_decision'));

alter table sd.meeting_outputs add column ref_utterance_id bigint references sd.utterances(id);
alter table sd.meeting_outputs add constraint meeting_outputs_ref_utterance_biz_fk
  foreign key (business_id, ref_utterance_id) references sd.utterances(business_id, id);
