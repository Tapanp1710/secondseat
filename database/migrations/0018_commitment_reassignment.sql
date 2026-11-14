-- 0018: a manager may reassign an open commitment within their reporting line (overnight T7). Additive and narrow.
-- * ss_api may update owner_id and department only on open rows, keeping them open (RLS + trigger);
-- * every attempt (executed / denied / conflict) is an append-only ss.action_requests row;
-- * authority comes from the reporting line in permissions.py; confidence is never an input.

alter table ss.action_requests drop constraint action_requests_action_check;
alter table ss.action_requests add constraint action_requests_action_check
  check (action in ('approve_client_request', 'reject_client_request', 'reassign_commitment'));

grant update (owner_id, department) on ss.commitments to ss_api;

create policy api_reassign_commitment on ss.commitments for update to ss_api
  using (status = 'open')
  with check (status = 'open');

-- Replaces 0013's function: the API role may complete (open -> done) or reassign (open -> open, owner/department only).
create or replace function ss.tg_commitment_completion() returns trigger language plpgsql set search_path = ss, pg_temp as $$
begin
  if current_user = 'ss_api' then
    if old.status <> 'open' then
      raise exception 'only an open commitment can be changed' using errcode = '23514';
    end if;
    if new.status = 'done' then
      if new.resolved_at is null or new.resolved_at < old.made_at or new.owner_id <> old.owner_id then
        raise exception 'completion must set resolved_at (not before made_at) and keep the owner' using errcode = '23514';
      end if;
    elsif new.status = 'open' then
      if new.resolved_at is not null then
        raise exception 'an open commitment has no resolved_at' using errcode = '23514';
      end if;
    else
      raise exception 'a commitment can only move from open to done' using errcode = '23514';
    end if;
  end if;
  return new;
end $$;
