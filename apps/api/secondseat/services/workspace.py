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


# Organisational history lives on the simulated clock: a record written by the app is dated now, but never after the end of
# the sim_as_of day (Asia/Kolkata). Bind :sim_asof to as_of(conn). The real wall-clock time stays in audit/system columns.
from ..clock import SIM_NOW, day_start, org_tz  # noqa: E402  (shared organisation clock, ADR-008)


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
        params["s"] = day_start(conn, since)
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
                             values (:e, 'note', """ + SIM_NOW + """, :s, 'note', :k, '[]'::jsonb, 'stated', :pv, :pid, :k)
                             on conflict (idempotency_key) do nothing returning id"""),
                     {"e": p.employee_id, "s": summary, "pv": privacy, "pid": project_id, "k": key, "sim_asof": as_of(conn)}).first()
    jid = r[0] if r else scalar(conn, "select id from ss.work_journal where idempotency_key = :k", k=key)
    return {"id": jid, "created": bool(r), "epistemic_status": "stated", "privacy": privacy}


def as_json(v) -> str:
    return json.dumps(v, default=str)


# ───────── answers for "what am I responsible for / what changed / what should I focus on" ─────────
# Each returns {"as_of", "title", "lines": [{text, basis, date, evidence}], "note"}. basis is one of:
#   record     - read from a system record (task, commitment, scope item, request, decision)
#   stated     - what someone wrote or said (journal note, meeting statement)
#   observed   - a journal entry derived from a system event
#   inferred   - a conclusion drawn by a stated rule; never presented as fact
#   unverified - recorded but not confirmed
# An ordering produced by a rule is labelled separately ("ordering": {"basis": "rule", ...}).

def _line(text_: str, basis: str, when, evidence: list[dict]) -> dict:
    return {"text": text_, "basis": basis, "date": _iso(when) if when else None, "evidence": evidence}


def _journal_basis(status: str) -> str:
    return {"observed": "observed", "stated": "stated", "inferred": "inferred", "unverified": "unverified"}.get(status, "unverified")


def _readable_projects(conn: Connection, p: Principal, eid: int) -> list[int]:
    return [pr["id"] for pr in projects(conn, eid) if authorize(conn, p, "read", {"type": "project", "id": pr["id"]}).allowed]


def responsibilities(conn: Connection, p: Principal, eid: int) -> dict:
    a = as_of(conn)
    lines = []
    for pr in projects(conn, eid):
        if pr["status"] in ("active", "planned", "on_hold"):
            lines.append(_line(f"Project {pr['name']} ({pr['status']}): your role {pr['role'] or 'member'}, {pr['my_open_tasks']} open tasks, "
                               f"due {pr['due_on'] or 'no date'}", "record", pr["due_on"], [{"table": "projects", "id": pr["id"], "label": pr["name"]}]))
    for t in tasks(conn, eid, OPEN_TASK):
        lines.append(_line(f"Task #{t['id']} {t['title']} ({t['project']}): {t['status']}, due {t['due_on'] or 'no date'}", "record", t["due_on"], t["evidence"]))
    for c in commitments(conn, eid, "open"):
        lines.append(_line(f"Commitment: {c['description'][:160]}, due {c['due_on']}" + (f" ({c['overdue_days']} days overdue)" if c["overdue_days"] else ""),
                           "record", c["due_on"], c["evidence"]))
    for r in client_requests(conn, p, eid):
        if r["owner_id"] == eid and r["status"] in ("open", "in_review"):
            lines.append(_line(f"Client request #{r['id']} you own ({r['client']}): {r['description'][:140]} - approval {r['approval_status']}",
                               "record", r["requested_at"], r["evidence"]))
    return {"as_of": a.isoformat(), "title": "What you are currently responsible for", "lines": lines,
            "note": "Projects you are a member of, tasks assigned to you, your open commitments and client requests you own."}


def overdue_tasks(conn: Connection, eid: int) -> dict:
    a = as_of(conn)
    lines = [_line(f"Task #{t['id']} {t['title']} ({t['project']}): {t['status']}, due {t['due_on']} - "
                   f"{(a - date.fromisoformat(t['due_on'])).days} days overdue", "record", t["due_on"], t["evidence"])
             for t in tasks(conn, eid, OPEN_TASK) if t["due_on"] and t["due_on"] < a.isoformat()]
    return {"as_of": a.isoformat(), "title": "Your overdue tasks", "lines": lines,
            "note": f"Open tasks whose due date is before {a.isoformat()} (the organisation's date)."}


def project_decisions(conn: Connection, p: Principal, eid: int, limit: int = 15) -> dict:
    """Decisions that affect the employee's projects: current approved scope, client-request approvals/rejections, decisions
    taken in meetings the employee attended, and decisions they own. Only projects the principal may read."""
    a = as_of(conn)
    readable = _readable_projects(conn, p, eid)
    lines = []
    for s in rows(conn, """select s.id, s.description, s.approved_at, pr.name project, e.name approver from ss.project_scope_items s
                           join ss.projects pr on pr.id = s.project_id left join ss.employees e on e.id = s.approved_by
                           where s.project_id = any(:ps) and not exists (select 1 from ss.project_scope_items n where n.supersedes = s.id)
                           order by s.approved_at desc""", ps=readable):
        lines.append(_line(f"Approved scope ({s['project']}): {s['description'][:160]} - approved by {s['approver'] or 'unknown'}",
                           "record", s["approved_at"], [{"table": "project_scope_items", "id": s["id"], "label": s["description"][:80]}]))
    for r in rows(conn, """select cr.id, cr.description, cr.approval_status, cr.approved_at, pr.name project from ss.client_requests cr
                           join ss.projects pr on pr.id = cr.project_id
                           where cr.project_id = any(:ps) and cr.approval_status in ('approved', 'rejected')
                           order by cr.approved_at desc nulls last""", ps=readable):
        lines.append(_line(f"Client request #{r['id']} {r['approval_status']} ({r['project']}): {r['description'][:140]}", "record", r["approved_at"],
                           [{"table": "client_requests", "id": r["id"], "label": r["description"][:80]}]))
    for d in rows(conn, """select d.id, d.title, d.decided_at, d.outcome_status from ss.decisions d left join ss.meetings m on m.id = d.meeting_id
                           where d.owner_id = :e or :e = any(m.attendees) order by d.decided_at desc limit :l""", e=eid, l=limit):
        lines.append(_line(f"Decision: {d['title']} (outcome {d['outcome_status']})", "record", d["decided_at"],
                           [{"table": "decisions", "id": d["id"], "label": d["title"]}]))
    return {"as_of": a.isoformat(), "title": "Decisions that affect your projects", "lines": lines[:40],
            "note": "Current approved scope and client-request decisions on your projects, and decisions you own or that were taken in meetings you attended."}


def changes_since_last_meeting(conn: Connection, p: Principal, eid: int) -> dict:
    """Changes since the employee's last meeting in the organisation's meeting record (ss.meetings), up to the organisation's
    date. Live companion sessions are covered by /api/meetings/follow-through."""
    a = as_of(conn)
    end = day_start(conn, a + timedelta(days=1))
    last = one(conn, "select id, held_at, title from ss.meetings where :e = any(attendees) and held_at < :end order by held_at desc limit 1",
               e=eid, end=end)
    if not last:
        return {"as_of": a.isoformat(), "title": "Changes since your last meeting", "lines": [], "since": None,
                "note": "No meeting you attended is recorded, so there is no reference point."}
    since = last["held_at"]
    my_projects = _readable_projects(conn, p, eid)
    lines = []
    for t in tasks(conn, eid, None):
        if t["completed_at"] and t["completed_at"] >= since.isoformat():
            lines.append(_line(f"Completed task #{t['id']} {t['title']} ({t['project']})", "record", t["completed_at"], t["evidence"]))
        elif t["created_at"] and t["created_at"] >= since.isoformat():
            lines.append(_line(f"New task #{t['id']} {t['title']} ({t['project']}), {t['status']}, due {t['due_on'] or 'no date'}", "record",
                               t["created_at"], t["evidence"]))
    for r in rows(conn, """select id, description, requested_at, approval_status, approved_at from ss.client_requests where project_id = any(:ps)
                           and (requested_at >= :s or approved_at >= :s) order by coalesce(approved_at, requested_at)""", ps=my_projects, s=since):
        decided = r["approved_at"] is not None and r["approved_at"] >= since
        lines.append(_line(f"Client request #{r['id']} {'decided' if decided else 'raised'}: {r['description'][:140]} - approval {r['approval_status']}",
                           "record", r["approved_at"] if decided else r["requested_at"],
                           [{"table": "client_requests", "id": r["id"], "label": r["description"][:80]}]))
    for s in rows(conn, "select id, description, approved_at from ss.project_scope_items where project_id = any(:ps) and approved_at >= :s",
                  ps=my_projects, s=since):
        lines.append(_line(f"Scope approved: {s['description'][:160]}", "record", s["approved_at"],
                           [{"table": "project_scope_items", "id": s["id"], "label": s["description"][:80]}]))
    for c in commitments(conn, eid, None):
        if c["made_at"] >= since.isoformat():
            lines.append(_line(f"New commitment: {c['description'][:160]}, due {c['due_on']}", "record", c["made_at"], c["evidence"]))
    for j in journal(conn, p, eid, since=since.astimezone(org_tz(conn)).date()):
        if j["occurred_at"] >= since.isoformat():
            lines.append(_line(j["summary"][:200], _journal_basis(j["epistemic_status"]), j["occurred_at"],
                               j["evidence"] or [{"table": "work_journal", "id": j["id"], "label": "journal entry"}]))
    lines.sort(key=lambda x: x["date"] or "")
    return {"as_of": a.isoformat(), "title": f"Changes since your last meeting: {last['title']} ({since.astimezone(org_tz(conn)):%d %b %Y})",
            "since": {"meeting_id": last["id"], "held_at": since.isoformat(), "title": last["title"],
                      "evidence": [{"table": "meetings", "id": last["id"], "label": last["title"]}]},
            "lines": lines, "note": "Your tasks, commitments and journal, plus client requests and scope on your projects, since that meeting."}


def focus(conn: Connection, p: Principal, eid: int) -> dict:
    """A priority list by a stated rule. The items are records; the ordering is the rule, labelled as such."""
    a = as_of(conn)
    ranked = []
    for c in commitments(conn, eid, "open"):
        if c["overdue_days"]:
            ranked.append((0, _line(f"Overdue commitment ({c['overdue_days']} days): {c['description'][:160]}", "record", c["due_on"], c["evidence"])))
    for t in tasks(conn, eid, OPEN_TASK):
        if t["due_on"] and t["due_on"] < a.isoformat():
            ranked.append((1, _line(f"Overdue task #{t['id']} {t['title']} (due {t['due_on']})", "record", t["due_on"], t["evidence"])))
    for b in blockers(conn, eid):
        ranked.append((2, _line(f"Blocked: #{b['task']['id']} {b['task']['title']} - {b['reason']}", "record", b["task"]["due_on"], b["evidence"])))
    for x in deadlines(conn, eid, 7):
        if not x["overdue"]:
            ranked.append((3, _line(f"Due by {x['due_on']}: {x['kind']} {x['title']}", "record", x["due_on"], x["evidence"])))
    seen, out = set(), []
    for _, ln in sorted(ranked, key=lambda z: (z[0], z[1]["date"] or "")):
        key = (ln["evidence"][0]["table"], ln["evidence"][0]["id"])
        if key not in seen:
            seen.add(key)
            out.append(ln)
    return {"as_of": a.isoformat(), "title": "What to focus on this week", "lines": out[:12],
            "ordering": {"basis": "rule", "rule": "overdue commitments, then overdue tasks, then blocked work, then anything due in the next 7 days"},
            "note": "Each item is a record; the order is a stated rule, not a judgement about importance."}


def acknowledge_reassignment(conn: Connection, p: Principal, user: dict, commitment_id: int) -> dict:
    """The new owner acknowledges a manager-authorised reassignment: "I have seen this". It does not mean agreeing to the
    deadline or scope. Only the current owner, only the latest reassignment to them, once."""
    from ..auth import audit
    r = one(conn, """select r.id from ss.commitment_reassignments r join ss.commitments c on c.id = r.commitment_id
                     where r.commitment_id = :c and r.to_owner_id = :e and c.owner_id = :e order by r.id desc limit 1""",
            c=commitment_id, e=p.employee_id)
    if not r:
        raise ApiError(404, "not_found", "No reassignment to you for this commitment.")
    n = conn.execute(text("""insert into ss.commitment_reassignment_acks(reassignment_id, employee_id) values (:r, :e)
                             on conflict (reassignment_id) do nothing"""), {"r": r["id"], "e": p.employee_id}).rowcount
    if n == 0:
        raise ApiError(409, "conflict", "Already acknowledged.")
    audit(conn, user["email"], "commitment.reassignment_acknowledged", f"commitment:{commitment_id}", {"reassignment_id": r["id"]})
    conn.commit()
    return {"commitment_id": commitment_id, "reassignment_id": r["id"], "acknowledged": True,
            "meaning": "seen; this is not agreement with the deadline or scope"}


def complete_commitment(conn: Connection, p: Principal, user: dict, commitment_id: int, note: str = "") -> dict:
    """The owner marks their own open commitment done. Nobody else can (a manager cannot complete a report's commitment).
    resolved_at is on the simulated clock and never before made_at; the completion is audited."""
    from ..auth import audit
    # No SELECT ... FOR UPDATE: row security for UPDATE (status = 'open') would hide closed rows and turn 409 into 404.
    # The conditional UPDATE below is atomic, so two concurrent completions cannot both succeed.
    c = one(conn, "select id, owner_id, status from ss.commitments where id = :i", i=commitment_id)
    if not c or c["owner_id"] != p.employee_id:
        raise ApiError(404, "not_found", "Commitment not found.")
    if c["status"] != "open":
        raise ApiError(409, "conflict", f"This commitment is already {c['status']}.")
    n = conn.execute(text("update ss.commitments set status = 'done', resolved_at = greatest(made_at, " + SIM_NOW + ") "
                          "where id = :i and owner_id = :o and status = 'open'"),
                     {"i": commitment_id, "o": p.employee_id, "sim_asof": as_of(conn)}).rowcount
    if n != 1:
        conn.rollback()
        raise ApiError(409, "conflict", "This commitment was closed by someone else just now.")
    # the owner's note text is personal content and is not copied into the audit log; only whether one was given
    audit(conn, user["email"], "commitment.completed", f"commitment:{commitment_id}", {"has_note": bool((note or "").strip())})
    conn.commit()
    r = one(conn, "select id, description, due_on, status, resolved_at from ss.commitments where id = :i", i=commitment_id)
    return {**_clean(r), "evidence": [{"table": "commitments", "id": commitment_id, "label": r["description"][:80]}]}
