-- Pin search_path on the remaining ss functions (Supabase linter 0011). Function bodies
-- are unchanged, so ledger hashes computed by prediction_payload/evaluation_payload are unaffected.
alter function ss.prediction_payload(ss.predictions) set search_path = ss, pg_catalog, pg_temp;
alter function ss.evaluation_payload(ss.prediction_evaluations) set search_path = ss, pg_catalog, pg_temp;
alter function ss.tg_reject_mutation() set search_path = ss, pg_catalog, pg_temp;
alter function ss.tg_decision_review_guard() set search_path = ss, pg_catalog, pg_temp;
