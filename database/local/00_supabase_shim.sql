-- Local development only: recreate the bits of a Supabase database our migrations
-- rely on (extensions schema, anon/authenticated roles) inside a plain Postgres 17.
create schema if not exists extensions;
do $$ begin
  if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if;
end $$;
