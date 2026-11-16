-- 0036: server-side session revocation (logout invalidates the session token).
-- Sessions are signed JWTs in an httpOnly cookie. Before this migration, logout only asked the browser to delete the
-- cookie: a copy of the token (a shared computer, a proxy log, malware) stayed valid until it expired (SESSION_HOURS).
-- Logout now records the token's id (jti) here and every request refuses a recorded id.
--
-- ss_api: SELECT + INSERT only (no UPDATE, no DELETE): a revocation can never be withdrawn by the API. Rows are tiny
-- (one per logout); a row is useless after expires_at and the database owner may delete those (`delete from
-- ss.revoked_sessions where expires_at < now()`), nothing depends on it.

create table if not exists ss.revoked_sessions (
  jti         text primary key check (jti ~ '^[0-9a-f]{32}$'),
  user_id     uuid not null references ss.app_users(id) on delete cascade,
  expires_at  timestamptz not null,
  revoked_at  timestamptz not null default now()
);
create index if not exists revoked_sessions_user_idx on ss.revoked_sessions (user_id);
create index if not exists revoked_sessions_expires_idx on ss.revoked_sessions (expires_at);

revoke all on ss.revoked_sessions from public, anon, authenticated;
grant select, insert on ss.revoked_sessions to ss_api;
grant select on ss.revoked_sessions to ss_seeder;

alter table ss.revoked_sessions enable row level security;
drop policy if exists app_read on ss.revoked_sessions;
create policy app_read on ss.revoked_sessions for select to ss_api, ss_seeder using (true);
drop policy if exists app_insert on ss.revoked_sessions;
create policy app_insert on ss.revoked_sessions for insert to ss_api with check (true);
