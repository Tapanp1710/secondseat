"""Manager console: team-scoped, permission-filtered, evidence-backed views.

The team of a principal = everyone below them in the reporting line (transitive). Executives see everyone. Only work
records are used — private journal entries and private assistant conversations are never read here. Health and risk
labels are deterministic rules stated in each response. "Now" is the organisation's simulation date.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from statistics import median

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..db import one, rows, scalar
from ..errors import ApiError
from ..permissions import Principal, authorize, projects_of, reports_of
from . import workspace as W

HEALTH_RULE = ("red: an overdue or blocked task on a project due within 14 days, or a task waiting on a blocked task; "
               "amber: any overdue or blocked task, or the project is past its due date; green: otherwise.")
BOTTLENECK_RULE = "an open task of this person blocks someone else's task, or their open tasks exceed twice the team median (and 3)."


def members(conn: Connection, p: Principal) -> list[int]:
    if p.executive:
        return [r["id"] for r in rows(conn, "select id from ss.employees where active and id <> :me order by id", me=p.employee_id)]
    return sorted(reports_of(conn, p))


def overview(conn: Connection, p: Principal) -> dict:
    a = W.as_of(conn)
    ids = members(conn, p)
    people = []
    for e in rows(conn, "select id, name, title, department, manager_id from ss.employees where id = any(:i) order by name", i=ids):
        t = W.tasks(conn, e["id"], W.OPEN_TASK)
        c = W.commitments(conn, e["id"], "open")
        blocking_others = rows(conn, """select d.task_id, t.title, t.assignee_id from ss.task_dependencies d
                                        join ss.tasks mine on mine.id = d.depends_on_task_id join ss.tasks t on t.id = d.task_id
                                        where mine.assignee_id = :e and mine.status <> 'done' and t.status <> 'done' and d.kind = 'blocks'
                                          and t.assignee_id is distinct from :e""", e=e["id"])
        people.append({
            "employee": {"id": e["id"], "name": e["name"], "title": e["title"], "department": e["department"],
                         "direct_report": e["manager_id"] == p.employee_id},
            "open_tasks": len(t), "blocked_tasks": sum(x["status"] == "blocked" for x in t),
            "overdue_tasks": sum(1 for x in t if x["due_on"] and x["due_on"] < a.isoformat()),
            "due_within_7_days": sum(1 for x in t if x["due_on"] and a.isoformat() <= x["due_on"] <= (a + timedelta(days=7)).isoformat()),
            "open_commitments": len(c), "overdue_commitments": sum(1 for x in c if x["overdue_days"] > 0),
            "blocking_others": [{"task_id": b["task_id"], "title": b["title"]} for b in blocking_others],
            "evidence": [e2 for x in t for e2 in x["evidence"]][:10] + [e2 for x in c for e2 in x["evidence"]][:5]})
    loads = [x["open_tasks"] for x in people if x["open_tasks"]]
    med = median(loads) if loads else 0
    for x in people:
        x["bottleneck"] = bool(x["blocking_others"]) or (x["open_tasks"] > max(3, 2 * med))
    return {"as_of": a.isoformat(), "scope": "everyone" if p.executive else "your reporting line", "people": people,
            "rules": {"bottleneck": BOTTLENECK_RULE}}


def _project_ids(conn: Connection, p: Principal) -> list[int]:
    if p.executive:
        return [r["id"] for r in rows(conn, "select id from ss.projects order by id")]
    team = set(members(conn, p)) | {p.employee_id}
    ids = {r["project_id"] for r in rows(conn, "select project_id from ss.project_members where employee_id = any(:t)", t=list(team))}
    return sorted(i for i in ids if authorize(conn, p, "read", {"type": "project", "id": i}).allowed)


def projects(conn: Connection, p: Principal) -> dict:
    a = W.as_of(conn)
    out = []
    for pid in _project_ids(conn, p):
        pr = one(conn, """select p.id, p.code, p.name, p.status, p.starts_on, p.due_on, e.name owner from ss.projects p
                          join ss.employees e on e.id = p.owner_id where p.id = :i""", i=pid)
        ts = rows(conn, """select t.id, t.title, t.status, t.due_on, e.name assignee from ss.tasks t left join ss.employees e on e.id = t.assignee_id
                           where t.project_id = :i order by t.id""", i=pid)
        open_ = [t for t in ts if t["status"] in W.OPEN_TASK]
        overdue = [t for t in open_ if t["due_on"] and t["due_on"] < a]
        blocked = [t for t in open_ if t["status"] == "blocked"]
        waiting_on_blocked = rows(conn, """select d.task_id, d.depends_on_task_id from ss.task_dependencies d join ss.tasks t on t.id = d.task_id
                                           join ss.tasks dep on dep.id = d.depends_on_task_id
                                           where t.project_id = :i and t.status <> 'done' and dep.status = 'blocked' and d.kind = 'blocks'""", i=pid)
        due_soon = pr["due_on"] is not None and (pr["due_on"] - a).days <= 14
        if (due_soon and (overdue or blocked)) or waiting_on_blocked:
            health = "red"
        elif overdue or blocked or (pr["due_on"] is not None and pr["due_on"] < a and pr["status"] == "active"):
            health = "amber"
        else:
            health = "green"
        pending = rows(conn, "select id, description from ss.client_requests where project_id = :i and approval_status = 'unapproved'", i=pid)
        out.append({"project": {**{k: (v.isoformat() if isinstance(v, date) else v) for k, v in pr.items()},
                                "days_to_due": (pr["due_on"] - a).days if pr["due_on"] else None},
                    "tasks": {"total": len(ts), "done": sum(t["status"] == "done" for t in ts), "open": len(open_),
                              "overdue": len(overdue), "blocked": len(blocked)},
                    "health": health,
                    "blocked_tasks": [{"id": t["id"], "title": t["title"], "assignee": t["assignee"]} for t in blocked],
                    "overdue_tasks": [{"id": t["id"], "title": t["title"], "assignee": t["assignee"], "due_on": t["due_on"].isoformat()} for t in overdue],
                    "waiting_on_blocked": waiting_on_blocked, "pending_client_requests": pending,
                    "evidence": [{"table": "projects", "id": pid, "label": pr["name"]}]
                                + [{"table": "tasks", "id": t["id"], "label": t["title"]} for t in blocked + overdue]})
    return {"as_of": a.isoformat(), "items": out, "rules": {"health": HEALTH_RULE}}


def risks(conn: Connection, p: Principal) -> dict:
    """Delivery risks, strongest first, each with its evidence. Derived from the project and people views."""
    pv, ov = projects(conn, p), overview(conn, p)
    out = []
    for it in pv["items"]:
        pr = it["project"]
        if it["health"] == "red":
            chain = "; ".join(f"task #{w['task_id']} waits on blocked task #{w['depends_on_task_id']}" for w in it["waiting_on_blocked"])
            out.append({"severity": "high", "title": f"{pr['name']} is at delivery risk",
                        "detail": (f"Due {pr['due_on']} ({pr['days_to_due']} days). {it['tasks']['blocked']} blocked and {it['tasks']['overdue']} overdue "
                                   f"of {it['tasks']['open']} open tasks." + (f" {chain}." if chain else "")),
                        "evidence": it["evidence"]})
        if it["pending_client_requests"]:
            out.append({"severity": "medium", "title": f"{len(it['pending_client_requests'])} client request(s) awaiting a scope decision on {pr['name']}",
                        "detail": "; ".join(r["description"] for r in it["pending_client_requests"]),
                        "evidence": [{"table": "client_requests", "id": r["id"], "label": r["description"][:80]} for r in it["pending_client_requests"]]})
    for x in ov["people"]:
        if x["bottleneck"]:
            out.append({"severity": "medium", "title": f"{x['employee']['name']} is a bottleneck",
                        "detail": (f"{x['open_tasks']} open tasks" + (", blocking " + ", ".join(f"#{b['task_id']} {b['title']}" for b in x["blocking_others"])
                                                                       if x["blocking_others"] else "") + "."),
                        "evidence": x["evidence"][:5]})
        if x["overdue_commitments"]:
            out.append({"severity": "low", "title": f"{x['employee']['name']} has {x['overdue_commitments']} overdue commitment(s)",
                        "detail": "Open commitments past their due date.", "evidence": x["evidence"][-5:]})
    order = {"high": 0, "medium": 1, "low": 2}
    return {"as_of": pv["as_of"], "items": sorted(out, key=lambda r: order[r["severity"]]),
            "rules": {"health": HEALTH_RULE, "bottleneck": BOTTLENECK_RULE}}


def approval_queue(conn: Connection, p: Principal) -> dict:
    items = []
    for pid in _project_ids(conn, p):
        for r in rows(conn, """select cr.id, cr.description, cr.requested_at, cr.source_type, cr.source_ref, cr.status, c.name client,
                                     pr.name project, pr.id project_id
                              from ss.client_requests cr join ss.clients c on c.id = cr.client_id join ss.projects pr on pr.id = cr.project_id
                              where cr.project_id = :i and cr.approval_status = 'unapproved' order by cr.requested_at""", i=pid):
            can = authorize(conn, p, "approve_client_request", {"type": "client_request", "id": r["id"]})
            items.append({**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()},
                          "you_can_decide": can.allowed, "why": can.reason,
                          "evidence": [{"table": "client_requests", "id": r["id"], "label": r["description"][:80]}]})
    reviews = rows(conn, """select r.id, r.created_at, r.proposal, u.display_name author from ss.decision_reviews r
                            join ss.app_users u on u.id = r.created_by where r.final_decision is null order by r.created_at desc limit 20""") \
        if p.executive else []
    return {"client_requests": items,
            "decision_reviews_without_final_decision": [{**x, "id": str(x["id"]), "created_at": x["created_at"].isoformat(),
                                                         "proposal": x["proposal"][:200]} for x in reviews]}


def summary(conn: Connection, p: Principal) -> dict:
    """Evidence-backed team status: every line names its basis and evidence."""
    ov, pv, rk = overview(conn, p), projects(conn, p), risks(conn, p)
    lines = []
    for it in pv["items"]:
        pr = it["project"]
        lines.append({"text": f"{pr['name']} ({pr['status']}, due {pr['due_on'] or 'no date'}): {it['tasks']['done']}/{it['tasks']['total']} tasks done, "
                              f"{it['tasks']['blocked']} blocked, {it['tasks']['overdue']} overdue — health {it['health']}.",
                      "basis": "verified", "evidence": it["evidence"][:4]})
    for r in rk["items"][:5]:
        lines.append({"text": f"[{r['severity']}] {r['title']}: {r['detail']}", "basis": "inference (stated rule)", "evidence": r["evidence"][:4]})
    busiest = sorted(ov["people"], key=lambda x: -x["open_tasks"])[:3]
    for x in busiest:
        if x["open_tasks"]:
            lines.append({"text": f"{x['employee']['name']}: {x['open_tasks']} open tasks ({x['blocked_tasks']} blocked, {x['overdue_tasks']} overdue).",
                          "basis": "verified", "evidence": x["evidence"][:3]})
    return {"as_of": ov["as_of"], "lines": lines, "rules": rk["rules"],
            "not_included": "Private journal entries and private assistant conversations are never part of a team summary."}


def decide_client_request(conn: Connection, p: Principal, user: dict, request_id: int, approve: bool, reason: str,
                          confidence: float | None = None) -> dict:
    """Approve (into scope) or reject a client request. Authority comes only from the permission engine; every attempt is
    recorded in ss.action_requests (executed / denied / conflict) and ss.audit_events."""
    from ..auth import audit
    action = "approve_client_request" if approve else "reject_client_request"
    d = authorize(conn, p, action, {"type": "client_request", "id": request_id, "confidence": confidence})

    def record(outcome: str, why: str, evidence=None):
        aid = conn.execute(text("""insert into ss.action_requests(action, actor_user_id, actor_employee_id, resource_table, resource_id, outcome, reason,
                             evidence, confidence) values (:a, cast(:u as uuid), :e, 'client_requests', :r, :o, :why, cast(:ev as jsonb), :c)
                             returning id"""),
                           {"a": action, "u": p.user_id, "e": p.employee_id, "r": str(request_id), "o": outcome, "why": why,
                            "ev": json.dumps(evidence or []), "c": confidence}).scalar()
        # the decision's free-text reason stays in the restricted action record, not in the audit event (as for reassignment)
        audit(conn, user["email"], f"action.{action}", f"client_request:{request_id}", {"outcome": outcome, "action_request_id": aid})

    if not d.allowed:
        record("denied", d.reason)
        conn.commit()
        if not p.mapped:
            raise ApiError(403, "unmapped_account", "Your account is not linked to an employee record.")
        raise ApiError(403, "forbidden", d.reason)
    cr = one(conn, "select * from ss.client_requests where id = :i for update", i=request_id)
    if cr["approval_status"] != "unapproved":
        record("conflict", f"already {cr['approval_status']}")
        conn.commit()
        raise ApiError(409, "conflict", f"This client request has already been {cr['approval_status']}.")
    if approve:
        conn.execute(text("""update ss.client_requests set approval_status = 'approved', status = 'accepted', approved_by = :e,
                             approved_at = greatest(requested_at, """ + W.SIM_NOW + """) where id = :i"""),
                     {"e": p.employee_id, "i": request_id, "sim_asof": W.as_of(conn)})
        sid = conn.execute(text("""insert into ss.project_scope_items(id, project_id, description, approved_by, approved_at, source_ref, request_id)
                                   values ((select coalesce(max(id), 0) + 1 from ss.project_scope_items), :p, :d, :e,
                                           (select approved_at from ss.client_requests where id = :r), :s, :r)
                                   returning id"""),
                           {"p": cr["project_id"], "d": cr["description"], "e": p.employee_id, "s": f"client_request:{request_id}", "r": request_id}).scalar()
        ev = [{"table": "client_requests", "id": request_id}, {"table": "project_scope_items", "id": sid}]
    else:
        conn.execute(text("""update ss.client_requests set approval_status = 'rejected', status = 'rejected' where id = :i"""), {"i": request_id})
        sid, ev = None, [{"table": "client_requests", "id": request_id}]
    record("executed", (reason or "").strip()[:500] or d.reason, ev)
    conn.commit()
    return {"request_id": request_id, "decision": "approved" if approve else "rejected", "scope_item_id": sid, "authority": d.scope,
            "note": "Approval adds an approved scope item. It does not disclose anything to the client; disclosure needs a separate approval."}


def reassign_commitment(conn: Connection, p: Principal, user: dict, commitment_id: int, new_owner_id: int, reason: str) -> dict:
    """Reassign an open commitment within the caller's reporting line (T7). Authority comes only from the permission engine;
    every attempt is an append-only ss.action_requests row plus an audit event. A reason is required."""
    from ..auth import audit
    c = one(conn, "select id, owner_id, status, description from ss.commitments where id = :i", i=commitment_id)
    target = one(conn, "select id, department, active from ss.employees where id = :e", e=new_owner_id)
    d = authorize(conn, p, "reassign", {"type": "commitment", "owner_id": c["owner_id"] if c else None,
                                        "new_owner_id": new_owner_id if target else None})

    def record(outcome: str, why: str, evidence=None) -> int:
        aid = conn.execute(text("""insert into ss.action_requests(action, actor_user_id, actor_employee_id, resource_table, resource_id, outcome,
                             reason, evidence) values ('reassign_commitment', cast(:u as uuid), :e, 'commitments', :r, :o, :why, cast(:ev as jsonb))
                             returning id"""),
                           {"u": p.user_id, "e": p.employee_id, "r": str(commitment_id), "o": outcome, "why": why[:500],
                            "ev": json.dumps(evidence or [])}).scalar()
        # the free-text reason stays in the restricted action record, not in the audit event
        audit(conn, user["email"], "action.reassign_commitment", f"commitment:{commitment_id}",
              {"outcome": outcome, "new_owner_id": new_owner_id, "action_request_id": aid})
        return aid

    if not p.mapped:
        raise ApiError(403, "unmapped_account", "Your account is not linked to an employee record.")
    if not c or not d.allowed:
        record("denied", d.reason if c else "no such commitment")
        conn.commit()
        # the same answer whether the commitment is unknown or outside your line: ids cannot be probed
        raise ApiError(404, "not_found", "Commitment not found, or you cannot reassign it.")
    if not (reason or "").strip():
        raise ApiError(422, "reason_required", "Say why the commitment is being reassigned.")
    if not target["active"]:
        record("denied", "the new owner is not an active employee")
        conn.commit()
        raise ApiError(422, "invalid_owner", "The new owner is not an active employee.")
    if c["owner_id"] == new_owner_id:
        raise ApiError(422, "invalid_owner", "That person already owns this commitment.")
    # Project association is known only when the commitment came from a confirmed meeting capture on a project; legacy
    # commitments have none and no association is invented (review O3r). When known, the new owner must be able to read it.
    project_id = scalar(conn, """select m.project_id from ss.meeting_captures mc join ss.meeting_sessions m on m.id = mc.session_id
                                 where mc.linked_table = 'commitments' and mc.linked_id = :c and mc.status = 'confirmed'
                                 and m.project_id is not null limit 1""", c=str(commitment_id))
    if project_id is not None and not authorize(conn, principal_for_employee(conn, new_owner_id), "read",
                                                {"type": "project", "id": project_id}).allowed:
        record("denied", "the new owner cannot access the commitment's project")
        conn.commit()
        raise ApiError(422, "invalid_owner", "The new owner cannot access this commitment's project.")
    # owner_id = :old: the update applies only if the owner is still the one the authorisation was checked against
    n = conn.execute(text("""update ss.commitments set owner_id = :o, department = :d where id = :i and status = 'open' and owner_id = :old"""),
                     {"o": new_owner_id, "d": target["department"], "i": commitment_id, "old": c["owner_id"]}).rowcount
    if n != 1:
        conn.rollback()
        record("conflict", "commitment is no longer open or its owner changed")
        conn.commit()
        raise ApiError(409, "conflict", "This commitment is no longer open or was reassigned by someone else; reload and try again.")
    ev = [{"table": "commitments", "id": commitment_id}, {"table": "employees", "id": c["owner_id"]}, {"table": "employees", "id": new_owner_id}]
    aid = record("executed", reason.strip(), ev)
    rid = conn.execute(text("""insert into ss.commitment_reassignments(commitment_id, from_owner_id, to_owner_id, actor_user_id, actor_employee_id,
                               action_request_id, reason, project_id) values (:c, :f, :t, cast(:u as uuid), :e, :a, :r, :p) returning id"""),
                       {"c": commitment_id, "f": c["owner_id"], "t": new_owner_id, "u": p.user_id, "e": p.employee_id, "a": aid,
                        "r": reason.strip()[:500], "p": project_id}).scalar()
    conn.commit()
    return {"commitment_id": commitment_id, "previous_owner_id": c["owner_id"], "owner_id": new_owner_id, "authority": d.reason,
            "reassignment_id": rid, "project_id": project_id, "acknowledged": False,
            "evidence": ev + [{"table": "commitment_reassignments", "id": rid}]}


def principal_for_employee(conn: Connection, employee_id: int) -> Principal:
    """The permissions an employee has, for checking access on their behalf (no account: the lowest role)."""
    u = one(conn, "select id, role, active from ss.app_users where employee_id = :e order by active desc limit 1", e=employee_id)
    active = bool(scalar(conn, "select active from ss.employees where id = :e", e=employee_id))
    return Principal(user_id=str(u["id"]) if u else "", role=u["role"] if u else "viewer", employee_id=employee_id,
                     active=active and (u is None or bool(u["active"])))
