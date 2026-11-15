-- 0022: Sunday hardening (security review). The API never creates businesses or memberships (only the seed does, as
-- ss_seeder), so ss_api loses INSERT on both: even a SQL injection or an application bug could not add a caller to a
-- business. Isolation itself stays in the application (every query scoped by the caller's verified membership);
-- per-request RLS keyed on a session setting is documented as future work.
revoke insert on sd.businesses, sd.business_members from ss_api;
drop policy app_insert on sd.businesses;
drop policy app_insert on sd.business_members;
create policy seeder_insert on sd.businesses for insert to ss_seeder with check (true);
create policy seeder_insert on sd.business_members for insert to ss_seeder with check (true);
