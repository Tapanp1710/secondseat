-- Covering indexes for foreign keys flagged by the Supabase performance advisor.
-- Several are on hot paths: support_tickets.order_id and returns.order_id (root-cause analysis),
-- predictions.supersedes (revision lookups), commitments/decisions links (memory detail).
create index if not exists app_users_employee_id_idx on ss.app_users (employee_id);
create index if not exists commitments_decision_id_idx on ss.commitments (decision_id);
create index if not exists commitments_meeting_id_idx on ss.commitments (meeting_id);
create index if not exists commitments_owner_id_idx on ss.commitments (owner_id);
create index if not exists conversations_user_id_idx on ss.conversations (user_id);
create index if not exists decision_reviews_created_by_idx on ss.decision_reviews (created_by);
create index if not exists decision_reviews_final_decided_by_idx on ss.decision_reviews (final_decided_by);
create index if not exists decisions_meeting_id_idx on ss.decisions (meeting_id);
create index if not exists decisions_owner_id_idx on ss.decisions (owner_id);
create index if not exists predictions_supersedes_idx on ss.predictions (supersedes);
create index if not exists promotions_owner_id_idx on ss.promotions (owner_id);
create index if not exists returns_order_id_idx on ss.returns (order_id);
create index if not exists returns_order_item_id_idx on ss.returns (order_item_id);
create index if not exists scenario_runs_created_by_idx on ss.scenario_runs (created_by);
create index if not exists support_tickets_customer_id_idx on ss.support_tickets (customer_id);
create index if not exists support_tickets_order_id_idx on ss.support_tickets (order_id);
