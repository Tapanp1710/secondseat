-- 0013: an employee can mark their own open commitment as done (follow-through). Additive and narrow:
-- * the API role may update only status and resolved_at, only on open rows, only to 'done';
-- * a trigger rejects any other transition by the API role and keeps resolved_at >= made_at;
-- * ownership (the caller owns the commitment) is enforced in the API service, which audits every completion.
-- Missed / cancelled outcomes stay with the seeder and owner roles. Nothing is deleted or rewritten.

grant update (status, resolved_at) on ss.commitments to ss_api;

create policy api_complete_commitment on ss.commitments for update to ss_api
  using (status = 'open')
  with check (status = 'done' and resolved_at is not null);

create or replace function ss.tg_commitment_completion() returns trigger language plpgsql set search_path = ss, pg_temp as $$
begin
  if current_user = 'ss_api' then
    if old.status <> 'open' or new.status <> 'done' then
      raise exception 'a commitment can only move from open to done' using errcode = '23514';
    end if;
    if new.resolved_at is null or new.resolved_at < old.made_at then
      raise exception 'resolved_at must be set and not before made_at' using errcode = '23514';
    end if;
  end if;
  return new;
end $$;

create trigger commitment_completion before update on ss.commitments
  for each row execute function ss.tg_commitment_completion();
