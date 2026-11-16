-- Owner decisions 1 and 2 (Kirana): every counter decision says, in a machine-readable field, whether the customer
-- agreed to the terms it carries.
--   agreed              the other party accepted these exact terms in the conversation
--   not_agreed          the conversation ended with a price quoted but never accepted (the decision is labelled
--                       "Not agreed"; confirming it requires the owner to state the explicit terms)
--   revised_unaccepted  a price was revised after an earlier agreement and the new price has not been accepted yet
--                       (the decision is reopened as needs_clarification; the earlier approval is invalid)
-- Rows written before this migration were proposals of agreed terms, except the ones whose uncertainty says the final
-- price was not agreed; those are backfilled as not_agreed.
alter table sd.decisions add column agreement text not null default 'agreed'
  check (agreement in ('agreed', 'not_agreed', 'revised_unaccepted'));

update sd.decisions set agreement = 'not_agreed'
 where exists (select 1 from unnest(uncertainty) x where x ilike '%final price was not agreed%'
                                                     or x ilike '%new price is not agreed yet%');

grant update (agreement) on sd.decisions to ss_api;

-- Decision history for price revisions (old and new price, evidence utterance ids), the customer's acceptance of a revised
-- price, and a revision heard after the sale was already recorded (a clarification item only: nothing is re-executed).
alter table sd.decision_events drop constraint decision_events_action_check;
alter table sd.decision_events add constraint decision_events_action_check
  check (action in ('created', 'updated_by_conversation', 'deferred', 'clarification_requested', 'edited', 'confirmed',
                    'rejected', 'stale', 'superseded', 'price_revised', 'revision_accepted', 'revised_after_completion'));
