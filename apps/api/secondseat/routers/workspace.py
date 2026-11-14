"""Employee workspace API (/api/me/*) and authorised views of another employee's work (/api/employees/{id}/*).

Every endpoint resolves the principal from the authenticated session and calls the permission engine before reading.
No endpoint accepts an organisation, user or scope from the client; `employee_id` path parameters are authorised, not
trusted.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import audit, current_user
from ..db import get_conn
from ..permissions import principal_for, require
from ..services import workspace as W

router = APIRouter(prefix="/api")


def _me(conn: Connection, user: dict):
    p = principal_for(conn, user)
    require(conn, p, "read_work", {"type": "employee", "id": p.employee_id})
    return p


@router.get("/me/profile")
def me_profile(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.profile(conn, p.employee_id)


@router.get("/me/responsibilities")
def me_responsibilities(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.responsibilities(conn, p, p.employee_id)


@router.get("/me/overdue-tasks")
def me_overdue_tasks(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.overdue_tasks(conn, p.employee_id)


@router.get("/me/project-decisions")
def me_project_decisions(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.project_decisions(conn, p, p.employee_id)


@router.get("/me/changes-since-last-meeting")
def me_changes(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.changes_since_last_meeting(conn, p, p.employee_id)


@router.get("/me/focus")
def me_focus(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.focus(conn, p, p.employee_id)


class CompleteIn(BaseModel):
    note: str = Field("", max_length=300)


@router.post("/me/commitments/{commitment_id}/complete")
def me_complete_commitment(commitment_id: int, body: CompleteIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.complete_commitment(conn, p, user, commitment_id, body.note)


@router.post("/me/commitments/{commitment_id}/acknowledge")
def me_acknowledge(commitment_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.acknowledge_reassignment(conn, p, user, commitment_id)


@router.get("/me/projects")
def me_projects(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"items": W.projects(conn, p.employee_id)}


@router.get("/me/tasks")
def me_tasks(status: Literal["open", "done", "all"] = "open", conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    st = W.OPEN_TASK if status == "open" else ("done",) if status == "done" else None
    return {"items": W.tasks(conn, p.employee_id, st)}


@router.get("/me/commitments")
def me_commitments(status: Literal["open", "done", "missed", "all"] = "open", conn: Connection = Depends(get_conn),
                   user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"items": W.commitments(conn, p.employee_id, None if status == "all" else status)}


@router.get("/me/journal")
def me_journal(limit: int = Query(100, ge=1, le=500), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"items": W.journal(conn, p, p.employee_id, limit=limit)}


class NoteIn(BaseModel):
    summary: str = Field(..., min_length=1, max_length=2000)
    privacy: Literal["private", "team", "project", "organisation"] = "private"
    project_id: int | None = None
    client_key: str = Field(..., min_length=4, max_length=64, pattern=r"^[A-Za-z0-9_-]+$",
                            description="Idempotency key chosen by the client; resubmitting the same key creates nothing new.")


@router.post("/me/journal")
def me_add_note(body: NoteIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    r = W.add_note(conn, p, body.summary.strip(), body.privacy, body.project_id, body.client_key)
    conn.commit()
    return r


@router.get("/me/blockers")
def me_blockers(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"items": W.blockers(conn, p.employee_id)}


@router.get("/me/decisions")
def me_decisions(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"items": W.decisions(conn, p.employee_id)}


@router.get("/me/deadlines")
def me_deadlines(days: int = Query(14, ge=1, le=90), conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"as_of": W.as_of(conn).isoformat(), "items": W.deadlines(conn, p.employee_id, days)}


@router.get("/me/client-requests")
def me_client_requests(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return {"items": W.client_requests(conn, p, p.employee_id)}


@router.get("/me/weekly-summary")
def me_weekly(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.weekly_summary(conn, p, p.employee_id)


@router.get("/me/handover")
def me_handover(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _me(conn, user)
    return W.handover(conn, p, p.employee_id)


# ───────────────────────── another employee's work (authorised) ─────────────────────────

def _subject(conn: Connection, user: dict, employee_id: int):
    p = principal_for(conn, user)
    d = require(conn, p, "read_work", {"type": "employee", "id": employee_id})
    if employee_id != p.employee_id:
        audit(conn, user["email"], "workspace.read_other", f"employee:{employee_id}", {"scope": d.scope})
        conn.commit()
    return p


@router.get("/employees/{employee_id}/weekly-summary")
def employee_weekly(employee_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _subject(conn, user, employee_id)
    return W.weekly_summary(conn, p, employee_id)


@router.get("/employees/{employee_id}/journal")
def employee_journal(employee_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    p = _subject(conn, user, employee_id)
    return {"items": W.journal(conn, p, employee_id)}


@router.get("/projects/{project_id}/client-view")
def project_client_view(project_id: int, client_id: int, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    """What may be shown to a specific client about a project: only items with a recorded disclosure approval for that client."""
    from ..db import rows
    from ..permissions import authorize
    p = principal_for(conn, user)
    require(conn, p, "read", {"type": "project", "id": project_id}, not_found_on_deny=True)
    shown, withheld = [], 0
    for s in rows(conn, """select id, description, approved_at from ss.project_scope_items s where project_id = :p
                          and not exists (select 1 from ss.project_scope_items n where n.supersedes = s.id)""", p=project_id):
        res = {"type": "scope_item", "source_table": "project_scope_items", "source_id": s["id"], "client_id": client_id, "project_id": project_id}
        if authorize(conn, p, "disclose", res).allowed:
            shown.append({"id": s["id"], "description": s["description"], "approved_at": s["approved_at"].isoformat()})
        else:
            withheld += 1
    return {"project_id": project_id, "client_id": client_id, "disclosable": shown, "withheld_count": withheld,
            "note": "Only items with a recorded disclosure approval for this client are listed; nothing else may be shared."}
