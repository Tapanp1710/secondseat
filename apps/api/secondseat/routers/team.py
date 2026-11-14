"""Manager console API (/api/team/*). Team = the principal's reporting line (executives: everyone). Server-side only:
the permission engine decides every read and every action; nothing about scope comes from the client."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.engine import Connection

from ..auth import current_user
from ..db import get_conn
from ..permissions import principal_for, require
from ..services import team as T

router = APIRouter(prefix="/api/team")


def _mgr(conn: Connection, user: dict):
    p = principal_for(conn, user)
    require(conn, p, "read", {"type": "team"})
    return p


@router.get("/overview")
def team_overview(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.overview(conn, _mgr(conn, user))


@router.get("/projects")
def team_projects(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.projects(conn, _mgr(conn, user))


@router.get("/risks")
def team_risks(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.risks(conn, _mgr(conn, user))


@router.get("/approvals")
def team_approvals(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.approval_queue(conn, _mgr(conn, user))


@router.get("/summary")
def team_summary(conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.summary(conn, _mgr(conn, user))


class DecisionIn(BaseModel):
    reason: str = Field("", max_length=500)


@router.post("/client-requests/{request_id}/approve")
def approve_request(request_id: int, body: DecisionIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.decide_client_request(conn, principal_for(conn, user), user, request_id, True, body.reason)


@router.post("/client-requests/{request_id}/reject")
def reject_request(request_id: int, body: DecisionIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.decide_client_request(conn, principal_for(conn, user), user, request_id, False, body.reason)


class ReassignIn(BaseModel):
    new_owner_id: int
    reason: str = Field(..., max_length=500)


@router.post("/commitments/{commitment_id}/reassign")
def reassign(commitment_id: int, body: ReassignIn, conn: Connection = Depends(get_conn), user: dict = Depends(current_user)):
    return T.reassign_commitment(conn, principal_for(conn, user), user, commitment_id, body.new_owner_id, body.reason)

