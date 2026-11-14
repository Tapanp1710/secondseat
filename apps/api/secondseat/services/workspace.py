"""Employee workspace: personal, permission-filtered, evidence-backed views of one employee's work.

Every function takes the subject employee id and the principal; callers must have authorised `read_work` on the subject
(see permissions.py). Journal entries are additionally filtered record-by-record by their privacy class, so a manager
reading a report's work never sees the report's private entries. "Now" is the organisation's simulation date
(ss.org_settings.sim_as_of), never the wall clock, so summaries are reproducible.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError
from ..permissions import Principal, authorize, projects_of

IST = timezone(timedelta(hours=5, minutes=30))
OPEN_TASK = ("todo", "in_progress", "blocked")


def as_of(conn: Connection) -> date:
    v = scalar(conn, "select value from ss.org_settings where key = 'sim_as_of'")
    return date.fromisoformat(v) if v else date.today()


def _iso(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


def _clean(r: dict) -> dict:
    return {k: _iso(v) for k, v in r.items()}


def profile(conn: Connection, eid: int) -> dict:
    e = one(conn, """select e.id, e.name, e.title, e.department, e.active, m.id manager_id, m.name manager_name
                     from ss.employees e left join ss.employees m on m.id = e.manager_id where e.id = :i""", i=eid)
    teams = rows(conn, """select t.id, t.name, tm.role from ss.team_members tm join ss.teams t on t.id = tm.team_id
                          where tm.employee_id = :i order by t.name""", i=eid)
    reports = rows(conn, "select id, name, title from ss.employees where manager_id = :i and active order by name", i=eid)
    return {"employee": _clean(e), "manager": {"id": e["manager_id"], "name": e["manager_name"]} if e["manager_id"] else None,
            "teams": teams, "direct_reports": reports}


def projects(conn: Connection, eid: int) -> list[dict]:
    return [_clean(r) for r in rows(conn, """
        select p.id, p.code, p.name, p.status, p.starts_on, p.due_on, pm.role, o.name owner,
               (select count(*) from ss.tasks t where t.project_id = p.id and t.assignee_id = :i and t.status in ('todo','in_progress','blocked')) my_open_tasks
        from ss.project_members pm join ss.projects p on p.id = pm.project_id join ss.employees o on o.id = p.owner_id
        where pm.employee_id = :i order by (p.status = 'active') desc, p.due_on nulls last""", i=eid)]


def tasks(conn: Connection, eid: int, statuses: tuple[str, ...] | None = None) -> list[dict]:
    st = list(statuses) if statuses else ["todo", "in_progress", "blocked", "done", "cancelled"]
    out = []
    for r in rows(conn, """
            select t.id, t.title, t.status, t.priority, t.due_on, t.completed_at, t.created_at, p.id project_id, p.code project_code, p.name project
            from ss.tasks t join ss.projects p on p.id = t.project_id
            where t.assignee_id = :i and t.status = any(:st)
            order by (t.status = 'done'), t.due_on nulls last, t.id""", i=eid, st=st):
        r = _clean(r)
        r["waiting_on"] = [_clean(x) for x in rows(conn, """
            select d.depends_on_task_id id, t2.title, t2.status, e.name owner, d.kind
            from ss.task_dependencies d join ss.tasks t2 on t2.id = d.depends_on_task_id left join ss.employees e on e.id = t2.assignee_id
            where d.task_id = :t and d.kind = 'blocks' and t2.status <> 'done'""", t=r["id"])]
        r["evidence"] = [{"table": "tasks", "id": r["id"], "label": r["title"]}]
        out.append(r)
    return out


def commitments(conn: Connection, eid: int, status: str | None = "open") -> list[dict]:
    a = as_of(conn)
    return [{**_clean(r), "overdue_days": max(0, (a - r["due_on"]).days) if r["status"] == "open" else 0,
             "evidence": [{"table": "commitments", "id": r["id"], "label": r["description"][:80]}]}
            for r in rows(conn, f"""select id, made_at, description, due_on, status, resolved_at, decision_id, meeting_id
                                   from ss.commitments where owner_id = :i {"and status = :s" if status else ""}
                                   order by due_on""", i=eid, **({"s": status} if status else {}))]


def journal(conn: Connection, p: Principal, eid: int, since: date | None = None, limit: int = 100) -> list[dict]:
    """Journal entries for `eid` that the principal may read, newest first. Each row is checked by the permission engine."""
    params = {"i": eid, "l": limit}
    cond = "employee_id = :i"
    if since:
        cond += " and occurred_at >= :s"
        params["s"] = datetime.combine(since, datetime.min.time(), IST)
    out = []
    for r in rows(conn, f"""select j.*, p.code project_code from ss.work_journal j left join ss.projects p on p.id = j.project_id
                            where {cond} order by occurred_at desc, id desc limit :l""", **params):
        if not authorize(conn, p, "read", {"type": "work_record", "employee_id": r["employee_id"], "privacy": r["privacy"],
                                           "project_id": r["project_id"]}).allowed:
            continue
        superseded = scalar(conn, "select id from ss.work_journal where supersedes = :j", j=r["id"])
        out.append({**_clean(r), "superseded_by": superseded})
    return out


def blockers(conn: Connection, eid: int) -> list[dict]:
    """My open tasks that are blocked, or that wait on an unfinished 'blocks' dependency (with its owner)."""
    out = []
    for t in tasks(conn, eid, OPEN_TASK):
        if t["status"] == "blocked" or t["waiting_on"]:
            reason = ("waiting on " + "; ".join(f"#{w['id']} {w['title']} ({w['status']}, {w['owner'] or 'unassigned'})" for w in t["waiting_on"])
                      if t["waiting_on"] else "marked blocked; no dependency recorded")
            out.append({"task": {k: t[k] for k in ("id", "title", "status", "due_on", "project", "project_code")}, "reason": reason,
                        "waiting_on": t["waiting_on"],
                        "evidence": [{"table": "tasks", "id": t["id"], "label": t["title"]}]
                                    + [{"table": "tasks", "id": w["id"], "label": w["title"]} for w in t["waiting_on"]]})
    return out


def decisions(conn: Connection, eid: int, limit: int = 10) -> list[dict]:
    return [{**_clean(r), "evidence": [{"table": "decisions", "id": r["id"], "label": r["title"]}]} for r in rows(conn, """
        select id, decided_at, title, department, rationale, outcome_status from ss.decisions
        where owner_id = :i order by decided_at desc limit :l""", i=eid, l=limit)]


def deadlines(conn: Connection, eid: int, days: int = 14) -> list[dict]:
    a = as_of(conn)
    end = a + timedelta(days=days)
    out = [{"kind": "task", "id": t["id"], "title": t["title"], "due_on": t["due_on"], "project": t["project"],
            "evidence": t["evidence"]} for t in tasks(conn, eid, OPEN_TASK) if t["due_on"] and t["due_on"] <= end.isoformat()]
    out += [{"kind": "commitment", "id": c["id"], "title": c["description"][:140], "due_on": c["due_on"], "project": None,
             "evidence": c["evidence"]} for c in commitments(conn, eid, "open") if c["due_on"] <= end.isoformat()]
    out += [{"kind": "project", "id": p["id"], "title": f"{p['name']} due", "due_on": p["due_on"], "project": p["name"],
             "evidence": [{"table": "projects", "id": p["id"], "label": p["name"]}]}
            for p in projects(conn, eid) if p["status"] == "active" and p["due_on"] and p["due_on"] <= end.isoformat()]
    for x in out:
        x["overdue"] = x["due_on"] < a.isoformat()
    return sorted(out, key=lambda x: x["due_on"])


def client_requests(conn: Connection, p: Principal, eid: int) -> list[dict]:
    """Client requests on projects the subject works on, only where the principal may read the project. Approval status
    is reported verbatim; an unapproved request is never presented as approved scope."""
    out = []
    for r in rows(conn, """select cr.*, c.name client, pr.name project from ss.client_requests cr join ss.clients c on c.id = cr.client_id
                           join ss.projects pr on pr.id = cr.project_id
                           where cr.project_id in (select project_id from ss.project_members where employee_id = :i)
                           order by cr.requested_at desc""", i=eid):
        if authorize(conn, p, "read", {"type": "project", "id": r["project_id"]}).allowed:
            out.append({**_clean(r), "in_approved_scope": r["approval_status"] == "approved",
                        "evidence": [{"table": "client_requests", "id": r["id"], "label": r["description"][:80]}]})
    return out


def weekly_summary(conn: Connection, p: Principal, eid: int) -> dict:
    """Deterministic weekly update built only from records. Missing sections say so; nothing is invented."""
    a = as_of(conn)
    start = a - timedelta(days=6)
    done = [t for t in tasks(conn, eid, ("done",)) if t["completed_at"] and start.isoformat() <= t["completed_at"][:10] <= a.isoformat()]
    wip = tasks(conn, eid, ("in_progress",))
    outstanding = tasks(conn, eid, ("todo", "blocked"))
    cm = commitments(conn, eid, "open")
    bl = blockers(conn, eid)
    dl = deadlines(conn, eid)
    jr = journal(conn, p, eid, since=start)
    dec = [d for d in decisions(conn, eid) if d["decided_at"][:10] >= start.isoformat()]
    sections = {
        "completed": [{"text": f"Completed #{t['id']} {t['title']} ({t['project']}) on {t['completed_at'][:10]}", "basis": "verified",
                       "evidence": t["evidence"]} for t in done],
        "in_progress": [{"text": f"#{t['id']} {t['title']} ({t['project']}), due {t['due_on'] or 'no date'}", "basis": "verified",
                         "evidence": t["evidence"]} for t in wip],
        "outstanding": [{"text": f"#{t['id']} {t['title']} ({t['status']}), due {t['due_on'] or 'no date'}", "basis": "verified",
                         "evidence": t["evidence"]} for t in outstanding],
        "commitments": [{"text": f"{c['description'][:160]}, due {c['due_on']}" + (f" ({c['overdue_days']} days overdue)" if c["overdue_days"] else ""),
                         "basis": "verified", "evidence": c["evidence"]} for c in cm],
        "blockers": [{"text": f"#{b['task']['id']} {b['task']['title']}: {b['reason']}", "basis": "verified", "evidence": b["evidence"]} for b in bl],
        "decisions": [{"text": f"{d['title']} ({d['decided_at'][:10]})", "basis": "verified", "evidence": d["evidence"]} for d in dec],
        "upcoming_deadlines": [{"text": f"{x['kind']}: {x['title']} due {x['due_on']}" + (" (overdue)" if x["overdue"] else ""),
                                "basis": "verified", "evidence": x["evidence"]} for x in dl],
        "notes": [{"text": j["summary"], "basis": {"stated": "recorded statement", "inferred": "inference", "observed": "verified",
                                                  "unverified": "unverified"}[j["epistemic_status"]],
                   "evidence": j["evidence"] or [{"table": "work_journal", "id": j["id"], "label": "journal note"}]}
                  for j in jr if j["source_type"] == "note"],
    }
    empty = [k for k, v in sections.items() if not v]
    return {"employee_id": eid, "period": {"from": start.isoformat(), "to": a.isoformat()}, "sections": sections,
            "not_recorded": empty, "basis_note": "Built only from tasks, commitments, decisions and journal records. 'verified' = taken "
                                                 "from a system record; 'recorded statement' = what the employee wrote; 'inference' = flagged as inferred."}


def handover(conn: Connection, p: Principal, eid: int) -> dict:
    """What someone taking over this person's work needs to know — from records only."""
    prj = [x for x in projects(conn, eid) if x["status"] in ("active", "planned", "on_hold")]
    open_tasks = tasks(conn, eid, OPEN_TASK)
    depends_on_me = [_clean(r) for r in rows(conn, """
        select t.id, t.title, t.status, e.name owner, mine.id my_task_id, mine.title my_task
        from ss.task_dependencies d join ss.tasks t on t.id = d.task_id join ss.tasks mine on mine.id = d.depends_on_task_id
        left join ss.employees e on e.id = t.assignee_id
        where mine.assignee_id = :i and mine.status <> 'done' and d.kind = 'blocks' and t.status <> 'done'""", i=eid)]
    inferred = [j for j in journal(conn, p, eid, since=as_of(conn) - timedelta(days=30)) if j["epistemic_status"] in ("inferred", "unverified")]
    return {"employee_id": eid, "as_of": as_of(conn).isoformat(), "active_projects": prj, "open_tasks": open_tasks,
            "commitments": commitments(conn, eid, "open"), "blockers": blockers(conn, eid),
            "others_waiting_on_this_work": depends_on_me, "decisions": decisions(conn, eid, 5),
            "client_requests": client_requests(conn, p, eid),
            "unverified_or_inferred_notes": [{"summary": j["summary"], "epistemic_status": j["epistemic_status"], "occurred_at": j["occurred_at"],
                                              "id": j["id"]} for j in inferred]}


def add_note(conn: Connection, p: Principal, summary: str, privacy: str, project_id: int | None, client_key: str) -> dict:
    """Employee-authored journal note (epistemic status 'stated'). Idempotent by the client-supplied key."""
    if project_id is not None and project_id not in projects_of(conn, p):
        raise ApiError(403, "forbidden", "You can only attach notes to projects you are a member of.")
    key = f"note:user:{p.user_id}:{client_key}"
    r = conn.execute(text("""insert into ss.work_journal(employee_id, event_type, occurred_at, summary, source_type, source_id, evidence,
                               epistemic_status, privacy, project_id, idempotency_key)
                             values (:e, 'note', clock_timestamp(), :s, 'note', :k, '[]'::jsonb, 'stated', :pv, :pid, :k)
                             on conflict (idempotency_key) do nothing returning id"""),
                     {"e": p.employee_id, "s": summary, "pv": privacy, "pid": project_id, "k": key}).first()
    jid = r[0] if r else scalar(conn, "select id from ss.work_journal where idempotency_key = :k", k=key)
    return {"id": jid, "created": bool(r), "epistemic_status": "stated", "privacy": privacy}


def as_json(v) -> str:
    return json.dumps(v, default=str)
