-- 0030: Sunday composite (business_id, id) foreign keys. A child row can no longer point at another business's parent row:
-- every reference that was by id only gets a second foreign key over (business_id, x_id) → parent(business_id, id).
-- The id-only foreign keys stay (harmless, and existing code paths rely on their names nowhere). Parents get a
-- unique (business_id, id) where they had none. Constraints are added NOT VALID and then validated, so the check of existing
-- rows does not hold a long exclusive lock; existing data satisfies them (validated here; the migration fails otherwise).

alter table sd.orders add constraint orders_business_id_id_key unique (business_id, id);
alter table sd.customers add constraint customers_business_id_id_key unique (business_id, id);
alter table sd.counter_transactions add constraint counter_transactions_business_id_id_key unique (business_id, id);
alter table sd.decisions add constraint decisions_business_id_id_key unique (business_id, id);
alter table sd.utterances add constraint utterances_business_id_id_key unique (business_id, id);

alter table sd.order_items add constraint order_items_order_biz_fk
  foreign key (business_id, order_id) references sd.orders(business_id, id) not valid;
alter table sd.orders add constraint orders_customer_biz_fk
  foreign key (business_id, customer_id) references sd.customers(business_id, id) not valid;
alter table sd.orders add constraint orders_decision_biz_fk
  foreign key (business_id, decision_id) references sd.decisions(business_id, id) not valid;
alter table sd.decisions add constraint decisions_transaction_biz_fk
  foreign key (business_id, transaction_id) references sd.counter_transactions(business_id, id) not valid;
alter table sd.decisions add constraint decisions_applied_order_biz_fk
  foreign key (business_id, applied_order_id) references sd.orders(business_id, id) not valid;
alter table sd.decision_events add constraint decision_events_decision_biz_fk
  foreign key (business_id, decision_id) references sd.decisions(business_id, id) not valid;
alter table sd.meeting_outputs add constraint meeting_outputs_utterance_biz_fk
  foreign key (business_id, utterance_id) references sd.utterances(business_id, id) not valid;
alter table sd.memories add constraint memories_superseded_by_biz_fk
  foreign key (business_id, superseded_by) references sd.memories(business_id, id) not valid;
alter table sd.utterance_stt add constraint utterance_stt_utterance_biz_fk
  foreign key (business_id, utterance_id) references sd.utterances(business_id, id) not valid;
alter table sd.provider_usage add constraint provider_usage_conversation_biz_fk
  foreign key (business_id, conversation_id) references sd.conversations(business_id, id) not valid;

alter table sd.order_items validate constraint order_items_order_biz_fk;
alter table sd.orders validate constraint orders_customer_biz_fk;
alter table sd.orders validate constraint orders_decision_biz_fk;
alter table sd.decisions validate constraint decisions_transaction_biz_fk;
alter table sd.decisions validate constraint decisions_applied_order_biz_fk;
alter table sd.decision_events validate constraint decision_events_decision_biz_fk;
alter table sd.meeting_outputs validate constraint meeting_outputs_utterance_biz_fk;
alter table sd.memories validate constraint memories_superseded_by_biz_fk;
alter table sd.utterance_stt validate constraint utterance_stt_utterance_biz_fk;
alter table sd.provider_usage validate constraint provider_usage_conversation_biz_fk;

-- indexes for the new referencing columns that had none on (business_id, x)
create index if not exists order_items_business_order on sd.order_items (business_id, order_id);
create index if not exists decisions_business_transaction on sd.decisions (business_id, transaction_id);
create index if not exists decision_events_business_decision on sd.decision_events (business_id, decision_id);
create index if not exists provider_usage_business_conversation on sd.provider_usage (business_id, conversation_id);
